import math

import numpy as np
import pytest
from rasterio.transform import from_origin

from slopepack.terrain import (
    aspect_deg,
    derived_status,
    horn_gradient,
    pick_interval,
    sample_bilinear,
    slope_pct,
    slope_sigma_pct,
    spot_sigma,
)


@pytest.mark.parametrize(
    ("sigma", "interval"),
    [(0.05, 0.1), (0.0500001, 0.25), (0.125, 0.25), (0.158, 0.5), (0.25, 0.5), (0.5, 1.0)],
)
def test_pick_interval_is_smallest_at_least_two_sigma(sigma: float, interval: float) -> None:
    assert pick_interval(sigma) == interval


def test_pick_interval_none_when_sigma_too_large() -> None:
    assert pick_interval(0.51) is None


def _plane(a: float, b: float, n: int = 7, cell: float = 1.0) -> np.ndarray:
    """z = a*E + b*N on a grid whose row 0 is the north edge; E, N in metres from the SW cell."""
    cols, rows = np.meshgrid(np.arange(n), np.arange(n))
    return a * cols * cell + b * (n - 1 - rows) * cell


def test_horn_gradient_of_a_plane_is_exact_and_edges_are_nan() -> None:
    z = _plane(0.03, 0.04)
    gx, gy = horn_gradient(z, np.ones_like(z, dtype=bool), 1.0)
    inner = (slice(1, -1), slice(1, -1))
    assert np.allclose(gx[inner], 0.03) and np.allclose(gy[inner], 0.04)
    assert np.isnan(gx[0, :]).all() and np.isnan(gx[:, -1]).all()


def test_gradient_scales_with_cell_size() -> None:
    z = _plane(0.1, 0.0, cell=2.0)
    gx, _ = horn_gradient(z, np.ones_like(z, dtype=bool), 2.0)
    assert np.allclose(gx[1:-1, 1:-1], 0.1)


def test_invalid_cell_makes_its_whole_window_nan() -> None:
    z = _plane(0.1, 0.0)
    valid = np.ones_like(z, dtype=bool)
    valid[3, 3] = False
    gx, _ = horn_gradient(z, valid, 1.0)
    assert np.isnan(gx[2:5, 2:5]).all()
    assert not np.isnan(gx[1, 1])


def test_slope_5_percent_and_aspect_216_87() -> None:
    z = _plane(0.03, 0.04)
    gx, gy = horn_gradient(z, np.ones_like(z, dtype=bool), 1.0)
    s = slope_pct(gx, gy)
    assert s[3, 3] == pytest.approx(5.0)
    assert aspect_deg(gx, gy, min_slope_pct=0.0)[3, 3] == pytest.approx(
        180 + math.degrees(math.atan(0.75))
    )


@pytest.mark.parametrize(
    ("a", "b", "azimuth"),
    [(0.1, 0.0, 270.0), (-0.1, 0.0, 90.0), (0.0, 0.1, 180.0), (0.0, -0.1, 0.0)],
)
def test_aspect_is_downslope_azimuth_clockwise_from_north(
    a: float, b: float, azimuth: float
) -> None:
    z = _plane(a, b)
    gx, gy = horn_gradient(z, np.ones_like(z, dtype=bool), 1.0)
    assert aspect_deg(gx, gy, min_slope_pct=0.0)[3, 3] == pytest.approx(azimuth)


def test_aspect_is_masked_where_slope_is_below_its_noise() -> None:
    z = _plane(0.03, 0.04)  # 5 % slope
    gx, gy = horn_gradient(z, np.ones_like(z, dtype=bool), 1.0)
    assert np.isnan(aspect_deg(gx, gy, min_slope_pct=6.8)[3, 3])
    assert not np.isnan(aspect_deg(gx, gy, min_slope_pct=4.0)[3, 3])


def test_slope_sigma_formula() -> None:
    # Horn: var(gx) = 12 sigma^2 / (8 h)^2, so sigma_slope% = 100 sqrt(12) / 8 sigma / h
    assert slope_sigma_pct(0.158, 1.0) == pytest.approx(100 * math.sqrt(12) / 8 * 0.158)
    assert slope_sigma_pct(0.158, 2.0) == pytest.approx(slope_sigma_pct(0.158, 1.0) / 2)


def test_derived_status_spreads_inferred_one_cell() -> None:
    m = np.zeros((7, 7), dtype="uint8")
    m[1:6, 1:6] = 1
    m[3, 3] = 2
    out = derived_status(m)
    assert (out[2:5, 2:5] == 2).all()
    assert out[1, 1] == 1 and out[0, 0] == 0
    assert out[3, 5] == 1


def test_sample_bilinear_is_exact_on_a_plane_and_nan_near_gaps() -> None:
    t = from_origin(100.0, 207.0, 1.0, 1.0)
    z = _plane(0.5, 0.25).astype("float64")
    x, y = 100 + 3.25, 207 - 2.5  # inside
    # cell centres are at +0.5; z(E,N) with E=x-100-0.5, N=(207-y)... row 0 is north
    expect = 0.5 * (x - 100 - 0.5) + 0.25 * (7 - 0.5 - (207 - y))
    assert sample_bilinear(z, t, x, y) == pytest.approx(expect)
    z[3, 3] = np.nan
    assert math.isnan(sample_bilinear(z, t, 100 + 3.5, 207 - 3.5))
    assert math.isnan(sample_bilinear(z, t, 99.0, 207 - 3.5))  # outside the raster


def test_spot_sigma_adds_horizontal_error_times_gradient() -> None:
    assert spot_sigma(0.158, 2.0, 0.1) == pytest.approx(math.hypot(0.158, 0.2))
    with pytest.raises(ValueError):
        spot_sigma(0.158, 2.0, float("nan"))
