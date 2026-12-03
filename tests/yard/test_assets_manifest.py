"""M4-06: the asset manifest is honest: CC0 only, every file present with its sha256 and bytes."""

import base64
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/assets"
BUILD = ROOT / "viewer/scripts/assets/build.mjs"
REQUIRED = (
    "id",
    "path",
    "sha256",
    "bytes",
    "licence",
    "source_url",
    "category",
    "tier",
    "triangles",
)
CC0 = {"CC0-1.0"}  # fonts are OFL-1.1
LICENCES = {"props": CC0, "plants": CC0, "sounds": CC0, "textures": CC0, "fonts": {"OFL-1.1"}}


def check_manifest(manifest: Path, root: Path) -> list[str]:
    """What is wrong with a manifest (empty: every asset has a licence, file, hash and size)."""
    doc = json.loads(manifest.read_text())
    problems: list[str] = []
    if doc.get("version") != 1 or not isinstance(doc.get("assets"), list):
        return ["manifest must have version 1 and an assets list"]
    seen: set[str] = set()
    for a in doc["assets"]:
        name = a.get("id", "?")
        for key in REQUIRED:
            if a.get(key) in (None, ""):
                problems.append(f"{name}: missing {key}")
        if name in seen:
            problems.append(f"{name}: duplicate id")
        seen.add(name)
        allowed = LICENCES.get(a.get("category", ""), set())
        if a.get("licence") and a["licence"] not in allowed:
            problems.append(
                f"{name}: licence {a['licence']!r} is not allowed for {a.get('category')!r}"
            )
        if a.get("source_url") and not str(a["source_url"]).startswith("https://"):
            problems.append(f"{name}: source_url must be https")
        rel = str(a.get("path", ""))
        path = (root / rel).resolve()
        if not rel or not path.is_relative_to(root.resolve()) or ".." in Path(rel).parts:
            problems.append(f"{name}: path {rel!r} leaves the assets folder")
            continue
        if not rel.startswith(f"{a.get('category')}/") or name != str(Path(rel).with_suffix("")):
            problems.append(f"{name}: id and path must be <category>/<name>")
        if not path.is_file():
            problems.append(f"{name}: file {a.get('path')!r} is missing")
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != a.get("sha256"):
            problems.append(f"{name}: sha256 does not match the file")
        if len(data) != a.get("bytes"):
            problems.append(f"{name}: bytes does not match the file")
    listed = {str(a.get("path")) for a in doc["assets"]}
    for f in root.rglob("*"):
        rel = f.relative_to(root)
        if f.is_file() and rel.parts[0] != "src" and str(rel) != "manifest.json":
            if str(rel) not in listed:
                problems.append(f"{rel}: file is not in the manifest (no licence record)")
    return problems


def _build(tmp: Path) -> Path:
    """Run build.mjs offline (no optimiser) on the fixture source; returns the output root."""
    src = tmp / "src"
    shutil.copytree(FIXTURE / "src", src)
    out = tmp / "assets"
    subprocess.run(
        ["node", str(BUILD), "--no-optimize", "--src", str(src), "--out", str(out)],
        check=True,
        capture_output=True,
        text=True,
    )
    return out


def test_a_built_fixture_passes(tmp_path: Path) -> None:
    out = _build(tmp_path)
    assert check_manifest(out / "manifest.json", out) == []
    doc = json.loads((out / "manifest.json").read_text())
    (entry,) = doc["assets"]
    assert entry["licence"] == "CC0-1.0" and entry["triangles"] == 1 and entry["bytes"] > 0


def test_a_mismatched_sha256_fails(tmp_path: Path) -> None:
    out = _build(tmp_path)
    doc = json.loads((out / "manifest.json").read_text())
    doc["assets"][0]["sha256"] = "0" * 64
    (out / "manifest.json").write_text(json.dumps(doc))
    assert any("sha256" in p for p in check_manifest(out / "manifest.json", out))


def test_a_missing_licence_fails(tmp_path: Path) -> None:
    out = _build(tmp_path)
    doc = json.loads((out / "manifest.json").read_text())
    del doc["assets"][0]["licence"]
    (out / "manifest.json").write_text(json.dumps(doc))
    assert any("missing licence" in p for p in check_manifest(out / "manifest.json", out))


def test_a_licence_that_is_not_cc0_fails(tmp_path: Path) -> None:
    out = _build(tmp_path)
    doc = json.loads((out / "manifest.json").read_text())
    doc["assets"][0]["licence"] = "QAL-1.0"
    (out / "manifest.json").write_text(json.dumps(doc))
    assert any("not allowed" in p for p in check_manifest(out / "manifest.json", out))


def test_a_changed_file_fails_on_hash_and_bytes(tmp_path: Path) -> None:
    out = _build(tmp_path)
    doc = json.loads((out / "manifest.json").read_text())
    f = out / doc["assets"][0]["path"]
    f.write_bytes(f.read_bytes() + b" ")
    problems = check_manifest(out / "manifest.json", out)
    assert any("sha256" in p for p in problems) and any("bytes" in p for p in problems)


def test_build_without_a_licence_sidecar_refuses(tmp_path: Path) -> None:
    src = tmp_path / "src/props"
    src.mkdir(parents=True)
    shutil.copy(FIXTURE / "src/props/triangle.gltf", src / "x.gltf")
    r = subprocess.run(
        [
            "node",
            str(BUILD),
            "--no-optimize",
            "--src",
            str(tmp_path / "src"),
            "--out",
            str(tmp_path / "o"),
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0 and "licence" in r.stderr


def test_the_real_manifest_is_clean() -> None:
    manifest = ROOT / "assets/manifest.json"
    assert manifest.is_file()
    assert check_manifest(manifest, ROOT / "assets") == []


def _manifest(out: Path) -> dict:
    return json.loads((out / "manifest.json").read_text())


def _write(out: Path, doc: dict) -> list[str]:
    (out / "manifest.json").write_text(json.dumps(doc))
    return check_manifest(out / "manifest.json", out)


def test_a_path_outside_the_assets_folder_fails(tmp_path: Path) -> None:
    out = _build(tmp_path)
    doc = _manifest(out)
    outside = tmp_path / "outside.glb"
    outside.write_bytes(b"x")
    doc["assets"][0]["path"] = "../outside.glb"
    doc["assets"][0]["sha256"] = hashlib.sha256(b"x").hexdigest()
    doc["assets"][0]["bytes"] = 1
    assert any("leaves the assets folder" in p for p in _write(out, doc))


def test_a_file_missing_from_the_manifest_fails(tmp_path: Path) -> None:
    out = _build(tmp_path)
    (out / "props" / "stray.glb").write_bytes(b"x")
    assert any("not in the manifest" in p for p in check_manifest(out / "manifest.json", out))


def test_duplicate_ids_and_http_urls_fail(tmp_path: Path) -> None:
    out = _build(tmp_path)
    doc = _manifest(out)
    doc["assets"].append(dict(doc["assets"][0]))
    doc["assets"][0]["source_url"] = "http://x.test/a"
    problems = _write(out, doc)
    assert any("duplicate id" in p for p in problems) and any("https" in p for p in problems)


def test_a_glb_source_gets_its_triangle_count(tmp_path: Path) -> None:
    """The GLB branch is the one real output uses: one chunk of JSON, one of binary."""
    gltf = json.loads((FIXTURE / "src/props/triangle.gltf").read_text())
    blob = base64.b64decode(gltf["buffers"][0]["uri"].split(",", 1)[1])
    del gltf["buffers"][0]["uri"]
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    blob += b"\0" * (-len(blob) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    glb = struct.pack("<4sII", b"glTF", 2, total)
    glb += struct.pack("<II", len(js), 0x4E4F534A) + js
    glb += struct.pack("<II", len(blob), 0x004E4942) + blob
    src = tmp_path / "src/props"
    src.mkdir(parents=True)
    (src / "t.glb").write_bytes(glb)
    shutil.copy(FIXTURE / "src/props/triangle.gltf.meta.json", src / "t.glb.meta.json")
    out = tmp_path / "o"
    subprocess.run(
        ["node", str(BUILD), "--no-optimize", "--src", str(tmp_path / "src"), "--out", str(out)],
        check=True,
        capture_output=True,
    )
    assert _manifest(out)["assets"][0]["triangles"] == 1
    assert check_manifest(out / "manifest.json", out) == []


def test_a_model_build_keeps_the_texture_records_already_in_the_manifest(tmp_path: Path) -> None:
    """build.mjs writes the models; the texture/HDRI records (M9) must survive a rebuild."""
    out = _build(tmp_path)
    doc = _manifest(out)
    tex = out / "textures/realistic/1k"
    tex.mkdir(parents=True)
    (tex / "t_color.ktx2").write_bytes(b"x")
    doc["assets"].append(
        {
            "id": "textures/realistic/1k/t_color",
            "path": "textures/realistic/1k/t_color.ktx2",
            "sha256": hashlib.sha256(b"x").hexdigest(),
            "bytes": 1,
            "triangles": 0,
            "licence": "CC0-1.0",
            "source_url": "https://ambientcg.com/view?id=X",
            "author": None,
            "category": "textures",
            "tier": "low",
        }
    )
    (out / "manifest.json").write_text(json.dumps(doc))
    subprocess.run(
        ["node", str(BUILD), "--no-optimize", "--src", str(tmp_path / "src"), "--out", str(out)],
        check=True,
        capture_output=True,
    )
    ids = [a["id"] for a in _manifest(out)["assets"]]
    assert "textures/realistic/1k/t_color" in ids and len(ids) == 2
    assert check_manifest(out / "manifest.json", out) == []
