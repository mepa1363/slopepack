"""Convert downloaded ambientCG zips into the KTX2 texture sets and rewrite their manifest records.

Build time only, run by hand after the owner approves the downloads (docs/verification/yard-m9.md).
Needs Pillow and the KTX-Software `ktx` CLI (v4.4.x) on PATH; neither is a project dependency.

    python scripts/assets/convert.py <zip_dir> [assets_dir]

<zip_dir> holds `<AmbientCgId>_1K-JPG.zip` and `<AmbientCgId>_2K-JPG.zip`. Per set it writes
`textures/realistic/<res>/<set>_{color,normal,orm}.ktx2`: colour sRGB (BasisLZ), normal and ORM
linear (also BasisLZ). The Poly Haven sky is decoded from Radiance .hdr to half-float RGBA and
written as a zstd-compressed RGBA16F KTX2 (`sky_<res>.hdr` in <zip_dir>).
ORM is R = ambient occlusion (1 if the set has none), G = roughness, B = 0 (metalness is zero for
all eight sets).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from placeholders import RESOLUTIONS, ROOT, TEXTURE_SETS  # noqa: E402


def _ktx(src: Path, dst: Path, srgb: bool) -> None:
    enc = ["--encode", "basis-lz"]  # ETC1S for every map: UASTC made the set 122 MB
    fmt = "R8G8B8A8_SRGB" if srgb else "R8G8B8A8_UNORM"
    subprocess.run(
        ["ktx", "create", "--format", fmt, *enc, "--generate-mipmap", str(src), str(dst)],
        check=True,
        capture_output=True,
    )


def convert_set(zip_path: Path, name: str, res: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(zip_path) as z:
        t = Path(tmp)
        z.extractall(t)

        def find(kind: str) -> Path | None:
            hits = sorted(t.glob(f"*_{kind}.jpg"))
            return hits[0] if hits else None

        color, normal, rough, ao = (
            find("Color"),
            find("NormalGL"),
            find("Roughness"),
            find("AmbientOcclusion"),
        )
        assert color and normal and rough, f"{zip_path.name}: missing a map"
        size = Image.open(color).size
        r = Image.open(ao).convert("L").resize(size) if ao else Image.new("L", size, 255)
        g = Image.open(rough).convert("L").resize(size)
        Image.merge("RGB", (r, g, Image.new("L", size, 0))).save(t / "orm.png")
        Image.open(color).convert("RGB").save(t / "color.png")
        Image.open(normal).convert("RGB").resize(size).save(t / "normal.png")
        out.mkdir(parents=True, exist_ok=True)
        _ktx(t / "color.png", out / f"{name}_color.ktx2", True)
        _ktx(t / "normal.png", out / f"{name}_normal.ktx2", False)
        _ktx(t / "orm.png", out / f"{name}_orm.ktx2", False)


def read_hdr(path: Path) -> np.ndarray:
    """Decode a run-length Radiance .hdr (RGBE) file to float32 RGB, shape (h, w, 3)."""
    f = path.read_bytes()
    i = f.index(b"\n\n") + 2
    j = f.index(b"\n", i)
    parts = f[i:j].split()
    h, w, d, pos = int(parts[1]), int(parts[3]), f[j + 1 :], 0
    out = np.zeros((h, w, 4), np.uint8)
    for y in range(h):
        assert d[pos : pos + 2] == b"\x02\x02", "not a run-length .hdr"
        pos += 4
        for c in range(4):
            x = 0
            while x < w:
                n = d[pos]
                pos += 1
                if n > 128:
                    n -= 128
                    out[y, x : x + n, c] = d[pos]
                    pos += 1
                else:
                    out[y, x : x + n, c] = np.frombuffer(d[pos : pos + n], np.uint8)
                    pos += n
                x += n
    scale = np.where(out[..., 3] > 0, np.ldexp(1.0, out[..., 3].astype(np.int32) - 136), 0)
    return (out[..., :3] * scale[..., None]).astype(np.float32)


def convert_sky(hdr: Path, dst: Path) -> None:
    rgb = read_hdr(hdr)
    h, w, _ = rgb.shape
    rgba = np.concatenate([rgb, np.ones((h, w, 1), np.float32)], axis=2)
    half = np.minimum(rgba, 65504.0).astype(np.float16)  # the sun disc is above half range
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "sky.raw"
        raw.write_bytes(half.tobytes())
        cmd = ["ktx", "create", "--raw", "--format", "R16G16B16A16_SFLOAT", "--width", str(w)]
        cmd += ["--height", str(h), "--zstd", "19", str(raw), str(dst)]
        subprocess.run(cmd, check=True, capture_output=True)


def main(zips: Path, assets: Path) -> None:
    for res in RESOLUTIONS:
        for name, (_, _, source) in TEXTURE_SETS.items():
            convert_set(
                zips / f"{source}_{res.upper()}-JPG.zip",
                name,
                res,
                assets / "textures/realistic" / res,
            )
    for res in RESOLUTIONS:
        (assets / f"textures/sky/{res}").mkdir(parents=True, exist_ok=True)
        convert_sky(zips / f"sky_{res}.hdr", assets / f"textures/sky/{res}/sky.ktx2")
    path = assets / "manifest.json"
    doc = json.loads(path.read_text())
    for a in doc["assets"]:
        if a.get("kind") not in ("texture", "hdri"):
            continue
        data = (assets / a["path"]).read_bytes()
        a.update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), placeholder=False)
        if a["kind"] == "hdri":
            a["source_url"] = f"https://polyhaven.com/a/{a['source_id']}"
            a["author"] = "Greg Zaal, Jarod Guest (Poly Haven)"
        else:
            a["source_url"] = f"https://ambientcg.com/view?id={a['source_id']}"
            a["author"] = "ambientCG"
    path.write_text(json.dumps(doc, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "assets")
