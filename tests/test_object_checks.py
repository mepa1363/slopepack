"""Engine values and checks of design objects, on a plane with exact answers (ADR 0023).

Plane z = 1000 + 0.5 * (x - 705000), 1 m cells. Parcel 705000..705030 x 5659000..5659040, house
705010..705020 x 5659010..5659020 (its cells are inferred ground).
"""

import json
import math
from datetime import date

import pytest
from pydantic import ValidationError

from slopepack import gdalcli, objects
from slopepack.checkschema import ChecksDoc, ObjectRuleCheck
from slopepack.rules_model import BUNDLED
from slopepack.steps.check import check
from tests.conftest import make_plane_lot
from tests.synthetic import object_feature, write_options

pytestmark = pytest.mark.skipif(
    not (gdalcli.shutil.which("ogr2ogr") and gdalcli.shutil.which("ogrinfo")), reason="no GDAL"
)


def z(x: float) -> float:
    return 1000.0 + 0.5 * (x - 705_000.0)


def place(kind, x, y, heading=0.0, option="A", end=None, **params):
    p = objects.default_params(kind)
    for name, value in params.items():
        p[name] = {"value": value, "source": "user-set"}
    g = objects.build_geometry(kind, x, y, heading, p, end=end)
    return object_feature(kind, g, option, params=p, sigma_v_m=0.1) | {"_kind": kind}


def tight(doc) -> None:
    """Parcel and house outlines good to 0.1 m (the fixture says 2 m, as the City data do)."""
    for name in ("parcel", "footprints"):
        doc["provenance"][name]["sigma_h_m"] = 0.1


def run(lot, *features, rules=None, site=tight):
    make_plane_lot(lot, a=0.5, b=0.0)
    if site:
        path = lot.work / "site.json"
        doc = json.loads(path.read_text())
        tight(doc)
        site(doc)
        path.write_text(json.dumps(doc))
    items = [{k: v for k, v in f.items() if k != "_kind"} for f in features]
    write_options(lot.root / "options.gpkg", objects=items)
    check(lot, rules_path=rules)
    return ChecksDoc.model_validate_json((lot.work / "checks.json").read_text())


def by_name(obj, name):
    return next(c for c in obj.checks if c.name == name)


# Long side east-west, 4.8 m: its west edge midpoint is the one nearest the house (ADR 0014).
DECK = place("deck", 705_025.0, 5_659_025.0, heading=90.0)


def test_a_deck_has_engine_values_from_the_terrain(lot) -> None:
    doc = run(lot, DECK)
    (option,) = doc.options
    assert option.option == "A" and option.terraces == []
    (deck,) = option.objects
    s = doc.provenance["dem.measured"].sigma_v_m
    assert deck.footprint_area_m2.value == pytest.approx(17.28)
    assert deck.ground_height_m.value == pytest.approx(z(705_022.6))  # the west edge midpoint
    assert deck.ground_height_m.sigma == pytest.approx(s)
    assert deck.ground_drop_m.value == pytest.approx(2.4)  # 0.5 per metre over 4.8 m
    assert deck.ground_drop_m.sigma == pytest.approx(math.sqrt(2) * s)
    assert deck.floor_level_m.value == pytest.approx(z(705_022.6) + 0.6)
    assert deck.clearance_min_m.value == pytest.approx(0.6 - 2.4)
    assert deck.clearance_far_end_m.value == pytest.approx(-1.8)  # the east edge is 2.4 m higher
    assert deck.clearance_min_m.sigma == pytest.approx(math.sqrt(2) * s)
    q = deck.floor_level_m
    assert q.low == pytest.approx(q.value - 2 * s) and q.high == pytest.approx(q.value + 2 * s)
    assert all(f"object.{deck.id}" in v.prov for v in (deck.footprint_area_m2, deck.floor_level_m))
    prov = doc.provenance[f"object.{deck.id}"]
    assert prov.status.value == "designed" and prov.sigma_v_m == pytest.approx(s)


@pytest.mark.parametrize(
    ("top", "status"), [(0.6, "fail"), (2.4, "unknown"), (4.0, "pass")]
)  # clearance -1.8, 0.0 and 1.6 m against 2 sqrt(2) sigma
def test_the_deck_clearance_check_is_decided_only_outside_the_ground_uncertainty(
    lot, top, status
) -> None:
    doc = run(lot, place("deck", 705_025.0, 5_659_025.0, heading=90.0, top_m_above_ground=top))
    c = by_name(doc.options[0].objects[0], "deck_above_ground")
    assert c.status == status and c.reason
    assert c.rule is None  # a geometric check: it rests on no rule


def test_a_deck_over_the_house_is_not_clear_and_a_deck_off_the_lot_is_outside(lot) -> None:
    doc = run(
        lot,
        place("planting", 705_015.0, 5_659_015.0),  # wholly inside the house outline
        place("planting", 705_015.0, 5_659_025.0),
        place("deck", 705_029.0, 5_659_025.0),  # reaches 705030.8, the parcel ends at 705030
        place("fence", 705_028.0, 5_659_030.0, heading=90.0),  # 3 m east: 1 m off the parcel
    )
    over, clear, deck, fence = doc.options[0].objects
    assert by_name(over, "clear_of_house").status == "fail"
    assert "3.60 m²" in by_name(over, "clear_of_house").reason
    assert by_name(clear, "clear_of_house").status == "pass"
    assert by_name(clear, "inside_lot").status == "pass"
    assert by_name(deck, "inside_lot").status == "fail"
    assert "3.84 m²" in by_name(deck, "inside_lot").reason  # 0.8 m x 4.8 m
    assert by_name(fence, "inside_lot").status == "fail"
    assert "1.00 m" in by_name(fence, "inside_lot").reason
    assert fence.length_m.value == pytest.approx(3.0) and fence.footprint_area_m2 is None


def test_ground_under_an_object_is_unknown_where_it_is_inferred_or_missing(lot) -> None:
    doc = run(
        lot,
        place("planting", 705_015.0, 5_659_015.0),  # on the house's inferred cells
        place("planting", 705_025.0, 5_659_035.0),  # measured ground
        place("planting", 705_300.0, 5_659_035.0),  # beyond the terrain
    )
    inferred, measured, missing = doc.options[0].objects
    assert by_name(inferred, "ground_under_object").status == "unknown"
    assert "inferred" in by_name(inferred, "ground_under_object").reason
    assert by_name(measured, "ground_under_object").status == "pass"
    assert by_name(missing, "ground_under_object").status == "unknown"
    assert missing.ground_height_m.value is None and missing.ground_height_m.status == "unknown"
    assert missing.ground_height_m.reason and missing.ground_drop_m.value is None


def test_soil_to_add_is_area_times_the_default_depth_with_a_range(lot) -> None:
    doc = run(lot, place("planting", 705_025.0, 5_659_035.0), DECK)
    bed, deck = doc.options[0].objects
    area = objects.PLANTING_LENGTH_M * objects.PLANTING_WIDTH_M
    soil = bed.soil_to_add_m3
    assert soil.value == pytest.approx(area * 0.30) == pytest.approx(1.08)
    assert soil.low == pytest.approx(area * 0.25) and soil.high == pytest.approx(area * 0.35)
    assert "default" in soil.method
    assert deck.soil_to_add_m3 is None  # a deck is on posts: it adds no soil in this model


PLACEHOLDER_CHECKS = {
    "deck_min_setback": ("deck.min_setback_m", "deck"),
    "deck_rail_height": ("deck.rail_height_m", "deck"),
    "pergola_max_height": ("pergola.max_height_m", "pergola"),
    "fire_pit_clear_of_house": ("fire_pit.min_clearance_to_house_m", "fire_pit"),
    "fire_pit_clear_of_fence": ("fire_pit.min_clearance_to_fence_m", "fire_pit"),
}


def test_every_check_that_rests_on_a_placeholder_rule_is_unknown_never_pass(lot) -> None:
    pit = place("fire_pit", 705_025.0, 5_659_030.0)
    fence = place(
        "fence", 705_027.0, 5_659_028.0, heading=0.0
    )  # 3 m north, 2 m from the pit centre
    doc = run(lot, DECK, place("pergola", 705_025.0, 5_659_035.0), pit, fence)
    by_kind = {o.kind: o for o in doc.options[0].objects}
    seen = set()
    for name, (rule, kind) in PLACEHOLDER_CHECKS.items():
        c = by_name(by_kind[kind], name)
        seen.add(name)
        assert c.status == "unknown", name
        assert c.rule == rule and c.rule_status == "placeholder", name
        assert "placeholder" in c.reason.lower(), name
        assert c.indicative in ("pass", "fail"), name
        assert f"rules.{rule}" in c.prov
    assert seen == set(PLACEHOLDER_CHECKS)
    assert all(
        c.status == "unknown"
        for o in doc.options[0].objects
        for c in o.checks
        if c.rule_status == "placeholder"
    )


def test_the_indicative_results_use_the_placeholder_values_exactly(lot) -> None:
    pit = place("fire_pit", 705_023.0, 5_659_015.0)  # 2.5 m from the house wall
    fence = place("fence", 705_026.0, 5_659_013.0, heading=0.0)  # 3.0 m from the pit centre
    doc = run(lot, DECK, place("pergola", 705_025.0, 5_659_035.0), pit, fence)
    deck, pergola, pit, _ = doc.options[0].objects
    assert by_name(deck, "deck_min_setback").indicative == "pass"  # 2.6 m to the east line >= 1.5
    assert by_name(deck, "deck_rail_height").indicative == "pass"  # 0.9 m >= 0.9 m
    assert by_name(pergola, "pergola_max_height").indicative == "pass"  # 2.4 m <= 3.0 m
    assert by_name(pit, "fire_pit_clear_of_house").indicative == "fail"  # 2.5 m < 3.0 m
    assert (
        by_name(pit, "fire_pit_clear_of_fence").indicative == "fail"
    )  # 3.0 m - 0.5 m radius = 2.5 m < 3.0 m
    assert "2.50 m" in by_name(pit, "fire_pit_clear_of_house").reason


def test_a_fire_pit_with_no_fence_in_its_option_is_unknown_with_no_indicative(lot) -> None:
    doc = run(lot, place("fire_pit", 705_025.0, 5_659_030.0))
    c = by_name(doc.options[0].objects[0], "fire_pit_clear_of_fence")
    assert c.status == "unknown" and c.indicative is None
    assert "no fence" in c.reason


def test_the_schema_refuses_a_pass_on_a_placeholder_rule() -> None:
    with pytest.raises(ValidationError, match="placeholder"):
        ObjectRuleCheck(
            name="deck_min_setback", status="pass", reason="r", rule="deck.min_setback_m",
            rule_status="placeholder", prov=["rules.deck.min_setback_m"],
        )  # fmt: skip


def confirmed_rules(tmp_path, **values):
    import yaml

    doc = yaml.safe_load(BUNDLED.read_text())
    for dotted, value in values.items():
        group, name = dotted.split(".")
        doc[group][name] = {
            "value": value, "status": "confirmed", "source": "test",
            "confirmed_on": date(2026, 12, 1), "confirmed_by": "Test Owner", "citation": "test",
        }  # fmt: skip
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(doc))
    return path


@pytest.mark.parametrize(("setback", "status"), [(1.5, "pass"), (3.5, "fail"), (2.6, "unknown")])
def test_a_confirmed_rule_lets_the_check_decide_outside_the_positional_uncertainty(
    lot, tmp_path, setback, status
) -> None:
    def tighten(doc):  # the parcel line is good to 0.1 m: 2.6 m +- 0.2 m (2 sigma)
        doc["provenance"]["parcel"]["sigma_h_m"] = 0.1

    rules = confirmed_rules(tmp_path, **{"deck.min_setback_m": setback})
    doc = run(lot, DECK, rules=rules, site=tighten)
    c = by_name(doc.options[0].objects[0], "deck_min_setback")
    assert c.status == status and c.rule_status == "confirmed" and c.indicative is None


def test_a_rules_file_without_the_object_rules_gives_unknown_not_a_crash(lot, tmp_path) -> None:
    import yaml

    doc = yaml.safe_load(BUNDLED.read_text())
    for group in ("deck", "pergola", "fire_pit"):
        del doc[group]
    path = tmp_path / "old.yaml"
    path.write_text(yaml.safe_dump(doc))
    checks = run(lot, DECK, rules=path)
    c = by_name(checks.options[0].objects[0], "deck_min_setback")
    assert c.status == "unknown" and c.rule is None and "not in the rules file" in c.reason


def test_objects_share_an_option_with_terraces(lot) -> None:
    from shapely.geometry import box

    from tests.synthetic import feature

    make_plane_lot(lot, a=0.5, b=0.0)
    terrace = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1005.0, surface="patio"
    )
    deck = {k: v for k, v in DECK.items() if k != "_kind"}
    write_options(lot.root / "options.gpkg", terraces=[terrace], objects=[deck])
    check(lot)
    doc = ChecksDoc.model_validate_json((lot.work / "checks.json").read_text())
    (option,) = doc.options
    assert len(option.terraces) == 1 and len(option.objects) == 1


def test_a_deck_half_off_the_terrain_has_no_drop_no_clearance_and_no_pass(lot) -> None:
    import rasterio

    make_plane_lot(lot, a=0.5, b=0.0)
    with rasterio.open(lot.work / "dem.tif") as d:
        east = d.bounds.right
    doc = run(lot, place("deck", east, 5_659_030.0, heading=90.0, top_m_above_ground=4.0))
    (deck,) = doc.options[0].objects
    assert deck.ground_drop_m.value is None and "have no ground data" in deck.ground_drop_m.reason
    assert deck.clearance_min_m.value is None and "guess" in deck.clearance_min_m.reason
    assert (
        deck.ground_height_m.value is not None
    )  # the edge midpoint nearest the house is on the terrain
    assert by_name(deck, "deck_above_ground").status == "unknown"
    assert by_name(deck, "ground_under_object").status == "unknown"


def test_inside_the_lot_is_decided_only_outside_the_outline_uncertainty(lot) -> None:
    near_line = place(
        "planting", 705_028.3, 5_659_020.0, heading=90.0
    )  # long side east: to 705029.8
    far_in = place("planting", 705_010.0, 5_659_030.0)
    out = place("deck", 705_029.0, 5_659_025.0)  # 0.8 m past the line
    wide = run(
        lot,
        near_line,
        far_in,
        out,
        site=lambda doc: doc["provenance"]["parcel"].update(sigma_h_m=2.0),
    )
    a, b, c = wide.options[0].objects
    assert by_name(a, "inside_lot").status == "unknown"  # 0.2 m inside, 2 sigma is 4 m
    assert "cannot be decided" in by_name(a, "inside_lot").reason
    assert by_name(b, "inside_lot").status == "pass"  # 10 m inside is clear of 4 m
    assert by_name(c, "inside_lot").status == "unknown"  # 0.8 m past the line, still within 4 m


def test_a_margin_beyond_two_sigma_is_pass_or_fail(lot) -> None:
    near_line = place("planting", 705_028.3, 5_659_020.0, heading=90.0)  # 0.2 m inside
    far_in = place("planting", 705_010.0, 5_659_030.0)  # 10 m inside
    out = place("deck", 705_029.0, 5_659_025.0)  # 0.8 m past the line
    doc = run(lot, near_line, far_in, out)  # sigma_h 0.1: 2 sigma is 0.2 m
    a, b, c = doc.options[0].objects
    assert by_name(a, "inside_lot").status == "unknown"  # 0.2 m inside is not past 0.2 m
    assert by_name(b, "inside_lot").status == "pass"
    assert by_name(c, "inside_lot").status == "fail"
    assert "3.84 m²" in by_name(c, "inside_lot").reason


def test_a_clearance_from_the_house_is_decided_the_same_way(lot) -> None:
    touching = place(
        "planting", 705_021.0, 5_659_015.0, heading=0.0
    )  # 0.4 m wide strip past the wall
    clear = place("planting", 705_025.0, 5_659_015.0)
    inside = place("planting", 705_015.0, 5_659_015.0)
    doc = run(lot, touching, clear, inside)
    a, b, c = doc.options[0].objects
    assert by_name(b, "clear_of_house").status == "pass"
    assert by_name(c, "clear_of_house").status == "fail"
    assert by_name(a, "clear_of_house").status == "pass"  # 0.4 m gap against 2 sigma of 0.2 m


def test_the_document_refuses_a_check_whose_rule_status_disagrees_with_the_rules(lot) -> None:
    doc = run(lot, DECK)
    raw = json.loads(doc.model_dump_json())
    check = next(
        c for c in raw["options"][0]["objects"][0]["checks"] if c["name"] == "deck_min_setback"
    )
    ChecksDoc.model_validate(raw)  # as written, it is valid
    check["rule_status"] = "confirmed"
    check["indicative"] = None
    with pytest.raises(ValidationError, match="the rules say placeholder"):
        ChecksDoc.model_validate(raw)
    check["rule_status"] = "placeholder"
    check["rule"] = "deck.not_a_rule"
    with pytest.raises(ValidationError, match="not in the rules"):
        ChecksDoc.model_validate(raw)
    # a rules entry changed to placeholder under a check that passed is refused too
    raw2 = json.loads(doc.model_dump_json())
    raw2["rules"]["deck.min_setback_m"]["status"] = "confirmed"
    raw2["rules"]["deck.min_setback_m"].update(
        confirmed_on="2026-12-01", confirmed_by="x", citation="y"
    )
    with pytest.raises(ValidationError, match="the rules say confirmed"):
        ChecksDoc.model_validate(raw2)


def test_an_option_with_objects_says_the_drainage_model_does_not_include_them(lot) -> None:
    doc = run(lot, DECK)
    drainage = doc.options[0].drainage
    assert drainage.status == "unknown"
    assert "not in the drainage model" in drainage.reason
    assert drainage.indicative != "pass"
