"""Wall heights, the permit rule, the combined-wall rule and the takeoff, on exact surfaces."""

import math

import pytest
from shapely.geometry import LineString, box

from slopepack.design import (
    TakeoffRulesIn,
    combine_walls,
    takeoff,
    wall_heights,
)
from slopepack.options import Terrace, Wall
from tests.synthetic import plane_surface

T = 1.2  # the permit height used in these tests


def terr(id_: str, geom, level: float, option: str = "A") -> Terrace:
    return Terrace(id_, 1, option, level, "lawn", geom)


def wall(x0: float, y0: float, x1: float, y1: float, option: str = "A", id_: str = "A-1") -> Wall:
    return Wall(id_, 1, option, "block", LineString([(x0, y0), (x1, y1)]))


def step(lo: float, hi: float, x: float = 10.0):
    """Two terraces meeting at x: levels `lo` (west) and `hi` (east), and the wall between."""
    return (
        [terr("A-T1", box(0, 0, x, 8), lo), terr("A-T2", box(x, 0, x + 10, 8), hi)],
        wall(x, 0, x, 8),
    )


@pytest.mark.parametrize(("hi", "permit"), [(1001.3, True), (1001.1, False)])
def test_a_step_between_two_designed_levels_is_exact(hi: float, permit: bool) -> None:
    terraces, w = step(1000.0, hi)
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    assert r.max_height == pytest.approx(hi - 1000.0, abs=1e-9)
    assert r.sigma_at_max == 0.0  # both sides designed: no ground uncertainty
    assert r.permit is permit


def test_the_maximum_is_where_the_existing_ground_is_highest() -> None:
    # plane z = 1000 + 0.1 x + 0.1 y; terrace at 1000 west of the wall; the east side is untouched
    terraces = [terr("A-T1", box(0, 0, 10, 8), 1000.0)]
    w = wall(10, 0, 10, 8)
    r = wall_heights(plane_surface(a=0.1, b=0.1), w, terraces, None, permit_height_m=T)
    assert r.max_height == pytest.approx(1.8, abs=1e-9)  # existing(10, 8) - 1000
    assert r.at_chainage == pytest.approx(8.0)
    assert r.sigma_at_max == pytest.approx(0.05)  # one side is existing: the ground sigma
    assert r.permit is True  # 1.8 - 2 * 0.05 >= 1.2


def test_a_height_within_two_sigma_of_the_threshold_is_neither_yes_nor_no() -> None:
    # existing ground at x = 10 is 1001.25 (a = 0.125): height 1.25, sigma 0.05: 1.15..1.35
    r = wall_heights(
        plane_surface(a=0.125), wall(10, 0, 10, 8), [terr("A-T1", box(0, 0, 10, 8), 1000.0)],
        None, permit_height_m=T,
    )  # fmt: skip
    assert r.max_height == pytest.approx(1.25, abs=1e-9)
    assert r.permit is None and "within 2 sigma" in r.reason


def test_samples_every_quarter_metre_and_at_the_end() -> None:
    terraces, w = step(1000.0, 1001.0)
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    assert [round(s, 3) for s, _, _ in r.samples][:3] == [0.0, 0.25, 0.5]
    assert r.samples[-1][0] == pytest.approx(8.0) and len(r.samples) == 33


def test_a_wall_off_the_dem_has_no_permit_answer() -> None:
    s = plane_surface(extent=(-6.0, -20.0, 20.0, 20.0))
    terraces = [terr("A-T1", box(-30, 0, -10, 8), 1000.0)]
    w = wall(-10, 0, -10, 8)  # the untouched east side is outside the DEM
    r = wall_heights(s, w, terraces, None, permit_height_m=T)
    assert r.permit is None and "no data" in r.reason and r.max_height is None


def test_a_keep_area_makes_its_side_existing_ground() -> None:
    terraces, w = step(1000.0, 1001.3)
    keep = box(10, 0, 20, 8)  # the whole east terrace is not to be touched
    r = wall_heights(plane_surface(a=0.0), w, terraces, keep, permit_height_m=T)
    assert r.max_height == pytest.approx(
        0.0, abs=1e-9
    )  # east side is existing = 1000.0 (flat plane)


def _pair(width: float, level_mid: float = 1000.6, level_hi: float = 1001.2):
    """Walls at x = 10 and x = 10 + width, between terraces at 1000.0 / mid / hi."""
    terraces = [
        terr("A-T1", box(0, 0, 10, 8), 1000.0),
        terr("A-T2", box(10, 0, 10 + width, 8), level_mid),
        terr("A-T3", box(10 + width, 0, 30, 8), level_hi),
    ]
    return terraces, [wall(10, 0, 10, 8, id_="A-1"), wall(10 + width, 0, 10 + width, 8, id_="A-2")]


@pytest.mark.parametrize(("width", "flagged"), [(0.8, True), (1.2, False)])
def test_two_0_6_m_walls_combine_only_when_close(width: float, flagged: bool) -> None:
    terraces, walls = _pair(width)
    s = plane_surface()
    results = [wall_heights(s, w, terraces, None, permit_height_m=T) for w in walls]
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=T)
    for o in out:
        assert o.permit is flagged  # 0.6 alone is fine (False); 0.6 + 0.6 = 1.2 reaches 1.2
        assert (o.combined_height == pytest.approx(1.2, abs=1e-9)) == flagged or not flagged
    assert [o.combined_with for o in out] == ([["A-2"], ["A-1"]] if flagged else [[], []])


def test_float_sums_are_rounded_to_a_millimetre_before_comparing() -> None:
    assert 0.6 + 0.6 == 1.2 and 0.1 + 0.2 != 0.3  # the float trap the rounding guards against
    terraces, walls = _pair(0.5, level_mid=1000.1, level_hi=1000.3)  # 0.1 and 0.2 -> 0.3 only
    s = plane_surface()
    results = [wall_heights(s, w, terraces, None, permit_height_m=0.3) for w in walls]
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=0.3)
    assert all(o.permit is True for o in out)  # 0.1 + 0.2 reaches 0.3 once rounded


def test_walls_of_different_options_never_combine() -> None:
    ta, wa = _pair(0.8)
    walls = [wa[0], Wall("B-1", 1, "B", "block", wa[1].geometry)]
    tb = [
        terr("B-T1", box(0, 0, 10.8, 8), 1000.0, "B"),
        terr("B-T2", box(10.8, 0, 30, 8), 1001.2, "B"),
    ]
    s = plane_surface()
    results = [
        wall_heights(s, walls[0], ta, None, permit_height_m=T),
        wall_heights(s, walls[1], tb, None, permit_height_m=T),
    ]
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=T)
    assert [o.combined_with for o in out] == [[], []]


@pytest.mark.parametrize(("hi", "courses"), [(1001.3, 9), (1000.9, 6)])
def test_takeoff_quantities_are_exact(hi: float, courses: int) -> None:
    terraces, w = (
        [terr("A-T1", box(0, 0, 10, 8), 1000.0), terr("A-T2", box(10, 0, 20, 8), hi)],
        wall(10, 0, 10, 8),
    )
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    rules = TakeoffRulesIn(
        block_course_m=0.15, base_depth_m=0.15, base_width_m=0.6, drain_zone_m=0.3
    )
    t = takeoff(w, r, rules)
    h = hi - 1000.0
    assert (
        t.block_courses == courses
    )  # ceil(1.3 / 0.15 - 1e-9) = 9; 0.9 / 0.15 is 6.000000000000001
    assert t.base_gravel_m3 == pytest.approx(8.0 * 0.6 * 0.15)
    assert t.backfill_m3 == pytest.approx(h * 8.0 * 0.3)
    assert math.isclose(t.block_courses_range[0], courses) and t.block_courses_range[1] == courses
