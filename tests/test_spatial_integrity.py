"""Counterexamples originally captured in the independent MVP audit."""

import json

import pytest
from shapely.geometry import box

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
    assert any(
        c["kind"] == "terrace_outside_parcel" and c["overlap_m2"]["value"] == 6 for c in conflicts
    )
    with pytest.raises(ValueError, match="parcel"):
        compile_scene(lot, tmp_path / "unsafe", option="A")
    derive(lot)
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
    from shapely.geometry import Polygon, shape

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
