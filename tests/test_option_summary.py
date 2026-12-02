"""The homeowner option summary (ADR 0028): exact answers on synthetic geometry."""

import pytest
from shapely.geometry import box

from slopepack import objects
from slopepack.checkschema import ObjectCheck, ObjectRuleCheck, Quantity
from slopepack.option_summary import soil_to_add, summarise, usable_area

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
