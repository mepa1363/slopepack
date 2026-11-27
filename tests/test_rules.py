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
            foundation_offset_m={"value": 0.4, "status": "confirmed", "source": "survey"}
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
