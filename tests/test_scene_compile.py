"""Offline compiler acceptance using the existing manual and Explore lot fixtures."""

import json
import struct
from pathlib import Path

import numpy as np
import pytest
from affine import Affine
from shapely.geometry import Point, Polygon
from typer.testing import CliRunner

from slopepack.cli import app
from slopepack.design import Sigmas, Surface
from slopepack.packschema import Origin
from slopepack.qa_calibration import content_sha256
from slopepack.scene_contract import Geometry, SceneManifest, three_to_local, to_project
from slopepack.scene_geometry import surface_mesh
from slopepack.steps.package import origin_height, package
from slopepack.steps.scene import _footprint_id, compile_scene
from tests.conftest import make_plane_lot
from tests.test_package import _with_options


def _snapshot(paths) -> dict[Path, str]:
    return {
        path: content_sha256(path) for root in paths for path in root.rglob("*") if path.is_file()
    }


def _geometry(manifest_path, item, *, visible=False):
    asset = (item.visible_geometry if visible else None) or item.geometry
    path = manifest_path.parent / asset.path
    assert content_sha256(path) == asset.sha256
    return Geometry.model_validate_json(path.read_bytes())


def _rendered_vertices(glb: Path):
    data = glb.read_bytes()
    magic, version, length, json_length, json_tag = struct.unpack_from("<4sIII4s", data)
    assert (magic, version, length, json_tag) == (b"glTF", 2, len(data), b"JSON")
    header = json.loads(data[20 : 20 + json_length])
    offset = 20 + json_length
    bin_length, bin_tag = struct.unpack_from("<I4s", data, offset)
    assert bin_tag == b"BIN\0" and bin_length == len(data) - offset - 8
    for node in header["nodes"]:
        (primitive,) = header["meshes"][node["mesh"]]["primitives"]
        accessor = header["accessors"][primitive["attributes"]["POSITION"]]
        view = header["bufferViews"][accessor["bufferView"]]
        assert accessor["type"] == "VEC3" and accessor["componentType"] == 5126
        positions = np.frombuffer(
            data,
            dtype="<f4",
            offset=offset + 8 + view["byteOffset"],
            count=3 * accessor["count"],
        ).reshape((-1, 3))
        index = header["accessors"][primitive["indices"]]
        index_view = header["bufferViews"][index["bufferView"]]
        assert index["type"] == "SCALAR" and index["componentType"] == 5125
        indices = np.frombuffer(
            data, dtype="<u4", offset=offset + 8 + index_view["byteOffset"], count=index["count"]
        )
        assert node["extras"]["object_id"] == node["name"]
        points = [three_to_local(tuple(map(float, row))) for row in positions]
        yield node["name"], (points, indices.tolist(), primitive["mode"])


def test_manual_scene_retains_ground_terrace_breaks_and_wall_levels(lot, tmp_path: Path) -> None:
    _with_options(lot)
    package(lot, no_pdf=True)
    sources = _snapshot([lot.work, lot.pack]) | {
        path: content_sha256(path) for path in (lot.lock, lot.root / "options.gpkg")
    }
    dest = tmp_path / "manual"
    result = CliRunner().invoke(
        app, ["scene", "--lot", str(lot.root), "--output", str(dest), "--option", "A"]
    )
    assert result.exit_code == 0, result.output or repr(result.exception)
    manifest_path = dest / "scene.json"
    scene = SceneManifest.model_validate_json(manifest_path.read_bytes())
    existing_pack = json.loads((lot.pack / "pack.json").read_bytes())
    assert scene.origin.model_dump() == existing_pack["origin"]
    assert scene.accepted_surface_sha256 == (lot.work / "check_surface.sha256").read_text()
    assert scene.design.selection == "A"
    assert scene.design.checks.sha256 == content_sha256(lot.work / "checks.json")
    (status,) = scene.surface_masks
    assert status.asset.sha256 == content_sha256(lot.work / "dem_mask.tif")
    assert (dest / status.asset.path).read_bytes() == (lot.work / "dem_mask.tif").read_bytes()
    baseline_path = compile_scene(lot, tmp_path / "baseline")
    baseline = SceneManifest.model_validate_json(baseline_path.read_bytes())
    terrain = next(item for item in scene.objects if item.kind == "terrain")
    assert (
        terrain.geometry
        == next(item for item in baseline.objects if item.kind == "terrain").geometry
    )
    assert terrain.visible_geometry is not None
    active = _geometry(manifest_path, terrain, visible=True)
    for i in range(0, len(active.indices), 3):
        triangle = Polygon([active.vertices[j][:2] for j in active.indices[i : i + 3]])
        assert not triangle.covers(Point(-7.7, 8.1))
    assert any(item.kind == "keep" and item.protected for item in scene.objects)
    assert all(
        item.height_basis == "unavailable" for item in scene.objects if item.kind == "building"
    )
    glb_path = dest / scene.glb.path
    assert content_sha256(glb_path) == scene.glb.sha256
    meshes = dict(_rendered_vertices(glb_path))
    for item in scene.objects:
        if item.geometry is None:
            assert item.id not in meshes
            continue
        expected = _geometry(manifest_path, item, visible=True)
        points, indices, mode = meshes[item.id]
        assert np.max(np.linalg.norm(np.subtract(points, expected.vertices), axis=1)) <= 0.01
        assert indices == expected.indices
        assert mode == (4 if expected.primitive == "triangles" else 1)
    wall = next(item for item in scene.objects if item.kind == "wall")
    absolute = [to_project(point, scene.origin) for point in meshes[wall.id][0]]
    assert {(p[0], round(p[2], 2)) for p in absolute} == {(705012, 1000.7), (705012, 1002.0)}
    assert max(p[1] for p in absolute) - min(p[1] for p in absolute) == 8
    repeat = tmp_path / "repeat"
    compile_scene(lot, repeat, option="A")
    paths = [p.relative_to(dest) for p in dest.rglob("*") if p.is_file()]
    assert all((dest / p).read_bytes() == (repeat / p).read_bytes() for p in paths)
    assert all(content_sha256(path) == digest for path, digest in sources.items())


def test_exploration_deck_stays_level_on_the_baseline(lot, tmp_path: Path) -> None:
    make_plane_lot(lot, a=0, b=-0.25)
    layout = {
        "source": "Synthetic design fixture",
        "date": "2026-11-27",
        "deck_start": [0, 2],
        "direction": [0, 1],
        "width_m": 4,
        "extended_depth_m": 8,
        "hybrid_depth_m": 4,
        "planting": [-8, 6, -3, 16],
        "play": [-2.1, 12.1, -1.9, 16],
        "route": [[-3, 4], [-2.5, 8], [-2, 13]],
    }
    (lot.root / "exploration.json").write_text(json.dumps(layout))
    path = compile_scene(lot, tmp_path / "deck", idea="deck")
    scene = SceneManifest.model_validate_json(path.read_bytes())
    assert scene.design.deck_depth_m == 8
    deck = _geometry(path, next(item for item in scene.objects if item.kind == "deck"))
    assert {vertex[1] for vertex in deck.vertices} == {2, 10}
    assert {vertex[0] for vertex in deck.vertices} == {-2, 2}
    assert {to_project(vertex, scene.origin)[2] for vertex in deck.vertices} == {994.5}
    assert 994.5 - (1000 - 0.25 * 30) == 2.0

    hybrid_path = compile_scene(lot, tmp_path / "hybrid", idea="hybrid")
    hybrid = SceneManifest.model_validate_json(hybrid_path.read_bytes())
    assert {"deck", "planting", "play", "route"} <= {item.kind for item in hybrid.objects}
    assert scene.accepted_surface_sha256 == hybrid.accepted_surface_sha256
    assert scene.objects[0].geometry == hybrid.objects[0].geometry
    assert scene.cameras == hybrid.cameras


def test_missing_selected_geometry_fails_without_publishing(lot, tmp_path: Path) -> None:
    make_plane_lot(lot, a=0, b=0)
    missing = tmp_path / "missing"
    with pytest.raises(FileNotFoundError, match="exploration.json"):
        compile_scene(lot, missing, idea="deck")
    assert not missing.exists()


@pytest.mark.parametrize("change", ["dem.tif", "dem_sources.json", "project.lock"])
def test_scene_refuses_an_unaccepted_base_revision(lot, tmp_path: Path, change: str) -> None:
    make_plane_lot(lot, a=0, b=0)
    if change == "project.lock":
        lot.lock.unlink()
    else:
        with (lot.work / change).open("ab") as stream:
            stream.write(b" ")
    output = tmp_path / "unaccepted"
    with pytest.raises(ValueError, match="no current accepted clipped surface"):
        compile_scene(lot, output)
    assert not output.exists()


def test_sub_metre_terrain_shares_vertices_across_cells() -> None:
    surface = Surface(
        np.full((10, 10), 1000.5),
        np.ones((10, 10), dtype=np.uint8),
        Affine(0.1, 0, 705000, 0, -0.1, 5659000),
        Sigmas(0.1, None, 0.5, None),
    )
    mesh = surface_mesh(surface, Origin(e=705000, n=5659000, h=1000, method="synthetic"))
    assert len(mesh.vertices) == len(set(mesh.indices)) == 100
    assert len(mesh.indices) == 9 * 9 * 6


def test_origin_mean_uses_float64_for_rounding() -> None:
    raw = np.full((32, 32), 1000.5, dtype=np.float32)
    raw[-1, -1] += 0.001
    assert origin_height(raw, np.ones_like(raw)) == 1001


def test_protected_building_identity_survives_with_a_source_id() -> None:
    first = {"id": "outline-27", "geometry": {"old": True}}
    updated = first | {"geometry": {"old": False}}
    assert _footprint_id(first, 1) == _footprint_id(updated, 3)
    assert _footprint_id({"geometry": {"old": True}}, 1) == _footprint_id(
        {"geometry": {"old": False}}, 1
    )
