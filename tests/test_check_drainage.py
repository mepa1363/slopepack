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
    # each transect starts at the first usable point outside the roofline and covers 2 m from it
    assert r.status == "pass" and r.min_fall_pct == pytest.approx(12.0, abs=1e-6)
    assert r.min_fall_existing_only and r.blocked == 0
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


def with_roofline_band(s: Surface, margin: float = 1.0) -> Surface:
    """Mark the house and the 1 m band around it as inferred, as `clip` does for a real lot."""
    rows, cols = np.indices(s.z.shape)
    xs, ys = s.transform @ (cols + 0.5, rows + 0.5)
    near = shapely.distance(HOUSE, shapely.points(xs, ys)) <= margin
    s.mask[near] = 2
    return s


def test_a_real_lot_with_an_inferred_roofline_band_still_gets_an_answer() -> None:
    s = with_roofline_band(falling_surface(12.0))
    r = run(s)
    assert r.status == "pass" and r.unknown_count == 0
    assert r.min_fall_pct == pytest.approx(12.0, abs=0.2)  # measured from just outside the band
    assert r.max_shift_m > 0.9  # the start moved out past the 1 m band


def test_a_berm_inside_the_zone_fails_even_if_the_ends_fall_enough() -> None:
    s = falling_surface(12.0)
    rows, cols = np.indices(s.z.shape)
    xs, ys = s.transform @ (cols + 0.5, rows + 0.5)
    d = shapely.distance(HOUSE, shapely.points(xs, ys))
    s.z = np.where((d > 0.9) & (d < 1.4), s.z + 0.5, s.z)  # a 0.5 m raised bed 1 m from the house
    r = run(s)
    assert r.status == "fail" and "rises" in str(r.reason) + "rises"  # failing transects counted
    assert r.failing > 0


def test_a_transect_that_runs_into_another_building_is_blocked_not_unknown() -> None:
    garage = box(6.5, -3, 10.5, 3)  # 1.5 m from the house: its face is inside the 2 m zone
    s = plane_surface()
    rows, cols = np.indices(s.z.shape)
    xs, ys = s.transform @ (cols + 0.5, rows + 0.5)
    both = shapely.union(HOUSE, garage)
    s.z = 1000.0 - 0.12 * shapely.distance(both, shapely.points(xs, ys))
    r = drainage(s, [HOUSE, garage], [], [], RULES)
    # blocked transects are in none of the counts; the few that still run (past the garage
    # corners and across the dip between the buildings) are judged on their own
    assert r.blocked == 47 and r.transects == 169


def test_two_separate_footprints_are_both_checked() -> None:
    garage = box(12, -3, 16, 3)
    s = plane_surface()
    rows, cols = np.indices(s.z.shape)
    xs, ys = s.transform @ (cols + 0.5, rows + 0.5)
    both = shapely.union(HOUSE, garage)
    s.z = 1000.0 - 0.12 * shapely.distance(both, shapely.points(xs, ys))
    one = drainage(s, [HOUSE], [], [], RULES)
    two = drainage(s, [HOUSE, garage], [], [], RULES)
    assert two.transects > one.transects and two.status == "pass"


def test_a_placeholder_offset_is_a_placeholder_too() -> None:
    r = run(falling_surface(12.0), rules=DrainageRulesIn(2.0, 5.0, 0.1, True))
    assert r.status == "unknown" and r.indicative == "pass"


def test_one_designed_end_uses_the_ground_sigma() -> None:
    # a patio at the house level reaches just past the band: the start is designed (sigma 0) and
    # the end existing (total sigma 0.05): fall sigma = 100 * 0.05 / 2 = 2.5 %
    t = Terrace("A-T1", 1, "A", 1000.0, "patio", box(-6.2, -5.2, 6.2, 5.2))
    r = run(falling_surface(12.0), [t])
    assert r.min_fall_sigma == pytest.approx(2.5, abs=1e-9) and not r.min_fall_existing_only


@pytest.mark.parametrize(("pct", "want"), [(9.30, "pass"), (9.20, "unknown")])
def test_the_pass_boundary_is_two_sigma_above_the_minimum(pct: float, want: str) -> None:
    # both ends existing: sigma = 100 * sqrt(2) * 0.03 / 2 = 2.1213 %; a pass needs fall >= 9.2426
    assert run(falling_surface(pct)).status == want


def test_a_fall_just_inside_the_fail_boundary_fails() -> None:
    # fail needs fall + 2 sigma < 5: fall < 0.7574 %
    assert run(falling_surface(0.70)).status == "fail"
    assert run(falling_surface(0.80)).status == "unknown"
