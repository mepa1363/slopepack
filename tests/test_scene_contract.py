"""Exact-answer fixtures for the portable scene and camera conventions."""

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from slopepack.scene_contract import (
    Geometry,
    SceneManifest,
    project_to_local,
    project_to_pixel,
    three_to_local,
    to_project,
    to_three,
)

FIXTURE = Path(__file__).parent / "fixtures" / "spatial" / "scene-v1.json"


def test_synthetic_scene_and_geometry_hashes() -> None:
    scene = SceneManifest.model_validate_json(FIXTURE.read_bytes())
    for item in scene.objects:
        if item.geometry is not None:
            data = (FIXTURE.parent / item.geometry.path).read_bytes()
            assert hashlib.sha256(data).hexdigest() == item.geometry.sha256
            Geometry.model_validate_json(data)
    assert scene.objects[1].height_basis == "assumed"
    assert scene.objects[3].geometry is None
    assert scene.objects[3].omission_reason == "Fence profile unavailable"
    assert SceneManifest.model_validate_json(scene.model_dump_json()) == scene


def test_exact_origin_and_axis_conversion() -> None:
    scene = SceneManifest.model_validate_json(FIXTURE.read_bytes())
    project = (700004.125, 5649997.25, 1101.5)
    local = (4.125, -2.75, 1.5)
    assert project_to_local(project, scene.origin) == local
    assert to_project(local, scene.origin) == project
    assert to_three(local) == (4.125, 1.5, 2.75)
    assert three_to_local(to_three(local)) == local


def test_camera_projection_on_non_square_grid() -> None:
    perspective, plan = SceneManifest.model_validate_json(FIXTURE.read_bytes()).cameras
    for camera in (perspective, plan):
        assert camera.aspect == 2
        assert project_to_pixel((0, 0, 0), camera) == (400, 200, 10)
        assert project_to_pixel((5, 2.5, 0), camera) == pytest.approx((500, 150, 10))
        assert project_to_pixel((0, 0, 11), camera) is None
        assert project_to_pixel((0, 0, -11), camera) is None
    assert project_to_pixel((5, 2.5, 5), perspective) == pytest.approx((600, 100, 5))
    assert project_to_pixel((5, 2.5, 5), plan) == (500, 150, 5)


@pytest.mark.parametrize(
    ("section", "value", "error"),
    [
        ("version", 2, "literal"),
        ("accepted_surface_sha256", "unknown", "pattern"),
        ("origin.crs", "EPSG:4326", "literal"),
        ("design.deck_depth_m", None, "effective deck depth"),
        ("design.selection", "treehouse", "exploration selection"),
        ("objects.0.provenance", ["missing"], "provenance"),
        ("objects.1.id", "terrain:accepted", "unique"),
        ("objects.1.height_reason", None, "height reason"),
        ("objects.1.height_basis", "confirmed", "height provenance conflicts"),
        ("objects.3.omission_reason", None, "omission reason"),
        ("objects.0.geometry.path", "../terrain.json", "relative"),
        ("cameras.0.up", [0, 0, 1], "collinear"),
        ("cameras.0.target", [0, 0, 10], "nonzero"),
        ("cameras.0.near_m", 30, "near"),
        ("cameras.0.width_px", 0, "greater than"),
    ],
)
def test_invalid_manifest_is_rejected(section: str, value: object, error: str) -> None:
    document = json.loads(FIXTURE.read_bytes())
    *parents, field = section.split(".")
    entry = document
    for part in parents:
        entry = entry[int(part)] if isinstance(entry, list) else entry[part]
    entry[field] = value
    with pytest.raises(ValidationError, match=error):
        SceneManifest.model_validate(document)


def test_invalid_geometry_index_is_rejected() -> None:
    with pytest.raises(ValidationError, match="index"):
        Geometry(primitive="triangles", vertices=[(0, 0, 0), (1, 0, 0)], indices=[0, 1, 2])


def test_accepted_terrain_requires_vertical_provenance() -> None:
    document = json.loads(FIXTURE.read_bytes())
    document["provenance"]["ground.measured"].update(
        dims=2,
        sigma_v_m=None,
        sigma_h_m=0.1,
    )
    with pytest.raises(ValidationError, match="3D existing-ground provenance"):
        SceneManifest.model_validate(document)
