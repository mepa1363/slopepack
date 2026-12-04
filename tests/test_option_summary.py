"""The homeowner option summary (ADR 0028): exact answers on synthetic geometry."""

import pytest
from shapely.geometry import box

from slopepack import objects
from slopepack.checkschema import ObjectCheck, ObjectRuleCheck, Quantity, WallCheck
from slopepack.option_summary import (
    soil_to_add,
    summarise,
    usable_area,
    wall_face_area,
    wall_totals,
)

PROV = ObjectRuleCheck  # noqa: N816  (readability)
PARCEL = box(0, 0, 30, 40)
HOUSE = box(5, 0, 25, 10)


def q(value, unit="m3", low=None, high=None, status="designed", reason=None, prov=("options",)):
    return Quantity(
        value=value, low=low, high=high, unit=unit,
        status=status if value is not None else "unknown",
        prov=list(prov), method="t", reason=reason,
    )  # fmt: skip


def obj(kind, x, y, oid="o1"):
    p = objects.default_params(kind)
    g = objects.build_geometry(kind, x, y, 0.0, p)
    return objects.DesignObject(
        id=oid, fid=1, kind=kind, option="A", heading_deg=0.0, params=p, geometry=g,
        provenance=objects.ObjectProvenance(
            source="studio", method="t", acquired="2026-12-01", status="designed", sigma_v_m=None
        ),
    )  # fmt: skip


def check(kind, statuses, soil=None, placeholder=False):
    rules = [
        ObjectRuleCheck(
            name=f"c{i}", status=s, reason="r", prov=["options"],
            rule="deck.rail_height_m" if placeholder else None,
            rule_status="placeholder" if placeholder and s == "unknown" else None,
        )
        for i, s in enumerate(statuses)
    ]  # fmt: skip
    return ObjectCheck(
        id="o", kind=kind, ground_height_m=q(1.0, "m"), ground_drop_m=q(0.0, "m"),
        soil_to_add_m3=soil, checks=rules,
    )  # fmt: skip


def test_soil_adds_the_bed_to_the_fill_end_to_end() -> None:
    fill = q(80.0, low=54.7017787, high=105.2982213)
    bed = check("planting", ["pass"], soil=q(1.08, low=0.9, high=1.26))
    s = soil_to_add(fill, [bed])
    assert (s.value, s.low, s.high) == pytest.approx((81.08, 55.6017787, 106.5582213))


def test_unknown_fill_makes_soil_unknown_with_the_reason() -> None:
    s = soil_to_add(q(None, reason="no ground under the terrace"), [])
    assert (s.value, s.status, s.reason) == (None, "unknown", "no ground under the terrace")


def test_a_pergola_over_a_deck_counts_once_and_the_house_is_excluded() -> None:
    deck, pergola = obj("deck", 15, 20, "d"), obj("pergola", 15, 20, "p")
    area = usable_area([], [deck, pergola], PARCEL, HOUSE, ["options"])
    assert area.value == pytest.approx(4.8 * 3.6)
    lawn = ("lawn", box(10, 30, 20, 46))  # 6 m of it is outside the parcel
    area = usable_area([lawn], [deck], PARCEL, HOUSE, ["options"])
    assert area.value == pytest.approx(4.8 * 3.6 + 100)
    shed = ("patio", box(4, 8, 8, 12))  # 3 m x 2 m of it is under the house
    area = usable_area([shed], [], PARCEL, HOUSE, ["options"])
    assert area.value == pytest.approx(16 - 3 * 2)
    assert (
        usable_area([("bed", box(0, 0, 5, 5))], [obj("fence", 1, 1)], PARCEL, None, ["o"]).value
        == 0
    )


def test_counts_by_status_and_placeholder() -> None:
    checks = [
        check("deck", ["pass", "pass", "unknown"], placeholder=True),
        check("fire_pit", ["pass", "fail", "unknown"]),
    ]
    s = summarise(
        terraces=[], objects=[], parcel=PARCEL, roofs=None, fill=q(0.0, low=0.0, high=0.0),
        object_checks=checks, conflicts=[], findings=[], drainage=None, area_prov=["options"],
    )  # fmt: skip
    c = s.checks
    assert [x.value for x in (c.passed, c.failed, c.unknown, c.placeholder)] == [3, 1, 2, 1]


def wall(length, height, low=None, high=None, reason=None, wid="w"):
    return WallCheck(
        id=wid,
        type="block",
        length_m=q(length, "m"),
        max_height_m=q(height, "m", low=low, high=high, reason=reason),
        at_chainage_m=q(0.0, "m"),
        combined_height_m=q(height, "m", reason=reason),
        combined_with=[],
        permit=None,
    )


def test_wall_totals_sum_lengths_and_take_the_tallest_wall_exactly() -> None:
    a, b = wall(10.0, 0.8, 0.7, 0.9, wid="a"), wall(5.0, 1.2, 1.1, 1.3, wid="b")
    length, height = wall_totals([a, b], ["options"])
    assert (length.value, length.unit, length.status) == (15.0, "m", "designed")
    assert height == b.max_height_m  # the engine's own quantity for the tallest wall, unchanged


def test_no_walls_is_zero_length_and_zero_height_not_unknown() -> None:
    length, height = wall_totals([], ["options"])
    assert (length.value, height.value) == (0.0, 0.0)


def test_an_unknown_wall_height_makes_the_tallest_unknown_with_its_reason() -> None:
    _, height = wall_totals([wall(4.0, 0.5), wall(4.0, None, reason="no ground beside it")], ["o"])
    assert (height.value, height.status, height.reason) == (None, "unknown", "no ground beside it")


def test_face_area_is_height_times_plan_length_and_never_a_partial_total() -> None:
    area = wall_face_area([wall(10.0, 0.5, 0.4, 0.6), wall(8.0, 0.5, 0.4, 0.6)])
    assert area.value == 9.0 and area.unit == "m2" and area.status == "designed"
    assert area.prov == ["options"]
    missing = wall_face_area([wall(10.0, 0.5), wall(8.0, None, reason="no ground beside it")])
    assert (missing.value, missing.status) == (None, "unknown")
    assert missing.reason == "no ground beside it"
    assert missing.low is None and missing.sigma is None
    none = wall_face_area([])
    assert (none.value, none.status) == (0.0, "designed")


def test_summarise_carries_the_wall_totals() -> None:
    s = summarise(
        terraces=[],
        objects=[],
        parcel=PARCEL,
        roofs=None,
        fill=q(0.0, low=0.0, high=0.0),
        object_checks=[],
        conflicts=[],
        findings=[],
        drainage=None,
        area_prov=["options"],
        walls=[wall(6.0, 0.9, 0.8, 1.0)],
    )
    assert (s.wall_length_m.value, s.wall_max_height_m.value) == (6.0, 0.9)
