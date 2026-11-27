"""Foundation drainage: fall away from the house, with exact surfaces and the unknown policy."""

import numpy as np
import pytest
import shapely
from shapely.geometry import box

from slopepack.design import DrainageRulesIn, Surface, drainage
from slopepack.options import Keep, Terrace
from tests.synthetic import plane_surface

HOUSE = box(-5, -4, 5, 4)
RULES = DrainageRulesIn(zone_m=2.0, min_slope_pct=5.0, foundation_offset_m=0.1, placeholder=False)


def falling_surface(percent: float, extent=(-20.0, -20.0, 20.0, 20.0)) -> Surface:
    """Ground that falls `percent` away from the house: z = 1000 - p * distance to the house."""
    s = plane_surface(extent=extent)
    rows, cols = np.indices(s.z.shape)
    xs, ys = s.transform @ (cols + 0.5, rows + 0.5)
    d = shapely.distance(HOUSE, shapely.points(xs, ys))
    s.z = 1000.0 - percent / 100.0 * d
    return s


def run(s: Surface, terraces=None, keep=None, rules=RULES):
    return drainage(s, [HOUSE], terraces or [], keep or [], rules)


def test_ground_falling_12_percent_passes() -> None:
    r = run(falling_surface(12.0))
    # the ground inside the roofline is flat, so the transect from the foundation line (0.1 m
    # inside the roofline) falls 12 % over the 1.9 m that lie outside it: 11.4 % over 2 m
    assert r.status == "pass" and r.min_fall_pct == pytest.approx(11.4, abs=0.01)
    assert r.failing == 0 and r.unknown_count == 0 and r.transects > 100


def test_ground_rising_toward_the_house_fails() -> None:
    r = run(falling_surface(-6.0))
    assert r.status == "fail" and r.failing == r.transects  # every transect fails, beyond 2 sigma


def test_a_flat_terrace_against_the_house_fails_exactly_with_no_uncertainty() -> None:
    t = Terrace(
        "A-T1", 1, "A", 1000.0, "patio", box(-8, -7, 8, 7)
    )  # covers both ends of every transect
    r = run(falling_surface(12.0), [t])
    assert r.status == "fail" and r.min_fall_pct == pytest.approx(0.0, abs=1e-9)
    assert r.min_fall_sigma == 0.0  # both ends designed


def test_a_fall_right_at_the_minimum_is_unknown_not_a_pass() -> None:
    r = run(falling_surface(5.0))
    assert r.status == "unknown" and "within 2 sigma" in r.reason


def test_an_end_on_inferred_ground_is_unknown() -> None:
    s = falling_surface(12.0)
    s.mask[:, :] = 2  # all of it under a roofline
    r = run(s)
    assert r.status == "unknown" and r.unknown_count == r.transects
    assert "inferred" in r.reason


def test_a_deck_keep_area_makes_its_transects_unknown() -> None:
    deck = Keep("K1", 1, "deck", box(-5, 4, 5, 7))  # a deck along the north side
    r = run(falling_surface(12.0), keep=[deck])
    assert r.status == "unknown" and 0 < r.unknown_count < r.transects
    assert r.failing == 0


def test_a_failing_transect_wins_over_unknown_ones() -> None:
    t = Terrace("A-T1", 1, "A", 1000.0, "patio", box(-8, 3, 8, 7))  # flat only along the north side
    r = run(falling_surface(5.0), [t])
    assert r.status == "fail"


def test_without_a_foundation_offset_the_answer_is_unknown_with_the_roofline_reason() -> None:
    r = run(falling_surface(12.0), rules=DrainageRulesIn(2.0, 5.0, None, False))
    assert r.status == "unknown" and "rooflines" in r.reason
    assert r.indicative == "pass"  # what the roofline-as-foundation reading would say


def test_placeholder_thresholds_never_give_a_pass_or_fail() -> None:
    r = run(falling_surface(12.0), rules=DrainageRulesIn(2.0, 5.0, 0.1, True))
    assert r.status == "unknown" and "placeholder" in r.reason and r.indicative == "pass"


def test_off_the_dem_is_unknown() -> None:
    s = falling_surface(
        12.0, extent=(-5.5, -20.0, 20.0, 20.0)
    )  # the DEM ends 0.5 m west of the house
    r = drainage(s, [HOUSE], [], [], RULES)
    assert r.status == "unknown" and r.unknown_count > 0
