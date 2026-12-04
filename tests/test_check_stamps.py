"""check with Shape stamps (M3-11a): exact answers on the plane z = 1000 + 0.1 (x - 705000).

The pad is 10 x 8 m (705002..705012, 5659022..5659030) on 1 m cells. Its cell centres sit at
x = .5 steps, so the ground under it runs 1000.25 to 1001.15 and its mean is 1000.7.
"""

import math

import pytest
from shapely.geometry import LineString, box

from slopepack import gdalcli
from slopepack.checkschema import ChecksDoc
from slopepack.grading import cut_fill_design, grid_of, rasterize_stamps, specs_from_stamps
from slopepack.options import OptionsError, load_options
from slopepack.steps.check import _surface, check
from tests.conftest import make_plane_lot
from tests.synthetic import feature, stamp_feature, write_options

pytestmark = pytest.mark.skipif(
    not (gdalcli.shutil.which("ogr2ogr") and gdalcli.shutil.which("ogrinfo")), reason="no GDAL"
)

PAD = box(705_002, 5_659_022, 705_012, 5_659_030)
SID = "00000000000000000000000000000051"
BID = "00000000000000000000000000000061"


def pad(level: float, edges: str = "wwww", ratio: float = 3.0, option: str = "A"):
    return stamp_feature(
        "terrace",
        PAD,
        {
            "level_m": (level, "user-set"),
            "edges": (edges, "user-set"),
            "batter_ratio": (ratio, "default"),
        },
        option=option,
        studio_id=SID,
    )


def brush():
    line = LineString([(705_003, 5_659_026), (705_009, 5_659_026)])
    params = {"mode": ("raise", "user-set"), "radius_m": (1.0, "user-set"),
              "strength_m": (0.3, "user-set")}  # fmt: skip
    return stamp_feature("concept_brush", line, params, studio_id=BID)


def make_lot(lot, stamps, **layers):
    make_plane_lot(lot, a=0.1, b=0.0)
    write_options(lot.root / "options.gpkg", stamps=stamps, **layers)


def load(lot) -> ChecksDoc:
    return ChecksDoc.model_validate_json((lot.work / "checks.json").read_text())


def test_an_all_wall_pad_has_the_closed_form_volume_and_four_walls(lot) -> None:
    make_lot(lot, [pad(1000.7)])
    check(lot)
    a = load(lot).options[0]
    assert a.cut_m3.value == pytest.approx(10.0, rel=1e-6)  # 80 cells, 0.1 * 1.25 m3 per 8 rows
    assert a.fill_m3.value == pytest.approx(10.0, rel=1e-6)
    assert a.cut_m3.low < 10.0 < a.cut_m3.high and a.cut_m3.sigma > 0
    assert a.changed_area_m2.value == pytest.approx(80.0, rel=1e-9)
    assert [s.id for s in a.stamps] == [SID] and a.stamps[0].role == "designed"
    assert a.stamps[0].level_m.value == 1000.7 and a.stamps[0].area_m2.value == pytest.approx(80.0)
    assert a.stamps[0].daylit is True and "surface not chosen yet" in a.stamps[0].reason
    assert sorted(w.id for w in a.walls) == [f"{SID}:e{i}" for i in range(4)]
    for w in a.walls:
        assert w.max_height_m.value == pytest.approx(0.5, abs=1e-6)
        assert w.max_height_m.low is not None and w.max_height_m.high is not None
        assert "rules.retaining_wall.permit_height_m" in w.max_height_m.prov
        assert w.permit is False


def test_a_high_pad_fills_and_flags_the_walls_over_the_limit(lot) -> None:
    make_lot(lot, [pad(1002.0)])
    check(lot)
    a = load(lot).options[0]
    assert a.fill_m3.value == pytest.approx(104.0, rel=1e-6)  # (1002 - 1000.7) * 80 m2
    assert a.cut_m3.value == pytest.approx(0.0, abs=1e-9)
    heights = sorted(round(w.max_height_m.value, 3) for w in a.walls)
    assert heights == [0.8, 1.8, 1.8, 1.8]  # the east edge is the highest ground
    assert [w.permit for w in a.walls].count(True) == 3


def test_a_batter_edge_gives_no_wall_and_the_engine_volume_equals_the_grading_kernel(lot) -> None:
    make_lot(lot, [pad(1000.7, "wbww")])
    check(lot)
    a = load(lot).options[0]
    assert len(a.walls) == 3
    surface, _ = _surface(lot)
    items = load_options(lot.root / "options.gpkg").stamps
    specs = specs_from_stamps(items, "A")
    raster = rasterize_stamps(surface.z, grid_of(surface.transform, surface.z.shape), specs)
    direct = cut_fill_design(surface, raster.design, raster.role, raster.daylit)
    assert a.cut_m3.value == pytest.approx(direct.cut, abs=1e-9)
    assert a.fill_m3.value == pytest.approx(direct.fill, abs=1e-9)
    assert a.cut_m3.value > 10.0 and a.stamps[0].daylit is True


def test_a_brush_only_option_has_no_volume_and_says_why(lot) -> None:
    make_lot(lot, [brush()])
    check(lot)
    a = load(lot).options[0]
    assert a.cut_m3.value == 0.0 and a.fill_m3.value == 0.0
    assert a.cut_m3.low == 0.0 and a.cut_m3.high == 0.0
    assert a.cut_m3.reason == "concept: 16 cells are concept ground and excluded from checks"
    assert a.concept_area_m2.value == 16.0
    assert a.walls == [] and a.stamps[0].role == "concept"


def test_a_brush_over_a_pad_does_not_change_the_checks_and_is_reported_on_its_own(lot) -> None:
    make_lot(lot, [pad(1000.7), brush()])
    check(lot)
    a = load(lot).options[0]
    assert a.cut_m3.value == pytest.approx(10.0, rel=1e-6)  # the design without the brush
    assert a.changed_area_m2.value == pytest.approx(80.0, rel=1e-9)
    assert a.concept_area_m2.value == 16.0
    assert a.cut_m3.reason == "concept: 16 cells are concept ground and excluded from checks"


def test_drainage_is_unknown_for_a_stamp_option_and_says_why(lot) -> None:
    make_lot(lot, [pad(1000.7)])
    check(lot)
    d = load(lot).options[0].drainage
    assert d.status == "unknown" and "stamps" in d.reason and d.min_fall_pct is None


def test_wall_face_area_is_each_walls_height_times_its_plan_length(lot) -> None:
    """10 x 8 m pad, all walls. Each wall's highest sample is 0.5 m (west and east hold
    0.5 m all along; north and south reach 0.5 m at the ends). Lengths 10, 8, 10 and 8 m."""
    make_lot(lot, [pad(1000.7)])
    check(lot)
    area = load(lot).options[0].summary.wall_face_area_m2
    sigma_h = math.hypot(0.15, 0.05)  # HRDEM total sigma on measured ground
    length = 10.0 + 8.0 + 10.0 + 8.0
    assert area.value == pytest.approx(18.0, abs=1e-9)
    assert area.unit == "m2" and area.status == "designed"
    assert area.sigma == pytest.approx(length * sigma_h, abs=1e-9)
    assert area.low == pytest.approx(18.0 - 2 * length * sigma_h, abs=1e-6)
    assert area.high == pytest.approx(18.0 + 2 * length * sigma_h, abs=1e-6)
    assert "dem.measured" in area.prov and "options" in area.prov
    assert "height" in area.method and "plan length" in area.method


def test_an_unknown_wall_height_makes_the_face_area_unknown(lot) -> None:
    off = box(704_990, 5_659_022, 705_000, 5_659_030)  # west of the clipped DEM
    stamp = stamp_feature(
        "terrace", off,
        {"level_m": (1000.3, "user-set"), "edges": ("wwww", "user-set"),
         "batter_ratio": (3.0, "default")},
        studio_id=SID,
    )  # fmt: skip
    make_lot(lot, [stamp])
    check(lot)
    a = load(lot).options[0]
    assert any(w.max_height_m.value is None for w in a.walls)
    area = a.summary.wall_face_area_m2
    assert area.value is None and area.status == "unknown" and area.reason
    assert area.low is None and area.sigma is None


def test_no_walls_is_zero_face_area(lot) -> None:
    make_lot(lot, [brush()])
    check(lot)
    area = load(lot).options[0].summary.wall_face_area_m2
    assert (area.value, area.status) == (0.0, "designed")


def test_steps_between_two_pads_record_six_risers_and_do_not_pass(lot) -> None:
    """Pads at 1000.0 m and 1001.02 m. The rise is 1.02 m. At a 0.17 m maximum that is
    6 risers of 1.02 / 6 = 0.170 m. The riser rule is a placeholder, so the status is unknown."""
    low = stamp_feature(
        "terrace", box(705_002, 5_659_022, 705_008, 5_659_030),
        {"level_m": (1000.0, "user-set"), "edges": ("wwww", "user-set"),
         "batter_ratio": (3.0, "default")},
        studio_id="00000000000000000000000000000071",
    )  # fmt: skip
    high = stamp_feature(
        "terrace", box(705_010, 5_659_022, 705_016, 5_659_030),
        {"level_m": (1001.02, "user-set"), "edges": ("wwww", "user-set"),
         "batter_ratio": (3.0, "default")},
        studio_id="00000000000000000000000000000072",
    )  # fmt: skip
    steps = stamp_feature(
        "steps",
        LineString([(705_004, 5_659_026), (705_013, 5_659_026)]),
        {"max_riser_m": (0.17, "user-set"), "tread_m": (0.30, "user-set")},
        studio_id="00000000000000000000000000000073",
    )
    make_lot(lot, [low, high, steps])
    check(lot)
    a = load(lot).options[0]
    (flight,) = a.steps
    assert flight.id == "00000000000000000000000000000073"
    assert flight.count.value == 6 and flight.count.unit == "count"
    assert flight.riser_m.value == pytest.approx(1.02 / 6, abs=1e-9)
    assert round(flight.riser_m.value, 3) == 0.170
    assert flight.status == "unknown" and flight.rule_status == "placeholder"
    assert flight.indicative == "pass"
    assert "rules.steps.max_riser_m" in flight.riser_m.prov
    assert "options" in flight.count.prov and flight.riser_m.sigma is None


def test_a_studio_check_names_plants_or_paint_once_and_keeps_the_other_lines(
    lot, monkeypatch
) -> None:
    from slopepack.studio import design, engine
    from slopepack.studio.core import Job, studio_dir

    make_plane_lot(lot, a=0.1, b=0.0)
    monkeypatch.setattr(engine, "accepted_surface", lambda *a, **k: "surface")
    monkeypatch.setattr(design, "preview_pack", lambda *a, **k: {})
    ring = [
        [705_002.0, 5_659_022.0], [705_012.0, 5_659_022.0], [705_012.0, 5_659_030.0],
        [705_002.0, 5_659_030.0], [705_002.0, 5_659_022.0],
    ]  # fmt: skip
    prov = {
        "source": "studio",
        "method": "placed",
        "acquired": "2026-12-02",
        "status": "designed",
        "sigma_v_m": None,
    }
    plant = {
        "id": "b" * 32,
        "option": "A",
        "species": "saskatoon",
        "bed_id": None,
        "geometry_projected": {"type": "Point", "coordinates": [705_006.0, 5_659_026.0]},
        "params": {},
        "status": "designed",
        "provenance": prov,
    }
    terrace = {
        "id": "a" * 32,
        "kind": "terrace",
        "option": "A",
        "material": "patio",
        "level_m": 1000.7,
        "geometry_projected": {"type": "Polygon", "coordinates": [ring]},
    }
    draft = design.Draft.model_validate(
        {"version": 3, "options": {"A": "Patio"}, "features": [terrace], "plants": [plant]}
    )
    studio_dir(lot).mkdir(exist_ok=True)
    engine.save_state(
        lot, {"revision": 1, "draft": draft.model_dump(mode="json"), "surface": "base"}
    )
    design.recalculate(lot, Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []}), 1)
    listed = load(lot).not_checked
    assert listed.count("plants and paint are not checked yet") == 1
    assert "property-line setbacks" in listed
    assert "the lot-grading bylaw beyond the foundation drainage rule" in listed
    assert "fences on or above walls" in listed
    assert "any City rule that is not in rules/calgary.yaml" in listed


def test_an_option_with_no_steps_does_not_record_a_pass(lot) -> None:
    make_lot(lot, [pad(1000.7)])
    check(lot)
    doc = load(lot)
    assert doc.options[0].steps == []
    assert "plants and paint are not checked yet" not in doc.not_checked
    assert "property-line setbacks" in doc.not_checked


def test_a_pad_counts_as_usable_ground_with_the_surface_not_chosen(lot) -> None:
    make_lot(lot, [pad(1000.7)])
    check(lot)
    a = load(lot).options[0]
    assert a.summary is not None
    assert "surface not chosen yet" in a.stamps[0].reason


def test_drawn_terraces_and_stamps_in_one_option_are_refused_by_name(lot) -> None:
    drawn = feature(
        box(705_004, 5_659_024, 705_006, 5_659_026), option="A", level_m=1000.5, surface="lawn"
    )
    make_lot(lot, [pad(1000.7)], terraces=[drawn])
    with pytest.raises(OptionsError) as err:
        check(lot)
    text = str(err.value)
    assert "option A mixes drawn terraces or walls (A-T1)" in text and SID in text
    assert "redraw them as a level terrace stamp" in text


def test_keep_areas_mix_freely_with_stamps(lot) -> None:
    keep = feature(box(705_004, 5_659_024, 705_007, 5_659_026), kind="tree")
    make_lot(lot, [pad(1000.7)], keep=[keep])
    check(lot)
    a = load(lot).options[0]
    assert any(f.code == "protected" for f in a.publication_findings)


def test_a_pad_over_the_parcel_edge_fails_with_outside_parcel(lot) -> None:
    far = box(704_990, 5_659_022, 705_004, 5_659_030)  # the parcel starts at x = 705000
    stamp = stamp_feature(
        "terrace", far,
        {"level_m": (1000.0, "user-set"), "edges": ("wwww", "user-set"),
         "batter_ratio": (3.0, "default")},
        studio_id=SID,
    )  # fmt: skip
    make_lot(lot, [stamp])
    check(lot)
    a = load(lot).options[0]
    codes = {f.code: f.status for f in a.publication_findings}
    assert codes.get("outside_parcel") == "fail"


def test_a_stamp_level_that_is_relative_is_refused(lot) -> None:
    make_lot(lot, [pad(0.0)])
    with pytest.raises(ValueError, match="absolute CGVD2013"):
        check(lot)


def test_a_brush_in_an_option_with_a_drawn_terrace_is_refused_too(lot) -> None:
    drawn = feature(
        box(705_004, 5_659_024, 705_006, 5_659_026), option="A", level_m=1000.5, surface="lawn"
    )
    make_lot(lot, [brush()], terraces=[drawn])
    with pytest.raises(OptionsError, match="option A mixes drawn terraces"):
        check(lot)


def test_stamps_in_one_option_and_drawn_terraces_in_another_are_fine(lot) -> None:
    drawn = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="B", level_m=1000.7, surface="patio"
    )
    make_lot(lot, [pad(1000.7)], terraces=[drawn])
    check(lot)
    a, b = load(lot).options
    assert (a.option, b.option) == ("A", "B")
    assert a.cut_m3.value == pytest.approx(b.cut_m3.value, rel=1e-6)  # the same pad, two ways
    assert b.stamps == []


def test_a_keep_area_under_a_wall_edge_does_not_hide_the_wall_height(lot) -> None:
    keep = feature(box(705_001, 5_659_022, 705_004, 5_659_030), kind="tree")  # over the west edge
    make_lot(lot, [pad(1000.7)], keep=[keep])
    check(lot)
    a = load(lot).options[0]
    assert sorted(round(w.max_height_m.value, 3) for w in a.walls) == [0.5] * 4
    assert any(f.code == "protected" for f in a.publication_findings)  # the overlap is the fail
    assert a.stamps[0].area_m2.value == pytest.approx(80.0)


def test_a_pad_past_the_dem_gives_unknown_volumes_and_no_false_changed_area(lot) -> None:
    off = box(704_990, 5_659_022, 705_000, 5_659_030)  # the clip area starts at x = 704995
    stamp = stamp_feature(
        "terrace", off,
        {"level_m": (1000.3, "user-set"), "edges": ("wwww", "user-set"),
         "batter_ratio": (3.0, "default")},
        studio_id=SID,
    )  # fmt: skip
    make_lot(lot, [stamp])
    check(lot)
    a = load(lot).options[0]
    assert a.cut_m3.value is None and a.cut_m3.status == "unknown" and a.cut_m3.reason
    assert a.changed_area_m2.value is None and a.changed_area_m2.reason


def test_derived_walls_follow_the_edge_order_of_a_clockwise_pad(lot) -> None:
    ring = [(705_002, 5_659_022), (705_002, 5_659_030), (705_012, 5_659_030), (705_012, 5_659_022)]
    from shapely.geometry import Polygon

    stamp = stamp_feature(
        "terrace", Polygon(ring),
        {"level_m": (1000.7, "user-set"), "edges": ("wbww", "user-set"),
         "batter_ratio": (3.0, "default")},
        studio_id=SID,
    )  # fmt: skip
    make_lot(lot, [stamp])
    check(lot)
    import json

    doc = json.loads((lot.work / "options.json").read_text())
    walls = {w["id"]: w["coords"] for w in doc["options"][0]["walls"]}
    assert walls == {  # the north edge (e1) is a batter: no wall
        f"{SID}:e0": [[705_002, 5_659_022], [705_002, 5_659_030]],
        f"{SID}:e2": [[705_012, 5_659_030], [705_012, 5_659_022]],
        f"{SID}:e3": [[705_012, 5_659_022], [705_002, 5_659_022]],
    }


def test_a_batter_is_judged_by_its_cell_centres(lot) -> None:
    from slopepack.grading import TerraceSpec
    from slopepack.spatial_integrity import _batter_region

    make_plane_lot(lot, a=0.1, b=0.0)
    surface, _ = _surface(lot)
    ring = [(705_002.0, 5_659_022.0), (705_012.0, 5_659_022.0), (705_012.0, 5_659_030.0),
            (705_002.0, 5_659_030.0)]  # fmt: skip
    region = _batter_region(surface, TerraceSpec("x", ring, 1000.7, "designed", "bbbb", 3.0))
    assert region.geom_type == "MultiPoint" and len(region.geoms) > 0
