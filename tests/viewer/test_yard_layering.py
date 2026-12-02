"""Geometry never references a material directly (spec §8.3, M2-02): scene code asks the
MaterialRegistry for a kind. A `new ...Material(` under viewer/src/yard/scene/ is a bug."""

import re
from pathlib import Path

SCENE = Path(__file__).resolve().parents[2] / "viewer" / "src" / "yard" / "scene"


# massing.ts is the P1a/P1b port (M2-03) and still builds its own materials, because
# viewer/tests/massing.test.ts asserts their colour and opacity. The count is exact: lowering it
# means lowering this number in the same change; moving them behind the registry is tracked in
# ADR 0029 (M2-03 notes).
LEGACY_MATERIAL_SITES = {"massing.ts": 5}

PATTERN = re.compile(r"new\s+(?:\w+\.)*\w*Material\s*\(")


def test_the_pattern_catches_namespaced_and_bare_constructors() -> None:
    assert PATTERN.search("const m = new THREE.MeshStandardMaterial({})")
    assert PATTERN.search("const m = new MeshToonNodeMaterial()")
    assert not PATTERN.search("const m = getMaterial('lawn', tier)")


def test_scene_code_builds_no_materials() -> None:
    assert SCENE.is_dir(), "viewer/src/yard/scene moved: update this test"
    found = {
        str(p.relative_to(SCENE)): len(PATTERN.findall(p.read_text())) for p in SCENE.rglob("*.ts")
    }
    found = {k: v for k, v in found.items() if v or k in LEGACY_MATERIAL_SITES}
    assert found == LEGACY_MATERIAL_SITES
