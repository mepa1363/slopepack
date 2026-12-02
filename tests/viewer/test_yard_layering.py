"""Geometry never references a material directly (spec §8.2, M2-02): scene code asks the
MaterialRegistry for a kind. A `new ...Material(` under viewer/src/yard/scene/ is a bug."""

import re
from pathlib import Path

SCENE = Path(__file__).resolve().parents[2] / "viewer" / "src" / "yard" / "scene"


def test_scene_code_builds_no_materials() -> None:
    offenders = [
        f"{p.name}:{n}"
        for p in SCENE.rglob("*.ts")
        for n, line in enumerate(p.read_text().splitlines(), 1)
        if re.search(r"new\s+\w*Material\s*\(", line)
    ]
    assert offenders == []
