"""Cut and fill on exact surfaces. Expected values come from closed forms or an independent
shapely oracle (split the polygon where the plane crosses the level), never from engine helpers."""

import math

import numpy as np
import pytest
from shapely import affinity
from shapely.geometry import LineString, Polygon, box
from shapely.ops import split

from slopepack.design import cut_fill, effective_geometry
from slopepack.options import Terrace
from tests.synthetic import plane_surface

A = 0.1  # slope of the test plane: z = 1000 + 0.1 * x


def terrace(geom, level: float, option: str = "A") -> Terrace:
    return Terrace(f"{option}-T1", 1, option, level, "lawn", geom)


def oracle(geom: Polygon, level: float, a: float = A, b: float = 0.0) -> tuple[float, float]:
    """Exact cut and fill of z = 1000 + a x + b y against ``level`` over ``geom``."""
    cx_level = level - 1000.0
    # the line a x + b y = level - 1000 splits the polygon into a cut side and a fill side
    p = np.array([a, b]) / math.hypot(a, b)
    d0 = cx_level / math.hypot(a, b)
    perp = np.array([-p[1], p[0]])
    mid = p * d0
    line = LineString([mid - perp * 1000, mid + perp * 1000])
    cut = fill = 0.0
    for part in split(geom, line).geoms:
        c = part.centroid
        mean_dz = 1000.0 + a * c.x + b * c.y - level  # linear: the centroid gives the mean
        if mean_dz >= 0:
            cut += mean_dz * part.area
        else:
            fill += -mean_dz * part.area
    return cut, fill


def test_a_rectangle_at_the_plane_height_of_its_centre_balances_exactly() -> None:
    s = plane_surface()
    r = cut_fill(s, terrace(box(-5, -4, 5, 4), 1000.0), None)
    # edge-aligned plane: the midpoint rule is exact, so no tolerance is needed
    assert r.cut == pytest.approx(10.0, rel=1e-9) and r.fill == pytest.approx(10.0, rel=1e-9)
    assert r.changed_area == pytest.approx(80.0, rel=1e-9)


def test_a_rotated_offset_rectangle_matches_the_polygon_oracle() -> None:
    geom = affinity.translate(affinity.rotate(box(-5, -4, 5, 4), 30, origin=(0, 0)), 0.07, 0.0)
    level = 1000.0 + A * 0.07 + 0.05
    r = cut_fill(plane_surface(), terrace(geom, level), None)
    want_cut, want_fill = oracle(geom, level)
    assert r.cut == pytest.approx(want_cut, rel=0.01)
    assert r.fill == pytest.approx(want_fill, rel=0.01)


def test_a_terrace_above_the_plane_is_all_fill() -> None:
    geom = box(-3, -2, 7, 6)
    r = cut_fill(plane_surface(), terrace(geom, 1002.0), None)
    c = geom.centroid
    assert r.cut == 0.0
    assert r.fill == pytest.approx((1002.0 - (1000.0 + A * c.x)) * geom.area, rel=0.005)


def test_the_systematic_band_is_the_oracle_at_the_shifted_levels_plus_the_random_part() -> None:
    geom = box(-5, -4, 5, 4)
    r = cut_fill(plane_surface(), terrace(geom, 1000.0), None)
    cut, fill = oracle(geom, 1000.0)
    sys2 = 2 * 0.04  # the surface may sit 2 sigma_sys higher or lower
    # surface higher by 2 sigma_sys = level lower by it: more cut, less fill (and the reverse)
    cut_up, fill_down = oracle(geom, 1000.0 - sys2)
    cut_down, fill_up = oracle(geom, 1000.0 + sys2)
    rand = 0.03 * math.sqrt(40.0)  # A_cut = 40 m2, L = 1 m: sigma_r * L * sqrt(A)
    hi = math.hypot(cut_up - cut, 2 * rand)
    lo = math.hypot(cut - cut_down, 2 * rand)
    assert r.cut_range == pytest.approx((cut - lo, cut + hi), rel=1e-6)
    assert r.sigma_cut == pytest.approx(
        math.hypot(((cut_up - cut) + (cut - cut_down)) / 4.0, rand), rel=1e-6
    )
    hi_f = math.hypot(fill_up - fill, 2 * rand)
    lo_f = math.hypot(fill - fill_down, 2 * rand)
    assert r.fill_range == pytest.approx((fill - lo_f, fill + hi_f), rel=1e-6)


def test_cut_and_fill_ranges_are_anticorrelated_not_independent() -> None:
    # a shared offset raises cut and lowers fill together: at the high end of cut, fill is low
    geom = box(-5, -4, 5, 4)
    r = cut_fill(plane_surface(), terrace(geom, 1000.0), None)
    assert r.cut_range[1] > r.cut > r.cut_range[0] and r.fill_range[1] > r.fill > r.fill_range[0]
    # the balance (cut - fill) moves by about twice the offset's effect, not by their quadrature
    assert (r.cut_range[1] - r.cut) + (r.fill_range[1] - r.fill) > 2 * (r.sigma_cut + r.sigma_fill)


def test_a_level_equal_to_the_ground_still_has_a_range() -> None:
    s = plane_surface(a=0.0)
    geom = box(-5, -4, 5, 4)
    r0 = cut_fill(s, terrace(geom, 1000.0), None)
    assert r0.cut == 0.0 and r0.fill == 0.0
    # 2 sigma_sys = 0.08 m over 80 m2: a systematic offset could turn all of it into cut
    assert r0.cut_range == pytest.approx((0.0, 80 * 0.08), rel=1e-9)
    assert r0.fill_range == pytest.approx((0.0, 80 * 0.08), rel=1e-9)
    r1 = cut_fill(s, terrace(geom, 1000.01), None)  # 1 cm above: all fill, 0.8 m3
    assert r1.cut == 0.0 and r1.fill == pytest.approx(0.8, rel=1e-9)
    assert r1.cut_range == pytest.approx((0.0, 80 * (0.08 - 0.01)), rel=1e-9)


def test_hrdem_sigmas_are_all_systematic_and_roofs_are_not_counted_twice() -> None:
    from slopepack.design import Sigmas

    s = plane_surface(sigmas=(0.158, 0.158, 0.5, 0.5))  # placeholder values, no random part
    assert Sigmas(0.158, None, 0.5, None).systematic_inferred == 0.5
    geom = box(-5, -4, 5, 4)
    s = plane_surface()
    s.sigmas = Sigmas(0.158, None, 0.5, None)
    r = cut_fill(s, terrace(geom, 1000.0), None)
    cut = oracle(geom, 1000.0)[0]
    up = oracle(geom, 1000.0 - 2 * 0.158)[0]
    down = oracle(geom, 1000.0 + 2 * 0.158)[0]
    # the shifted levels cross the plane inside a cell (3.16 m is not a multiple of 0.2 m), so the
    # midpoint rule differs from the exact integral by about 0.05 %
    assert r.cut_range == pytest.approx((down, up), rel=2e-3)
    assert r.sigma_cut == pytest.approx(((up - cut) + (cut - down)) / 4.0, rel=2e-3)  # no random


def test_the_random_term_follows_a_small_area_without_exceeding_full_correlation() -> None:
    from slopepack.design import Sigmas

    s = plane_surface()
    s.sigmas = Sigmas(0.0301, 0.03, 0.25, 0.20)  # systematic ~0.003: random part dominates
    tiny = box(0.0, 0.0, 0.6, 0.6)  # 0.36 m2, all cut at level 999.9
    r = cut_fill(s, terrace(tiny, 999.9), None)
    assert r.cut_area == pytest.approx(0.36)
    full_correlation = 0.03 * 0.36  # sigma_r * A, because A < L^2
    assert r.sigma_cut == pytest.approx(
        math.hypot(((0.0 + 0.0) / 4.0) + 2 * 0.0030 * 0.36 / 2.0, full_correlation), rel=0.05
    )


def test_the_range_is_clipped_at_zero_below() -> None:
    tiny = cut_fill(plane_surface(), terrace(box(0, 0, 0.6, 0.6), 1000.0 - 0.02), None)
    assert tiny.cut_range[0] >= 0.0


def test_a_terrace_partly_outside_the_dem_is_unknown_with_the_missing_area() -> None:
    s = plane_surface(extent=(-6.0, -20.0, 20.0, 20.0))  # nothing west of x = -6
    r = cut_fill(s, terrace(box(-8, -4, 2, 4), 1000.0), None)  # 2 m of the 10 m width is off
    assert r.cut is None and r.fill is None
    assert r.uncovered_area == pytest.approx(16.0, rel=1e-9)
    assert "outside the DEM" in r.reason


def test_nodata_inside_the_terrace_makes_it_unknown() -> None:
    s = plane_surface()
    s.z[s.z.shape[0] // 2, s.z.shape[1] // 2] = np.nan
    s.mask[s.z.shape[0] // 2, s.z.shape[1] // 2] = 0
    r = cut_fill(s, terrace(box(-1, -1, 1, 1), 1000.0), None)
    assert r.cut is None and r.uncovered_area == pytest.approx(0.04, rel=1e-6)


def test_inferred_cells_are_counted_exactly_and_use_their_own_random_sigma() -> None:
    from slopepack.design import Sigmas

    s = plane_surface()
    s.sigmas = Sigmas(0.03, 0.03, 0.20, 0.20)  # no systematic part: only the random terms remain
    xs = s.transform.c + (np.arange(s.z.shape[1]) + 0.5) * 0.2
    ys = s.transform.f - (np.arange(s.z.shape[0]) + 0.5) * 0.2
    patch = (np.abs(ys)[:, None] < 1.0) & (np.abs(xs)[None, :] < 1.0)  # 2 x 2 m on the cut line
    s.mask[patch] = 2
    r = cut_fill(s, terrace(box(-5, -4, 5, 4), 1000.0), None)
    assert r.inferred_area == pytest.approx(4.0, rel=1e-9)
    # cut cells: 40 m2 of which 2 m2 under the roof; open 38 m2 at sigma_r 0.03, L = 1 m
    want = math.hypot(0.03 * math.sqrt(38.0), 0.20 * 2.0)
    assert r.sigma_cut == pytest.approx(want, rel=1e-9)
    assert r.sigma_fill == pytest.approx(want, rel=1e-9)


def test_keep_areas_are_excluded_from_the_changed_ground() -> None:
    t = terrace(box(-5, -4, 5, 4), 1000.0)
    keep = box(-1, -1, 1, 2)  # 2 x 3 m
    assert effective_geometry(t, keep).area == pytest.approx(80.0 - 6.0)
    r = cut_fill(plane_surface(), t, keep)
    assert r.changed_area == pytest.approx(74.0, rel=1e-9)
    assert effective_geometry(t, None).equals(t.geometry)


def test_a_terrace_entirely_outside_the_dem_is_unknown() -> None:
    r = cut_fill(plane_surface(), terrace(box(100, 100, 110, 104), 1000.0), None)
    assert r.cut is None and r.uncovered_area == pytest.approx(40.0, rel=1e-9)


def test_multipolygon_and_holes() -> None:
    from shapely.geometry import MultiPolygon

    outer, hole = box(-5, -4, 5, 4), box(-1, -1, 1, 1)
    donut = Polygon(outer.exterior.coords, [hole.exterior.coords])
    r = cut_fill(plane_surface(), terrace(donut, 1000.0), None)
    assert r.changed_area == pytest.approx(76.0, rel=1e-9)
    want = oracle(outer, 1000.0)[0] - oracle(hole, 1000.0)[0]
    assert r.cut == pytest.approx(want, rel=1e-6)
    two = MultiPolygon([box(-5, -4, -1, 0), box(2, 2, 6, 6)])
    r2 = cut_fill(plane_surface(), terrace(two, 1000.0), None)
    assert r2.cut == pytest.approx(sum(oracle(g, 1000.0)[0] for g in two.geoms), rel=1e-6)


def test_a_keep_area_crossing_the_terrace_edge_removes_only_the_overlap() -> None:
    t = terrace(box(-5, -4, 5, 4), 1000.0)
    keep = box(4, -1, 8, 1)  # 1 x 2 m of it lies inside the terrace
    assert effective_geometry(t, keep).area == pytest.approx(78.0)
    assert cut_fill(plane_surface(), t, keep).changed_area == pytest.approx(78.0, rel=1e-9)


def test_a_bad_sigma_split_and_a_rotated_grid_are_refused() -> None:
    from slopepack.design import Sigmas, Surface

    with pytest.raises(ValueError, match="bad sigma split"):
        Sigmas(0.05, 0.06, 0.25, 0.2)  # random larger than the total
    s = plane_surface()
    with pytest.raises(ValueError, match="north-up"):
        Surface(s.z, s.mask, s.transform * s.transform.rotation(10), s.sigmas)


def test_a_sloping_terrace_edge_through_partial_cells_stays_within_one_percent() -> None:
    geom = Polygon([(-5.03, -4.01), (5.11, -3.97), (4.93, 4.09), (-4.97, 3.91)])
    level = 1000.2
    r = cut_fill(plane_surface(), terrace(geom, level), None)
    want_cut, want_fill = oracle(geom, level)
    assert r.cut == pytest.approx(want_cut, rel=0.01)
    assert r.fill == pytest.approx(want_fill, rel=0.01)
