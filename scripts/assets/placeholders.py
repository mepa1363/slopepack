"""Generate the placeholder KTX2 textures and `assets/manifest.json` (M9-01).

The files are 4x4 uncompressed RGBA8 KTX2 images filled with a flat colour, so every code path
(manifest, loader, size and tier rules) runs without downloading anything. They are labelled
`placeholder: true`. The real CC0 sets are listed in docs/verification/yard-m9.md and replace them
only after the owner approves the download. Output is deterministic.

    python scripts/assets/placeholders.py [assets_dir]

It writes the `textures` records of assets/manifest.json (M4-06 schema, version 1). The model build
(viewer/scripts/assets/build.mjs) keeps those records when it rewrites the manifest.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

VK_RGBA8_UNORM = 37
VK_RGBA8_SRGB = 43
VK_RGBA16_SFLOAT = 97

# set -> (stylized base colour of the surface it stands for, roughness 0..1, ambientCG id to fetch)
TEXTURE_SETS: dict[str, tuple[tuple[int, int, int], float, str]] = {
    "grass": ((0x97, 0xC1, 0x73), 0.95, "Grass004"),
    "mulch": ((0x86, 0x60, 0x3F), 1.0, "Bark012"),
    "soil": ((0x7A, 0x57, 0x3C), 1.0, "Ground054"),
    "gravel": ((0xC9, 0xBF, 0xB0), 0.9, "Gravel022"),
    "pavers": ((0xDC, 0xCD, 0xB4), 0.55, "PavingStones130"),
    "flagstone": ((0xB9, 0xAE, 0x9E), 0.8, "PavingStones092"),
    "concrete": ((0xD8, 0xCF, 0xC0), 0.85, "Concrete034"),
    "timber": ((0xC9, 0x93, 0x5F), 0.7, "WoodFloor041"),
}
RESOLUTIONS = ("1k", "2k")
SIZE = 4  # placeholder edge in pixels


def _dfd(srgb: bool) -> bytes:
    """Basic data format descriptor for RGBA8 (Khronos data format spec 1.3, KTX2 spec 3.10)."""
    samples = b"".join(
        # R, G, B, A (type 15); in an sRGB file alpha is flagged linear (0x10)
        struct.pack(
            "<HBBIII", 8 * i, 7, channel | (0x10 if srgb and channel == 15 else 0), 0, 0, 255
        )
        for i, channel in enumerate((0, 1, 2, 15))
    )
    block = struct.pack("<II", 0, 2 | (24 + len(samples)) << 16)  # basic block, version 2, size
    block += bytes((1, 1, 2 if srgb else 1, 0))  # RGBSDA, BT709, transfer function, flags
    block += bytes((0, 0, 0, 0))  # texel block 1x1x1 (dimension - 1)
    block += bytes((4, 0, 0, 0)) + bytes(4)  # bytesPlane0 = 4 (RGBA8), planes 1..7 unused
    block += samples
    return struct.pack("<I", 4 + len(block)) + block


def ktx2(rgba: tuple[int, int, int, int], srgb: bool, size: int = SIZE) -> bytes:
    """An uncompressed single-level RGBA8 KTX2 file, flat colour `rgba`."""
    pixels = bytes(rgba) * (size * size)
    dfd = _dfd(srgb)
    dfd_offset = 80 + 24  # header + index, then one level-index entry
    data_offset = (dfd_offset + len(dfd) + 3) & ~3
    head = b"\xabKTX 20\xbb\r\n\x1a\n"
    head += struct.pack(
        "<IIIIIIIII",
        VK_RGBA8_SRGB if srgb else VK_RGBA8_UNORM,
        1,  # typeSize
        size, size, 0, 0, 1, 1, 0,  # width, height, depth, layers, faces, levels, supercompression
    )  # fmt: skip
    head += struct.pack("<IIIIQQ", dfd_offset, len(dfd), 0, 0, 0, 0)
    level = struct.pack("<QQQ", data_offset, len(pixels), len(pixels))
    body = head + level + dfd
    return body + bytes(data_offset - len(body)) + pixels


def _dfd_half() -> bytes:
    """Basic data format descriptor for linear RGBA16F (half float samples)."""
    samples = b"".join(
        # bit length 16 - 1; channel | float (0x80) | signed (0x40); lower 0, upper 1.0f
        struct.pack("<HBBIII", 16 * i, 15, channel | 0xC0, 0, 0, 0x3F800000)
        for i, channel in enumerate((0, 1, 2, 15))
    )
    block = struct.pack("<II", 0, 2 | (24 + len(samples)) << 16)
    block += bytes((1, 1, 1, 0)) + bytes(
        (0, 0, 0, 0)
    )  # RGBSDA, BT709, linear, no flags; 1x1x1 block
    block += bytes((8, 0, 0, 0)) + bytes(4)  # bytesPlane0 = 8
    block += samples
    return struct.pack("<I", 4 + len(block)) + block


def ktx2_half(rgb: tuple[float, float, float], width: int = 8, height: int = 4) -> bytes:
    """An uncompressed single-level RGBA16F KTX2 file in one flat linear colour (a sky stand-in)."""
    pixels = struct.pack("<4e", *rgb, 1.0) * (width * height)
    dfd = _dfd_half()
    dfd_offset = 80 + 24
    data_offset = (dfd_offset + len(dfd) + 7) & ~7
    head = b"\xabKTX 20\xbb\r\n\x1a\n"
    head += struct.pack("<IIIIIIIII", VK_RGBA16_SFLOAT, 2, width, height, 0, 0, 1, 1, 0)
    head += struct.pack("<IIIIQQ", dfd_offset, len(dfd), 0, 0, 0, 0)
    level = struct.pack("<QQQ", data_offset, len(pixels), len(pixels))
    body = head + level + dfd
    return body + bytes(data_offset - len(body)) + pixels


def _texture_files() -> dict[str, tuple[bytes, str, str]]:
    """path (below assets/) -> (bytes, resolution, source id)."""
    files: dict[str, tuple[bytes, str, str]] = {}
    for res in RESOLUTIONS:
        for name, ((r, g, b), rough, source) in TEXTURE_SETS.items():
            base = f"textures/realistic/{res}/{name}"
            files[f"{base}_color.ktx2"] = (ktx2((r, g, b, 255), True), res, source)
            files[f"{base}_normal.ktx2"] = (ktx2((128, 128, 255, 255), False), res, source)
            files[f"{base}_orm.ktx2"] = (
                ktx2((255, round(rough * 255), 0, 255), False),
                res,
                source,
            )
    return files


# Poly Haven candidate (confirm CC0 on the page before fetching); a flat pale-blue sky stands in.
SKY_SOURCE = "kloofendal_48d_partly_cloudy_puresky"


def generate(assets: Path = ROOT / "assets") -> None:
    entries = []
    for path, (data, res, source) in sorted(_texture_files().items()):
        target = assets / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entries.append(
            {
                # The M4-06 record (assets/manifest.json, version 1) ...
                "id": path.removesuffix(".ktx2"),
                "path": path,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "triangles": 0,
                "licence": "CC0-1.0",
                "source_url": f"https://ambientcg.com/view?id={source}",
                "author": None,
                "category": "textures",
                "tier": "low" if res == "1k" else "medium",
                # ... plus what a texture needs (M9-01)
                "res": res,
                "kind": "texture",
                "source_id": source,
                "placeholder": True,
            }
        )
    for res in RESOLUTIONS:
        path = f"textures/sky/{res}/sky.ktx2"
        data = ktx2_half((0.35, 0.55, 0.9))
        target = assets / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entries.append(
            {
                "id": path.removesuffix(".ktx2"),
                "path": path,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "triangles": 0,
                "licence": "CC0-1.0",
                "source_url": f"https://polyhaven.com/a/{SKY_SOURCE}",
                "author": None,
                "category": "textures",
                "tier": "low" if res == "1k" else "medium",
                "res": res,
                "kind": "hdri",
                "source_id": SKY_SOURCE,
                "placeholder": True,
            }
        )
    # Font records (M2-17) are not generated here: keep them when regenerating the textures.
    existing = assets / "manifest.json"
    if existing.is_file():
        entries += [
            a for a in json.loads(existing.read_text())["assets"] if a.get("category") == "fonts"
        ]
    entries.sort(key=lambda e: e["path"])
    manifest = {"version": 1, "assets": entries}
    (assets / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    generate(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "assets")
