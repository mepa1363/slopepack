"""M2-17: the two HUD fonts are self-hosted, OFL-licensed, hashed and listed in the manifest."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
HUD = ROOT / "viewer" / "src" / "yard" / "hud"
YS, AH = "fonts/young-serif", "fonts/atkinson-hyperlegible"
JSD = "https://cdn.jsdelivr.net/npm/@fontsource"
# The pinned @fontsource 5.3.0 files the owner approved (jsDelivr's published hashes, as hex).
PINNED = {
    f"{YS}/young-serif-latin-400-normal.woff2": (
        26992,
        "6ba68b9927ad2a640d32cbea050ffc2b5d0ae6cbaa785afe470da9d6bf0ef39f",
    ),
    f"{YS}/OFL.txt": (4396, "ea3081eef60700a513afba76c1b7130facee06be5d221b19a20b75aa52665e06"),
    f"{AH}/atkinson-hyperlegible-latin-400-normal.woff2": (
        17208,
        "d64ba838ef5472bba248620ec4fd8b5aa7cf0db2908e0bb230600caf279ba7bc",
    ),
    f"{AH}/atkinson-hyperlegible-latin-700-normal.woff2": (
        17524,
        "140e2bd25a7315c8a062508391426b0d8c3297400c947b8d847be28f73a199f0",
    ),
    f"{AH}/OFL.txt": (4603, "e137caeef2ff7c04fbf87078ad09cf3dcba8a3a58a4aa4e2f399d42c50bc4b18"),
}


def _fonts() -> dict[str, dict]:
    data = json.loads((ASSETS / "manifest.json").read_text())
    return {a["path"]: a for a in data["assets"] if a.get("category") == "fonts"}


def test_the_manifest_lists_exactly_the_five_approved_font_files() -> None:
    assert sorted(_fonts()) == sorted(PINNED)


def test_hashes_and_sizes_are_the_pinned_ones_and_the_files_match() -> None:
    import hashlib

    for path, (size, sha) in PINNED.items():
        record = _fonts()[path]
        assert (record["bytes"], record["sha256"]) == (size, sha), path
        blob = (ASSETS / path).read_bytes()
        assert (len(blob), hashlib.sha256(blob).hexdigest()) == (size, sha), path


def test_font_records_carry_licence_source_and_version() -> None:
    for path, record in _fonts().items():
        assert "res" not in record and "kind" not in record, path  # those mark a CC0 texture
        if path.endswith(".woff2"):
            assert (ASSETS / path).read_bytes()[:4] == b"wOF2"
            assert record["licence"] == "OFL-1.1" and record["role"] == "font"
            assert record["name"] in {"Young Serif", "Atkinson Hyperlegible"}
            assert record["version"].endswith("@5.3.0")
            assert record["source_url"].startswith(JSD)
            licence = _fonts()[record["licence_file"]]
            assert licence["role"] == "licence"
            assert Path(record["licence_file"]).parent == Path(path).parent
        else:
            assert "SIL Open Font License, Version 1.1" in (ASSETS / path).read_text()


def test_font_faces_load_only_the_three_files_and_swap() -> None:
    css = (HUD / "fonts.css").read_text()
    urls = re.findall(r'url\("([^"]+)"\)', css)
    resolved = sorted((HUD / u).resolve().relative_to(ASSETS.resolve()).as_posix() for u in urls)
    assert resolved == sorted(p for p in PINNED if p.endswith(".woff2"))
    assert css.count("@font-face") == 3 and css.count("font-display: swap") == 3


def test_tokens_keep_the_system_font_fallbacks() -> None:
    tokens = (HUD / "tokens.css").read_text()
    assert '"Young Serif", Georgia, serif' in tokens
    assert '"Atkinson Hyperlegible", system-ui, sans-serif' in tokens


@pytest.mark.parametrize("path", sorted(PINNED))
def test_every_font_file_is_inside_the_assets_folder(path: str) -> None:
    assert (ASSETS / path).resolve().is_relative_to(ASSETS.resolve())
