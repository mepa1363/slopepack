"""M6-03: the three starter layouts (spec §7.3), with exact answers on flat and sloped lots."""

import copy

import pytest
from shapely.geometry import box, shape
from shapely.ops import unary_union

from slopepack import design_ops, starters
from tests.synthetic import plane_surface

PARCEL = box(705_000, 5_659_000, 705_020, 5_659_032)
HOUSE = box(705_006, 5_659_004, 705_014, 5_659_012)  # south of the yard: the yard is to the north
EXTENT = (704_990.0, 5_658_990.0, 705_030.0, 5_659_040.0)
DAY = "2026-12-02"
BASE = {
    "version": 3,
    "units": "m",
    "crs": "EPSG:2955",
    "vertical_datum": "CGVD2013",
    "options": {"A": "New idea"},
    "features": [],
    "objects": [],
    "stamps": [],
    "brushes": [],
    "plants": [],
    "paint": None,
    "tombstones": [],
}
TITLES = ["Level patio by the house", "Terraced garden", "Low-maintenance"]


def flat():
    return plane_surface(a=0.0, b=0.0, extent=EXTENT, base=1000.0)


def make(surface=None, seed=7, **kw):
    return starters.layouts(PARCEL, [HOUSE], surface or flat(), seed=seed, day=DAY, **kw)


def test_the_flat_lot_yields_three_named_layouts_in_order() -> None:
    assert [s.title for s in make()] == TITLES
    assert [s.key for s in make()] == ["level_patio", "terraced_garden", "low_maintenance"]


def test_the_same_lot_and_seed_give_identical_ops_and_sha256() -> None:
    first, second = make(seed=7), make(seed=7)
    assert [s.ops for s in first] == [s.ops for s in second]
    assert [starters.ops_sha256(s.ops) for s in first] == [
        starters.ops_sha256(s.ops) for s in second
    ]
    assert len({starters.ops_sha256(s.ops) for s in first}) == 3


def test_a_different_seed_gives_different_ids_but_the_same_shapes() -> None:
    a, b = make(seed=1), make(seed=2)
    assert starters.ops_sha256(a[0].ops) != starters.ops_sha256(b[0].ops)
    geometry = lambda s: [o["geometry_projected"] for o in s.ops if o["op"] == "add"]  # noqa: E731
    assert geometry(a[0]) == geometry(b[0])


@pytest.mark.parametrize("create", [False, True])
def test_every_op_validates_and_applies_in_order(create: bool) -> None:
    base = copy.deepcopy(BASE)
    if create:
        del base["options"]["A"]
    for starter in make(create=create):
        doc = base
        for op in starter.ops:
            assert op["origin"] == "template"
            design_ops.validate(op)
            doc = design_ops.apply(doc, op)
        assert doc["options"]["A"] == starter.title
        assert any(doc[name] for name in ("stamps", "objects", "plants"))


def test_the_ops_are_for_the_asked_option_slot() -> None:
    base = copy.deepcopy(BASE)
    base["options"]["B"] = "Other"
    for starter in make(slot="B"):
        doc = base
        for op in starter.ops:
            doc = design_ops.apply(doc, op)
        assert {i["option"] for n in ("stamps", "objects", "plants") for i in doc[n]} == {"B"}


def test_everything_sits_inside_the_parcel_and_outside_the_house() -> None:
    for starter in make():
        for op in starter.ops:
            if op["op"] != "add":
                continue
            geometry = shape(op["geometry_projected"])
            assert PARCEL.contains(geometry), (starter.key, op["kind"])
            assert not geometry.intersects(HOUSE), (starter.key, op["kind"])


def test_stamps_do_not_overlap_each_other() -> None:
    for starter in make():
        stamps = [shape(o["geometry_projected"]) for o in starter.ops if o.get("target") == "stamp"]
        assert unary_union(stamps).area == pytest.approx(sum(s.area for s in stamps))


def test_the_patio_is_on_the_yard_side_of_the_house() -> None:
    patio = next(o for o in make()[0].ops if o.get("target") == "stamp")
    assert shape(patio["geometry_projected"]).bounds[1] >= HOUSE.bounds[3]  # north of the house


def test_a_flat_lot_puts_every_stamp_at_the_ground_level() -> None:
    for starter in make():
        levels = [o["values"]["level_m"]["v"] for o in starter.ops if o.get("target") == "stamp"]
        assert levels and all(v == pytest.approx(1000.0, abs=0.01) for v in levels)


def test_on_a_slope_each_stamp_is_levelled_to_the_mean_ground_under_it() -> None:
    surface = plane_surface(a=0.0, b=0.1, extent=EXTENT, base=1000.0)  # rises 0.1 m per m northward
    for starter in make(surface):
        for op in starter.ops:
            if op.get("target") != "stamp":
                continue
            centre_n = shape(op["geometry_projected"]).centroid.y
            assert op["values"]["level_m"]["v"] == pytest.approx(1000.0 + 0.1 * centre_n, abs=0.01)
            assert op["values"]["level_m"]["src"] == "engine"


def test_the_terraced_garden_steps_down_the_slope() -> None:
    surface = plane_surface(a=0.0, b=-0.1, extent=EXTENT, base=1000.0)  # falls northward
    stamps = [o for o in make(surface)[1].ops if o.get("target") == "stamp"]
    assert len(stamps) == 2
    levels = [o["values"]["level_m"]["v"] for o in stamps]
    assert levels[0] > levels[1]


def test_a_lot_with_no_ground_data_gives_no_ops_and_a_reason() -> None:
    surface = flat()
    surface.mask[:] = 0
    for starter in make(surface):
        assert starter.ops == ()
        assert starter.reason and "ground" in starter.reason


def test_the_starters_are_labelled_as_ideas() -> None:
    for starter in make():
        assert starter.blurb
        assert all("idea" in (o.get("note") or "").lower() for o in starter.ops if o["op"] == "add")


def test_a_lot_with_no_house_uses_the_parcel_and_still_gives_three() -> None:
    assert len(starters.layouts(PARCEL, [], flat(), seed=1, day=DAY)) == 3


def test_a_salt_and_a_slot_change_every_id() -> None:
    ids = lambda ss: {o["id"] for s in ss for o in s.ops if o["op"] == "add"}  # noqa: E731
    base = ids(make())
    assert not base & ids(make(salt="x"))
    assert not base & ids(make(slot="B", create=True))


def test_a_detached_garage_does_not_move_the_yard_side() -> None:
    garage = box(705_001, 5_659_020, 705_005, 5_659_028)  # in the yard, west of the middle
    out = starters.layouts(PARCEL, [HOUSE, garage], flat(), seed=1, day=DAY)
    patio = next(o for o in out[0].ops if o.get("target") == "stamp")
    assert shape(patio["geometry_projected"]).bounds[1] >= HOUSE.bounds[3]
