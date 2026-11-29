"""Counterexamples originally captured in the independent MVP audit."""

import json

import pytest
from shapely.affinity import translate
from shapely.geometry import Polygon, box, mapping, shape
from shapely.ops import unary_union

from slopepack.steps.check import check
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.scene import compile_scene
from tests.conftest import make_plane_lot
from tests.synthetic import feature, write_options


def test_parcel_failure_reaches_checks_and_both_delivery_paths(lot, tmp_path):
    make_plane_lot(lot, a=0.0, b=0.0)
    patio = feature(
        box(704999, 5659022, 705001, 5659028), option="A", level_m=1000, surface="patio"
    )
    write_options(lot.root / "options.gpkg", terraces=[patio])
    check(lot)
    conflicts = json.loads((lot.work / "checks.json").read_text())["options"][0]["conflicts"]
    (conflict,) = [c for c in conflicts if c["kind"] == "terrace_outside_parcel"]
    assert conflict["overlap_m2"]["value"] == 6
    assert shape(conflict["geometry_projected"]).equals(box(704999, 5659022, 705000, 5659028))
    with pytest.raises(ValueError, match="parcel"):
        compile_scene(lot, tmp_path / "unsafe", option="A")
    derive(lot)
    with pytest.raises(ValueError, match="parcel"):
        package(lot, no_pdf=True)


def test_parcel_hole_is_the_conflict_and_nearby_alternative_publishes(lot, tmp_path):
    from ezdxf import readfile

    from slopepack import gdalcli
    from slopepack.scene_contract import SceneManifest, to_project
    from slopepack.steps.clip import clip
    from tests.test_scene_compile import _rendered_vertices

    make_plane_lot(lot, a=0.0, b=0.0)
    site_path = lot.work / "site.json"
    site = json.loads(site_path.read_text())
    hole = box(705001, 5659023, 705002, 5659025)
    site["parcel"]["geometry"] = mapping(shape(site["parcel"]["geometry"]).difference(hole))
    site_path.write_text(json.dumps(site))
    clip(lot)

    def write_patio(geometry):
        write_options(
            lot.root / "options.gpkg",
            terraces=[feature(geometry, option="A", level_m=1000, surface="patio")],
        )
        check(lot)

    write_patio(box(705000, 5659022, 705003, 5659026))
    doc = json.loads((lot.work / "checks.json").read_text())
    (conflict,) = doc["options"][0]["conflicts"]
    assert conflict["overlap_m2"]["value"] == 2
    assert shape(conflict["geometry_projected"]).equals(hole)
    with pytest.raises(ValueError, match="parcel"):
        compile_scene(lot, tmp_path / "rejected", option="A")
    derive(lot)
    with pytest.raises(ValueError, match="parcel"):
        package(lot, no_pdf=True)

    alternative = box(705003, 5659022, 705006, 5659026)
    write_patio(alternative)
    package(lot, no_pdf=True)
    accepted = compile_scene(lot, tmp_path / "accepted", option="A")
    manifest = SceneManifest.model_validate_json(accepted.read_bytes())
    assert manifest.design.selection == "A"
    doc = json.loads((lot.pack / "pack.json").read_text())
    assert doc["checks"]["options"][0]["conflicts"] == []
    (rings,) = doc["options"][0]["terraces"][0]["polygons"]
    origin = doc["origin"]
    assert translate(Polygon(rings[0], rings[1:]), origin["e"], origin["n"]).equals(alternative)
    terrace_id = next(item.id for item in manifest.objects if item.kind == "terrace")
    points, indices, _ = dict(_rendered_vertices(accepted.parent / manifest.glb.path))[terrace_id]
    projected = [to_project(point, manifest.origin)[:2] for point in points]
    rendered = unary_union(
        [Polygon([projected[i] for i in indices[j : j + 3]]) for j in range(0, len(indices), 3)]
    )
    assert rendered.equals(alternative)
    (terrace,) = gdalcli.read_layer(lot.pack / "data" / "site.gpkg", "terraces")
    assert shape(terrace["geometry"]).equals(alternative)
    dxf = readfile(lot.pack / "site.dxf")
    (ring,) = dxf.modelspace().query('LWPOLYLINE[layer=="OPT_A_TERRACE"]')
    assert shape({"type": "Polygon", "coordinates": [ring.get_points("xy")]}).equals(alternative)


@pytest.mark.parametrize("keep_x", [704999.0, 704999.5])
def test_parcel_validation_uses_the_terrace_after_protection_cutout(lot, tmp_path, keep_x):
    make_plane_lot(lot, a=0.0, b=0.0)
    patio = box(704999, 5659022, 705001, 5659028)
    keep = box(keep_x, 5659022, 705000, 5659028)
    write_options(
        lot.root / "options.gpkg",
        terraces=[feature(patio, option="A", level_m=1000, surface="patio")],
        keep=[feature(keep, kind="tree")],
    )
    check(lot)
    doc = json.loads((lot.work / "checks.json").read_text())
    parcel_conflicts = [
        c for c in doc["options"][0]["conflicts"] if c["kind"] == "terrace_outside_parcel"
    ]
    derive(lot)
    if keep_x == 704999.0:
        assert parcel_conflicts == []
        compile_scene(lot, tmp_path / "accepted", option="A")
        package(lot, no_pdf=True)
    else:
        (conflict,) = parcel_conflicts
        assert conflict["overlap_m2"]["value"] == 3
        assert shape(conflict["geometry_projected"]).equals(box(704999, 5659022, keep_x, 5659028))
        with pytest.raises(ValueError, match="parcel"):
            compile_scene(lot, tmp_path / "rejected", option="A")
        with pytest.raises(ValueError, match="parcel"):
            package(lot, no_pdf=True)


def test_protection_and_cross_slope_reach_baseline_and_delivery(lot, tmp_path):
    make_plane_lot(lot, a=0.4, b=-0.25)
    layout = dict(
        source="Analytic fixture",
        date="2026-11-27",
        deck_start=[0, 2],
        direction=[0, 1],
        width_m=4,
        extended_depth_m=8,
        hybrid_depth_m=4,
        planting=[-8, 6, -3, 16],
        play=[-2.1, 12.1, -1.9, 16],
        route=[[-3, 4], [-2.5, 8], [-2, 13]],
    )
    (lot.root / "exploration.json").write_text(json.dumps(layout))
    write_options(
        lot.root / "options.gpkg",
        terraces=[
            feature(box(705004, 5659028, 705008, 5659030), option="A", level_m=996, surface="bed")
        ],
        keep=[feature(box(705014.5, 5659023, 705015.5, 5659024), kind="tree")],
    )
    check(lot)
    baseline = json.loads(compile_scene(lot, tmp_path / "base").read_text())
    assert any(o["kind"] == "keep" and o["protected"] for o in baseline["objects"])
    derive(lot)
    for publish in (
        lambda: compile_scene(lot, tmp_path / "deck", idea="deck", deck_depth=4),
        lambda: package(lot, no_pdf=True),
    ):
        with pytest.raises(ValueError) as caught:
            publish()
        assert "1.00 m²" in str(caught.value) and "-0.80 m" in str(caught.value)
    assert not (tmp_path / "deck").exists()


def test_protected_cutout_reaches_export_and_tampered_normalization_is_refused(lot):
    from slopepack import gdalcli
    from tests.test_package import _with_options

    _with_options(lot)
    package(lot, no_pdf=True)
    doc = json.loads((lot.pack / "pack.json").read_text())
    terrace = doc["options"][0]["terraces"][0]["polygons"][0]
    keep = doc["keep"][0]["polygons"][0]
    assert Polygon(terrace[0], terrace[1:]).intersection(Polygon(keep[0])).area == 0
    normalized = lot.work / "options.json"
    data = json.loads(normalized.read_text())
    area = shape(data["keep"][0]["geometry"])
    first = data["options"][0]["terraces"][0]
    assert shape(first["geometry"]).intersection(area).area == 0
    exports = list((lot.pack / "data").glob("*.gpkg"))
    assert len(exports) == 1
    for feat in gdalcli.read_layer(exports[0], "terraces"):
        assert shape(feat["geometry"]).intersection(area).area == 0
    first["geometry"] = data["keep"][0]["geometry"]
    normalized.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="stale"):
        package(lot, no_pdf=True)


@pytest.mark.parametrize("kind", ["planting", "route", "play"])
def test_interior_missing_support_blocks_exploration(kind):
    import numpy as np
    from affine import Affine
    from shapely.geometry import LineString

    from slopepack.design import Surface
    from slopepack.packschema import Origin
    from slopepack.spatial_integrity import validate_exploration_ground

    origin = Origin(e=0, n=0, h=0, method="known fixture")
    mask = np.ones((8, 8), dtype="uint8")
    mask[4, 4] = 0
    grid = Surface(np.zeros((8, 8)), mask, Affine(1, 0, 0, 0, -1, 8), None)
    polygon = box(1, 1, 7, 7)
    line = LineString([(1, 3.5), (7, 3.5)])
    with pytest.raises(ValueError, match=kind):
        validate_exploration_ground(
            grid, origin, [(kind, line if kind == "route" else polygon)], [], (1, 1)
        )


@pytest.mark.parametrize("status", [0, 2], ids=["nodata", "inferred"])
def test_manual_publishers_refuse_unsupported_cells_inside_a_terrace(lot, tmp_path, status):
    import rasterio

    from slopepack.project import Lock
    from slopepack.steps.fuse import surface_inputs

    make_plane_lot(lot, a=0, b=0)
    accepted = surface_inputs(lot, False)
    mask = accepted[1]
    with rasterio.open(mask, "r+") as ds:
        data = ds.read(1)
        row, col = ds.index(705005.5, 5659025.5)
        assert data[row, col] == 1
        data[row, col] = status
        ds.write(data, 1)
    lock = Lock(lot.lock)
    lock.record("clip", lock.steps["clip"]["inputs"], accepted)

    design = box(705003, 5659023, 705008, 5659028)
    write_options(
        lot.root / "options.gpkg",
        terraces=[feature(design, option="A", level_m=1000, surface="patio")],
    )
    check(lot)
    checked = json.loads((lot.work / "checks.json").read_text())
    (finding,) = checked["options"][0]["publication_findings"]
    assert finding["status"] == "unknown" and finding["code"] == "unsupported"
    assert shape(finding["geometry_projected"]).area == pytest.approx(4)
    derive(lot)
    with pytest.raises(ValueError, match="missing or inferred ground"):
        compile_scene(lot, tmp_path / "unsafe", option="A")
    with pytest.raises(ValueError, match="missing or inferred ground"):
        package(lot, no_pdf=True)

    corrected = box(705003, 5659029, 705008, 5659034)
    write_options(
        lot.root / "options.gpkg",
        terraces=[feature(corrected, option="A", level_m=1000, surface="patio")],
    )
    check(lot)
    assert compile_scene(lot, tmp_path / "accepted", option="A").exists()
    package(lot, no_pdf=True)
    assert (lot.pack / "site.dxf").is_file()


@pytest.mark.parametrize("status", [0, 2], ids=["nodata", "inferred"])
def test_manual_wall_on_unsupported_grid_edge_cannot_ship(lot, tmp_path, status):
    import rasterio
    from ezdxf import readfile
    from shapely.geometry import LineString

    from slopepack.project import Lock
    from slopepack.steps.fuse import surface_inputs

    make_plane_lot(lot, a=0, b=0)
    accepted = surface_inputs(lot, False)
    with rasterio.open(accepted[1], "r+") as ds:
        data = ds.read(1)
        first, col = ds.index(705006.5, 5659030.5)
        last, _ = ds.index(705006.5, 5659021.5)
        data[first : last + 1, col] = status
        ds.write(data, 1)
    lock = Lock(lot.lock)
    lock.record("clip", lock.steps["clip"]["inputs"], accepted)

    def write_wall(easting):
        design = box(705002, 5659023, easting, 5659028)
        wall = LineString([(easting, 5659023), (easting, 5659028)])
        write_options(
            lot.root / "options.gpkg",
            terraces=[feature(design, option="A", level_m=1001, surface="patio")],
            walls=[feature(wall, option="A", type="block")],
        )
        check(lot)

    write_wall(705005.5)
    derive(lot)
    with pytest.raises(ValueError, match="ground along wall"):
        compile_scene(lot, tmp_path / "unsafe-wall", option="A")
    with pytest.raises(ValueError, match="ground along wall"):
        package(lot, no_pdf=True)

    write_wall(705005.496)
    assert compile_scene(lot, tmp_path / "accepted-wall", option="A").exists()
    package(lot, no_pdf=True)
    packed = json.loads((lot.pack / "pack.json").read_text())
    wall = packed["options"][0]["walls"][0]
    assert all(x + packed["origin"]["e"] == 705005.496 for x, _ in wall["coords"])
    dxf = readfile(lot.pack / "site.dxf")
    (alignment,) = dxf.modelspace().query('LWPOLYLINE[layer=="OPT_A_WALL"]')
    assert alignment.get_points("xy") == [(705005.496, 5659023), (705005.496, 5659028)]
