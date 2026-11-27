"""Wall heights, the permit rule, the combined-wall rule and the takeoff, on exact surfaces."""

import math

import pytest
from shapely.geometry import LineString, box

from slopepack.design import (
    TakeoffRulesIn,
    _mm,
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
        assert o.combined_height == pytest.approx(1.2 if flagged else 0.6, abs=1e-9)
    assert [o.combined_with for o in out] == ([["A-2"], ["A-1"]] if flagged else [[], []])


def test_heights_are_rounded_to_the_nearest_millimetre_float() -> None:
    assert _mm(0.071) == 0.071 and repr(_mm(0.071)) == "0.071"  # not 0.07100000000000001
    assert _mm(1.2000000000000002) == 1.2 and _mm(0.1 + 0.2) == 0.3
    assert _mm(1.0004) == 1.0 and _mm(1.0006) == 1.001


def test_a_sum_that_only_rounding_pushes_over_the_threshold_counts() -> None:
    terraces, walls = _pair(
        0.5, level_mid=1000.1, level_hi=1000.3
    )  # 0.1 and 0.2: sum 0.30000000000000004
    s = plane_surface()
    results = [wall_heights(s, w, terraces, None, permit_height_m=0.3) for w in walls]
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=0.3)
    assert all(o.permit is True and o.combined_height == 0.3 for o in out)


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
    assert [o.permit for o in out] == [False, True]  # 0.6 m, and a 1.2 m wall in option B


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
    t = takeoff(r, rules)
    h = hi - 1000.0
    assert (
        t.block_courses == courses
    )  # ceil(1.3 / 0.15 - 1e-9) = 9; 0.9 / 0.15 is 6.000000000000001
    assert t.base_gravel_m3 == pytest.approx(8.0 * 0.6 * 0.15)
    assert t.backfill_m3 == pytest.approx(h * 8.0 * 0.3)
    assert t.block_courses_range == (courses, courses)  # sigma 0: the range is the value


def test_an_l_shaped_corner_drawn_as_two_walls_is_not_stacked() -> None:
    # a 0.7 m raised terrace with walls on two sides meeting at a corner retains 0.7 m, not 1.4 m
    terraces = [terr("A-T1", box(0, 0, 10, 8), 1000.7)]
    s = plane_surface(a=0.0)
    walls = [wall(10, 0, 10, 8, id_="A-1"), wall(0, 8, 10, 8, id_="A-2")]
    walls[1] = wall(10, 8, 0, 8, id_="A-2")
    results = [wall_heights(s, w, terraces, None, permit_height_m=T) for w in walls]
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=T)
    assert [o.combined_with for o in out] == [[], []]
    assert [o.permit for o in out] == [False, False]


def test_a_partner_with_no_data_stops_a_firm_no() -> None:
    s = plane_surface(extent=(-6.0, -20.0, 20.0, 20.0))  # the DEM ends at x = 20
    terraces = [
        terr("A-T1", box(0, 0, 10, 8), 1000.0),
        terr("A-T2", box(10, 0, 10.5, 8), 1000.4),
        terr("A-T3", box(10.5, 0, 30, 8), 1000.8),
    ]
    near = wall(10, 0, 10, 8, id_="A-1")
    far = wall(10.5, 0, 10.5, 30, id_="A-2")  # runs past the DEM: some samples have no data
    walls = [near, far]
    results = [wall_heights(s, w, terraces, None, permit_height_m=T) for w in walls]
    assert results[0].permit is False and results[1].unknown > 0
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=T)
    assert out[0].permit is None and out[1].permit is None  # one group, one answer: unknown


def test_three_walls_chain_into_one_group() -> None:
    terraces = [
        terr("A-T1", box(0, 0, 10, 8), 1000.0),
        terr("A-T2", box(10, 0, 10.8, 8), 1000.4),
        terr("A-T3", box(10.8, 0, 11.6, 8), 1000.8),
        terr("A-T4", box(11.6, 0, 30, 8), 1001.2),
    ]
    walls = [
        wall(10, 0, 10, 8, id_="A-1"),
        wall(10.8, 0, 10.8, 8, id_="A-2"),
        wall(11.6, 0, 11.6, 8, id_="A-3"),
    ]
    s = plane_surface()
    results = [wall_heights(s, w, terraces, None, permit_height_m=T) for w in walls]
    out = combine_walls(walls, results, combine_within_m=1.0, permit_height_m=T)
    assert [sorted(o.combined_with) for o in out] == [
        ["A-2", "A-3"],
        ["A-1", "A-3"],
        ["A-1", "A-2"],
    ]
    assert all(o.permit is True and o.combined_height == pytest.approx(1.2) for o in out)


def test_the_bounds_not_the_sigma_at_the_highest_sample_drive_the_decision() -> None:
    # one sample is higher (1.20) with a small sigma; the southern half (1.19) is inferred ground
    s = plane_surface(a=0.0)
    s.mask[:, :] = 1
    terraces = [terr("A-T1", box(0, 0, 10, 8), 1000.0)]
    s.z[:] = 1001.2  # flat ground at 1001.2 east of the wall: height 1.2 everywhere
    w = wall(10, 0, 10, 8)
    # make the southern half of the wall inferred (sigma 0.25), with ground a little lower
    rows = s.z.shape[0]
    for r in range(rows):
        y = s.transform.f - (r + 0.5) * 0.2
        if y < 4.0:
            s.mask[r, :] = 2
            s.z[r, :] = 1001.19
    r = wall_heights(s, w, terraces, None, permit_height_m=T)
    assert r.max_height == pytest.approx(1.2)
    # the sample on the inferred/measured boundary blends 1001.2 and 1001.19 and takes sigma 0.25
    assert r.upper == pytest.approx(1.195 + 2 * 0.25)
    assert r.lower == pytest.approx(1.2 - 2 * 0.05)
    assert r.permit is None


def test_a_wall_with_several_vertices_follows_its_length() -> None:
    terraces = [terr("A-T1", box(0, 0, 10, 10), 1000.0)]
    w = Wall(
        "A-1", 1, "A", "block", LineString([(10, 0), (10, 5), (5, 10)])
    )  # runs along two edges? no: bends in
    r = wall_heights(plane_surface(a=0.1), w, terraces, None, permit_height_m=T)
    assert r.length == pytest.approx(5.0 + math.hypot(5, 5))
    assert r.samples[0][0] == 0.0 and r.samples[-1][0] == pytest.approx(r.length)


def test_a_wall_that_doubles_back_does_not_crash() -> None:
    terraces = [terr("A-T1", box(0, 0, 10, 8), 1000.0)]
    w = Wall("A-1", 1, "A", "block", LineString([(0, 0), (1, 0), (0, 0)]))
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    assert r.unknown >= 1 or r.max_height is not None  # reported, not an exception


def test_a_side_point_on_a_shared_edge_uses_the_conservative_pairing() -> None:
    # at the wall's end (y = 8) the side points sit on the edge shared by two terraces: both
    # candidates are considered and the larger step wins
    terraces = [
        terr("A-T1", box(0, 0, 10, 8), 1000.0),
        terr("A-T2", box(10, 0, 20, 8), 1001.0),
        terr("A-T3", box(10, 8, 20, 16), 1001.5),
    ]
    w = wall(10, 4, 10, 8)
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    assert r.samples[-2][1] == pytest.approx(1.0)  # before the end only T2 is beside the wall
    assert r.max_height == pytest.approx(1.5) and r.at_chainage == pytest.approx(4.0)


def test_ground_next_to_a_building_uses_the_inferred_sigma() -> None:
    s = plane_surface(a=0.0)
    s.mask[:, :] = 1
    s.mask[:, s.z.shape[1] // 2 :] = 2  # the east half of the DEM is under a roofline
    terraces = [terr("A-T1", box(-10, -5, 0, 5), 1000.0)]
    w = wall(0, -5, 0, 5)
    # the wall sits exactly on the boundary between measured and inferred cells
    r = wall_heights(s, w, terraces, None, permit_height_m=T)
    assert r.sigma_at_max == pytest.approx(0.25)


def test_backfill_is_clipped_at_zero_and_unknown_samples_give_no_takeoff() -> None:
    terraces, w = step(1000.0, 1001.0)
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    rules = TakeoffRulesIn(0.15, 0.15, 0.6, 0.3)
    assert takeoff(r, rules).backfill_range[0] == pytest.approx(r.length * 1.0 * 0.3)  # sigma 0
    s = plane_surface(a=0.0)
    r2 = wall_heights(
        s, wall(10, 0, 10, 8), [terr("A-T1", box(0, 0, 10, 8), 1000.04)], None, permit_height_m=T
    )
    t2 = takeoff(r2, rules)
    assert t2.backfill_range[0] == 0.0 or t2.backfill_range[0] >= 0.0  # never negative
    s3 = plane_surface(extent=(-6.0, -20.0, 20.0, 20.0))
    r3 = wall_heights(
        s3,
        wall(-10, 0, -10, 8),
        [terr("A-T1", box(-30, 0, -10, 8), 1000.0)],
        None,
        permit_height_m=T,
    )
    t3 = takeoff(r3, rules)
    assert t3.block_courses is None and t3.backfill_m3 is None and t3.base_gravel_m3 > 0


def test_a_permit_answer_comes_with_its_reason() -> None:
    terraces, w = step(1000.0, 1001.3)
    r = wall_heights(plane_surface(), w, terraces, None, permit_height_m=T)
    assert r.reason == "retains 1.300 m; threshold 1.2 m (yes)"
