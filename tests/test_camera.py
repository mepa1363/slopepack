"""slopepack.camera: the moved Camera and the pinhole camera for a photo (ADR 0021, 0026)."""

import ast
from pathlib import Path

import pytest

from slopepack import camera, scene_contract
from slopepack.camera import pinhole_camera, project_to_pixel
from tests.pose_helpers import EYE, POINTS, F, H, W, project, true_rotvec


def test_scene_contract_re_exports_the_same_objects() -> None:
    for name in ("Camera", "Perspective", "Orthographic", "project_to_pixel", "StableID"):
        assert getattr(scene_contract, name) is getattr(camera, name)


def test_camera_module_does_not_import_scene_contract() -> None:
    imported: set[str] = set()
    for node in ast.walk(ast.parse(Path(camera.__file__).read_text())):
        if isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert not any("scene_contract" in name for name in imported)


def test_pinhole_camera_reprojects_known_points_under_half_a_pixel() -> None:
    cam = pinhole_camera("photo:test", true_rotvec(), EYE, F, W, H)
    for point in POINTS:
        u, v, depth = project_to_pixel(point, cam)
        assert (u, v) == pytest.approx(project(point), abs=0.5)
        assert (u, v) == pytest.approx(project(point), abs=1e-6)
        assert depth > 0


def test_pinhole_camera_model_is_the_pinhole_formula() -> None:
    # Identity rotation: camera x right, y down, z forward. A point 10 m ahead, 1 m right, 2 m down.
    cam = pinhole_camera("photo:id", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 1000.0, 800, 600)
    u, v, depth = project_to_pixel((1.0, 2.0, 10.0), cam)
    assert (u, v, depth) == pytest.approx((400 + 100.0, 300 + 200.0, 10.0))
