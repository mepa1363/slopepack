"""M9-01: the texture records of the CC0 asset manifest (the model records are tested in
test_assets_manifest.py, M4-06).

Licence, hash, size and tier-resolution rules, checked on the real (placeholder) assets and on
tampered copies built in tmp_path, each of which must fail exactly once.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from scripts.assets.placeholders import generate
from tests.yard.assets_check import check_manifest, ktx2_header

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"


def _copy(tmp_path: Path) -> Path:
    dest = tmp_path / "assets"
    shutil.copytree(ASSETS, dest)
    return dest


def _edit(root: Path, fn: Callable[[list[dict[str, Any]]], object]) -> None:
    path = root / "manifest.json"
    data = json.loads(path.read_text())
    data["assets"].sort(
        key=lambda a: "kind" not in a
    )  # texture records first: the tests edit a[0] (fonts are M2-17)
    fn(data["assets"])
    path.write_text(json.dumps(data, indent=2))


def test_committed_manifest_is_clean_and_lists_48_textures() -> None:
    assert check_manifest(ASSETS) == []
    data = json.loads((ASSETS / "manifest.json").read_text())
    textures = [a for a in data["assets"] if a.get("kind") == "texture"]
    assert len(textures) == 48  # 8 sets x colour/normal/ORM x 1k/2k
    assert all(a["licence"] == "CC0-1.0" for a in data["assets"] if a["category"] != "fonts")
    assert all(
        a["category"] == "textures" and a["id"] == a["path"].removesuffix(".ktx2") for a in textures
    )


def test_two_sky_placeholders_one_per_resolution() -> None:
    data = json.loads((ASSETS / "manifest.json").read_text())
    sky = {a["res"]: a for a in data["assets"] if a.get("kind") == "hdri"}
    assert sorted(sky) == ["1k", "2k"]
    for res, a in sky.items():
        assert a["path"] == f"textures/sky/{res}/sky.ktx2"
        assert a["licence"] == "CC0-1.0"
        assert ktx2_header(ASSETS / a["path"])[0] == 97  # VK_FORMAT_R16G16B16A16_SFLOAT


def test_placeholder_generator_is_deterministic(tmp_path: Path) -> None:
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    files = sorted(
        p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*") if p.is_file()
    )
    assert files and files == sorted(
        p.relative_to(tmp_path / "b") for p in (tmp_path / "b").rglob("*") if p.is_file()
    )
    for rel in files:
        assert (tmp_path / "a" / rel).read_bytes() == (tmp_path / "b" / rel).read_bytes(), rel


def test_the_committed_sets_are_the_real_downloads_and_fit_the_size_budget() -> None:
    entries = json.loads((ASSETS / "manifest.json").read_text())["assets"]
    textures = [a for a in entries if a.get("kind") in ("texture", "hdri")]
    assert textures and not [a["path"] for a in textures if a["placeholder"]]
    assert all(a["author"] and a["source_id"] for a in textures)
    assert sum(a["bytes"] for a in textures) <= 30_000_000  # owner's size limit for M9 assets
    # BasisLZ colour maps carry no VkFormat (0); the sky is raw RGBA16F (97)
    assert ktx2_header(ASSETS / "textures/realistic/1k/pavers_color.ktx2")[0] == 0
    assert ktx2_header(ASSETS / "textures/sky/1k/sky.ktx2") == (97, 1024, 512)
    assert ktx2_header(ASSETS / "textures/sky/2k/sky.ktx2") == (97, 2048, 1024)


def test_licence_other_than_cc0_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    _edit(root, lambda a: a[0].__setitem__("licence", "CC-BY-4.0"))
    assert check_manifest(root) == [f"{_first(root)}: licence 'CC-BY-4.0' is not CC0-1.0"]


def test_missing_licence_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    _edit(root, lambda a: a[0].pop("licence"))
    [failure] = check_manifest(root)
    assert failure.startswith(f"{_first(root)}: invalid entry") and "licence" in failure


def test_byte_count_mismatch_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    real = (root / _first(root)).stat().st_size
    _edit(root, lambda a: a[0].__setitem__("bytes", real + 1))
    assert check_manifest(root) == [f"{_first(root)}: bytes {real + 1} != file size {real}"]


def test_hash_mismatch_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    _edit(root, lambda a: a[0].__setitem__("sha256", "0" * 64))
    [failure] = check_manifest(root)
    assert failure.startswith(f"{_first(root)}: sha256 mismatch")


def test_truncated_ktx2_is_a_named_failure_not_a_crash(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    rel = _first(root)
    blob = b"short"
    (root / rel).write_bytes(blob)
    _edit(root, lambda a: a[0].update(sha256=hashlib.sha256(blob).hexdigest(), bytes=len(blob)))
    assert check_manifest(root) == [f"{rel}: {root / rel}: not a KTX2 file"]


def test_a_path_that_leaves_the_folder_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    _edit(root, lambda a: a[0].__setitem__("path", "../outside.ktx2"))
    assert "../outside.ktx2: path leaves the assets folder" in check_manifest(root)


def test_a_duplicate_entry_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    _edit(root, lambda a: a.append(dict(a[0])))
    assert check_manifest(root) == [f"{_first(root)}: listed twice"]


def test_missing_file_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    (root / _first(root)).unlink()
    assert check_manifest(root) == [f"{_first(root)}: file is missing"]


def test_unlisted_file_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    (root / "textures/realistic/1k/stray.ktx2").write_bytes(b"x")
    assert check_manifest(root) == ["textures/realistic/1k/stray.ktx2: not listed in the manifest"]


def test_a_1k_file_with_2k_pixels_fails(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    rel = _first(root)  # a 1k file
    assert "/1k/" in rel
    data = bytearray((root / rel).read_bytes())
    struct.pack_into("<II", data, 20, 2048, 2048)
    (root / rel).write_bytes(bytes(data))
    _edit(
        root,
        lambda a: a[0].update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)),
    )
    assert check_manifest(root) == [f"{rel}: 2048x2048 exceeds the 1k limit of 1024"]


def _first(root: Path) -> str:
    assets = json.loads((root / "manifest.json").read_text())["assets"]
    return next(a["path"] for a in assets if "kind" in a)


@pytest.mark.parametrize("res", ["1k", "2k"])
def test_every_texture_set_is_complete_per_resolution(res: str) -> None:
    paths = {a["path"] for a in json.loads((ASSETS / "manifest.json").read_text())["assets"]}
    for s in ("grass", "mulch", "soil", "gravel", "pavers", "flagstone", "concrete", "timber"):
        for m in ("color", "normal", "orm"):
            assert f"textures/realistic/{res}/{s}_{m}.ktx2" in paths
