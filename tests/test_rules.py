import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from slopepack.rules_model import BUNDLED, RulesError, load_rules, resolve_rules_path


def test_the_bundled_pack_loads_with_honest_statuses() -> None:
    r = load_rules(BUNDLED)
    flat = r.flat()
    assert flat["retaining_wall.permit_height_m"].value == 1.2
    assert flat["retaining_wall.permit_height_m"].status == "default"
    assert flat["foundation_drainage.zone_m"].status == "placeholder"
    assert flat["foundation_drainage.min_slope_pct"].status == "placeholder"
    assert "foundation_drainage.foundation_offset_m" not in flat  # unknown: not invented
    assert flat["takeoff.base_width_m"].value == 0.6
    assert all(v.source for v in flat.values())


def _write(tmp_path: Path, mutate) -> Path:
    doc = yaml.safe_load(BUNDLED.read_text())
    mutate(doc)
    p = tmp_path / "r.yaml"
    p.write_text(yaml.safe_dump(doc))
    return p


@pytest.mark.parametrize("bad", [0, -1.0, float("inf"), float("nan")])
def test_non_positive_or_non_finite_values_are_refused(tmp_path, bad) -> None:
    p = _write(tmp_path, lambda d: d["takeoff"]["base_depth_m"].update(value=bad))
    with pytest.raises(RulesError, match="positive, finite"):
        load_rules(p)


def test_a_value_without_a_source_or_with_a_bad_status_is_refused(tmp_path) -> None:
    with pytest.raises(RulesError, match="needs a source"):
        load_rules(_write(tmp_path, lambda d: d["takeoff"]["drain_zone_m"].update(source=" ")))
    with pytest.raises(RulesError):
        load_rules(_write(tmp_path, lambda d: d["takeoff"]["drain_zone_m"].update(status="guess")))


def test_extra_keys_and_a_bare_number_are_refused(tmp_path) -> None:
    with pytest.raises(RulesError):
        load_rules(_write(tmp_path, lambda d: d["takeoff"].update(typo_m=1)))
    with pytest.raises(RulesError):  # the SPEC's bare `permit_height_m: 1.2` has no status
        load_rules(_write(tmp_path, lambda d: d["retaining_wall"].update(permit_height_m=1.2)))


def test_the_optional_foundation_offset_can_be_added(tmp_path) -> None:
    p = _write(
        tmp_path,
        lambda d: d["foundation_drainage"].update(
            foundation_offset_m={
                "value": 0.4,
                "status": "default",
                "source": "contractor estimate",
            }
        ),
    )
    assert load_rules(p).flat()["foundation_drainage.foundation_offset_m"].value == 0.4


def test_missing_and_malformed_files(tmp_path) -> None:
    with pytest.raises(RulesError, match="not found"):
        load_rules(tmp_path / "nope.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("retaining_wall: [unclosed")
    with pytest.raises(RulesError):
        load_rules(bad)


def test_path_resolution_order(tmp_path) -> None:
    mine = tmp_path / "lot" / "rules" / "calgary.yaml"
    mine.parent.mkdir(parents=True)
    mine.write_text(BUNDLED.read_text())
    assert resolve_rules_path("rules/calgary.yaml", tmp_path / "lot") == mine  # lot first
    assert resolve_rules_path("rules/calgary.yaml", tmp_path / "other") == BUNDLED  # then bundled
    assert resolve_rules_path(str(mine)) == mine  # absolute
    with pytest.raises(RulesError, match="not found"):
        resolve_rules_path("rules/nothing.yaml", tmp_path)


RECORD = {"confirmed_on": "2026-11-29", "confirmed_by": "A. Owner", "citation": "LUB s.342(1)"}


def _confirm(d: dict, **record: object) -> None:
    d["retaining_wall"]["permit_height_m"].update(status="confirmed", **record)


def test_a_confirmed_rule_without_a_record_is_rejected(tmp_path) -> None:
    with pytest.raises(RulesError, match="confirmed_on, confirmed_by and citation"):
        load_rules(_write(tmp_path, lambda d: _confirm(d)))


@pytest.mark.parametrize("missing", ["confirmed_on", "confirmed_by", "citation"])
def test_a_partial_record_is_rejected(tmp_path, missing) -> None:
    rec = {k: v for k, v in RECORD.items() if k != missing}
    with pytest.raises(RulesError, match=missing):
        load_rules(_write(tmp_path, lambda d: _confirm(d, **rec)))


@pytest.mark.parametrize("field", ["confirmed_by", "citation"])
def test_a_blank_record_field_is_rejected(tmp_path, field) -> None:
    with pytest.raises(RulesError, match="must not be blank"):
        load_rules(_write(tmp_path, lambda d: _confirm(d, **{**RECORD, field: "  "})))


def test_a_confirmed_rule_with_a_full_record_is_accepted(tmp_path) -> None:
    v = load_rules(_write(tmp_path, lambda d: _confirm(d, **RECORD))).flat()[
        "retaining_wall.permit_height_m"
    ]
    assert v.status == "confirmed"
    assert (v.confirmed_on, v.confirmed_by, v.citation) == (
        date(2026, 11, 29),
        "A. Owner",
        "LUB s.342(1)",
    )


@pytest.mark.parametrize("status", ["default", "placeholder"])
def test_default_and_placeholder_rules_cannot_carry_a_confirmation_record(tmp_path, status) -> None:
    with pytest.raises(RulesError, match="only a confirmed rule"):
        load_rules(
            _write(
                tmp_path,
                lambda d: d["takeoff"]["base_depth_m"].update(status=status, **RECORD),
            )
        )


def test_a_future_confirmation_date_is_rejected(tmp_path) -> None:
    tomorrow = date.today() + timedelta(days=1)
    with pytest.raises(RulesError, match="must not be in the future"):
        load_rules(_write(tmp_path, lambda d: _confirm(d, **{**RECORD, "confirmed_on": tomorrow})))


def test_confirmed_rules_match_the_reviewed_allowlist() -> None:
    """The tripwire: confirming a rule means editing tests/fixtures/confirmed_rules.json too.

    The allowlist is empty until the owner confirms a rule. An agent never edits it.
    """
    allowed = json.loads((Path(__file__).parent / "fixtures" / "confirmed_rules.json").read_text())
    flat = load_rules(BUNDLED).flat()
    confirmed = sorted(k for k, v in flat.items() if v.status == "confirmed")
    assert confirmed == sorted(allowed)
    assert set(allowed) <= set(flat)


OBJECT_PLACEHOLDERS = (
    "deck.min_setback_m",
    "deck.rail_height_m",
    "pergola.max_height_m",
    "fire_pit.min_clearance_to_house_m",
    "fire_pit.min_clearance_to_fence_m",
    "fence.max_height_m",
    "shed_pad.max_area_m2",
    "shed_pad.min_setback_m",
)


def test_the_object_rules_are_placeholders_with_a_source_and_no_confirmation() -> None:
    flat = load_rules(BUNDLED).flat()
    for name in OBJECT_PLACEHOLDERS:
        rule = flat[name]
        assert rule.status == "placeholder", name
        assert rule.source.startswith("PLACEHOLDER"), name
        assert rule.confirmed_by is None and rule.citation is None, name
    assert json.loads(Path("tests/fixtures/confirmed_rules.json").read_text()) == []


def test_a_rules_file_from_before_the_object_rules_still_loads(tmp_path) -> None:
    def drop(d):
        for group in ("deck", "pergola", "fire_pit", "fence", "shed_pad"):
            del d[group]

    flat = load_rules(_write(tmp_path, drop)).flat()
    assert not any(name in flat for name in OBJECT_PLACEHOLDERS)


def test_the_steps_rule_is_a_placeholder_with_a_source_and_no_confirmation() -> None:
    rule = load_rules(BUNDLED).flat()["steps.max_riser_m"]
    assert rule.status == "placeholder" and rule.source.startswith("PLACEHOLDER")
    assert rule.confirmed_by is None and rule.citation is None
