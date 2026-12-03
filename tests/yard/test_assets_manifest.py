"""M4-06: the asset manifest is honest: CC0 only, every file present with its sha256 and bytes."""

import hashlib
import json
import shutil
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
        path = root / a.get("path", "")
        if not a.get("path") or not path.is_file():
            problems.append(f"{name}: file {a.get('path')!r} is missing")
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != a.get("sha256"):
            problems.append(f"{name}: sha256 does not match the file")
        if len(data) != a.get("bytes"):
            problems.append(f"{name}: bytes does not match the file")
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
