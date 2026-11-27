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
    assert r.cut == pytest.approx(10.0, rel=0.01) and r.fill == pytest.approx(10.0, rel=0.01)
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


def test_sigma_follows_the_documented_formula_exactly() -> None:
    r = cut_fill(plane_surface(), terrace(box(-5, -4, 5, 4), 1000.0), None)
    # half the 80 m2 cuts: sigma_sys 0.04 * 40 + sigma_random 0.03 * L(=1 m) * sqrt(40)
    want = 0.04 * 40.0 + 0.03 * 1.0 * math.sqrt(40.0)
    assert r.sigma_cut == pytest.approx(want, rel=0.01)  # 1.7897
    assert r.sigma_fill == pytest.approx(want, rel=0.01)


def test_the_range_is_two_sigma_each_side_and_low_is_clipped_at_zero() -> None:
    r = cut_fill(plane_surface(), terrace(box(-5, -4, 5, 4), 1000.0), None)
    assert r.cut_range == pytest.approx((r.cut - 2 * r.sigma_cut, r.cut + 2 * r.sigma_cut))
    tiny = cut_fill(plane_surface(), terrace(box(0, 0, 0.6, 0.6), 1000.0 - 0.02), None)
    assert tiny.cut_range[0] == 0.0  # value - 2 sigma would be negative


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


def test_inferred_cells_are_counted_exactly_and_widen_the_range() -> None:
    s = plane_surface()
    # a 2 x 2 m roofline patch (10 x 10 cells) inside the terrace is inferred
    ys, xs = np.nonzero(
        (np.abs((s.transform.f - (np.arange(s.z.shape[0]) + 0.5) * 0.2)[:, None] - 0.0) < 1.0)
        & (np.abs((s.transform.c + (np.arange(s.z.shape[1]) + 0.5) * 0.2)[None, :] - 0.0) < 1.0)
    )
    s.mask[ys, xs] = 2
    plain = cut_fill(plane_surface(), terrace(box(-5, -4, 5, 4), 1000.0), None)
    r = cut_fill(s, terrace(box(-5, -4, 5, 4), 1000.0), None)
    assert r.inferred_area == pytest.approx(4.0, rel=1e-9)
    assert r.sigma_cut > plain.sigma_cut and r.sigma_fill > plain.sigma_fill


def test_keep_areas_are_excluded_from_the_changed_ground() -> None:
    t = terrace(box(-5, -4, 5, 4), 1000.0)
    keep = box(-1, -1, 1, 2)  # 2 x 3 m
    assert effective_geometry(t, keep).area == pytest.approx(80.0 - 6.0)
    r = cut_fill(plane_surface(), t, keep)
    assert r.changed_area == pytest.approx(74.0, rel=1e-9)
    assert effective_geometry(t, None).equals(t.geometry)


def test_a_sloping_terrace_edge_through_partial_cells_stays_within_one_percent() -> None:
    geom = Polygon([(-5.03, -4.01), (5.11, -3.97), (4.93, 4.09), (-4.97, 3.91)])
    level = 1000.2
    r = cut_fill(plane_surface(), terrace(geom, level), None)
    want_cut, want_fill = oracle(geom, level)
    assert r.cut == pytest.approx(want_cut, rel=0.01)
    assert r.fill == pytest.approx(want_fill, rel=0.01)
