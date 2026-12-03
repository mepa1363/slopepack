"""Check `assets/manifest.json` against the files (M9-01).

CC0 licence, sha256, byte count, resolution ceiling per tier, and no file the manifest does not
list. Returns failure strings; empty means clean.
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

MAX_EDGE = {"1k": 1024, "2k": 2048}


class AssetEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # the M4-06 record
    id: str
    path: str
    sha256: str
    bytes: int
    triangles: int
    licence: str
    source_url: str
    author: str | None
    category: str
    tier: Literal["low", "medium", "high"]
    # what a texture adds (M9-01)
    res: Literal["1k", "2k"]
    kind: Literal["texture", "hdri"]
    source_id: str
    placeholder: bool


def ktx2_header(path: Path) -> tuple[int, int, int]:
    """(vkFormat, pixelWidth, pixelHeight) of a KTX2 file."""
    head = path.read_bytes()[:28]
    if len(head) < 28 or head[:12] != b"\xabKTX 20\xbb\r\n\x1a\n":
        raise ValueError(f"{path}: not a KTX2 file")
    vk_format = struct.unpack_from("<I", head, 12)[0]
    width, height = struct.unpack_from("<II", head, 20)
    return vk_format, width, height


def check_manifest(root: Path) -> list[str]:
    failures: list[str] = []
    data = json.loads((root / "manifest.json").read_text())
    textures = [
        a for a in data["assets"] if "res" in a or "kind" in a
    ]  # models have their own checks (M4-06)
    manifest_paths = {
        a.get("path") for a in data["assets"]
    }  # fonts and models are checked elsewhere (M2-17, M4-06)
    listed: set[str] = set()
    base = root.resolve()
    for raw in textures:
        path = str(raw.get("path", "?"))
        if path in listed:
            failures.append(f"{path}: listed twice")
        listed.add(path)
        try:
            entry = AssetEntry.model_validate(raw)
        except ValidationError as err:
            fields = ",".join(str(e["loc"][0]) for e in err.errors())
            failures.append(f"{path}: invalid entry ({fields})")
            continue
        if entry.licence != "CC0-1.0":
            failures.append(f"{path}: licence {entry.licence!r} is not CC0-1.0")
        file = root / entry.path
        if not file.resolve().is_relative_to(base):
            failures.append(f"{path}: path leaves the assets folder")
            continue
        if not file.is_file():
            failures.append(f"{path}: file is missing")
            continue
        blob = file.read_bytes()
        if len(blob) != entry.bytes:
            failures.append(f"{path}: bytes {entry.bytes} != file size {len(blob)}")
        if hashlib.sha256(blob).hexdigest() != entry.sha256:
            failures.append(f"{path}: sha256 mismatch")
        if file.suffix == ".ktx2":
            try:
                _, width, height = ktx2_header(file)
            except ValueError as err:
                failures.append(f"{path}: {err}")
                continue
            if max(width, height) > MAX_EDGE[entry.res]:
                failures.append(
                    f"{path}: {width}x{height} exceeds the {entry.res} limit of "
                    f"{MAX_EDGE[entry.res]}"
                )
    for file in sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and p.name != "manifest.json" and not p.name.startswith(".")
    ):
        rel = file.relative_to(root).as_posix()
        if rel not in listed and rel not in manifest_paths:
            failures.append(f"{rel}: not listed in the manifest")
    return failures
