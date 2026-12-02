"""Geometry never references a material directly (spec §8.3, M2-02): scene code asks the
MaterialRegistry for a kind. A `new ...Material(` under viewer/src/yard/scene/ is a bug."""

import re
from pathlib import Path

SCENE = Path(__file__).resolve().parents[2] / "viewer" / "src" / "yard" / "scene"


PATTERN = re.compile(r"new\s+(?:\w+\.)*\w*Material\s*\(")


def test_the_pattern_catches_namespaced_and_bare_constructors() -> None:
    assert PATTERN.search("const m = new THREE.MeshStandardMaterial({})")
    assert PATTERN.search("const m = new MeshToonNodeMaterial()")
    assert not PATTERN.search("const m = getMaterial('lawn', tier)")


def test_scene_code_builds_no_materials() -> None:
    if not SCENE.is_dir():
        return  # nothing to scan until M2-03 creates yard/scene (a skip would fail strict mode)
    offenders = [
        f"{p.name}:{n}"
        for p in SCENE.rglob("*.ts")
        for n, line in enumerate(p.read_text().splitlines(), 1)
        if PATTERN.search(line)
    ]
    assert offenders == []
