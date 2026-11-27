"""Pure terrain maths on arrays: no file or network access. Conventions in docs/adr/0004.

Arrays have row 0 at the north edge (GeoTIFF order). x is east, y is north.
"""

import math

import numpy as np
from affine import Affine

CONTOUR_INTERVALS_M = (0.1, 0.25, 0.5, 1.0)
# Aspect is shown only where slope exceeds ASPECT_K x its noise. Flat-ground slope noise is
# Rayleigh-distributed, so P(slope > k sigma) = exp(-k^2 / 2); k = 2.45 gives 5 %.
ASPECT_K = 2.45


def pick_interval(sigma_v_m: float) -> float | None:
    """Smallest standard contour interval >= 2 * sigma, or None if sigma is too large."""
    for interval in CONTOUR_INTERVALS_M:
        if interval >= 2 * sigma_v_m - 1e-12:
            return interval
    return None


def horn_gradient(z: np.ndarray, valid: np.ndarray, cell_m: float) -> tuple[np.ndarray, np.ndarray]:
    """Horn (1981) 3x3 gradient (dz/dx east, dz/dy north), in metres per metre.

    NaN where the cell or any of its 8 neighbours is invalid or outside the array.
    """
    zz = np.where(valid, z, np.nan).astype("float64")
    pad = np.pad(zz, 1, constant_values=np.nan)
    a, b, c = pad[:-2, :-2], pad[:-2, 1:-1], pad[:-2, 2:]
    d, f = pad[1:-1, :-2], pad[1:-1, 2:]
    g, h, i = pad[2:, :-2], pad[2:, 1:-1], pad[2:, 2:]
    gx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * cell_m)
    gy = ((a + 2 * b + c) - (g + 2 * h + i)) / (8 * cell_m)
    ok = np.pad(valid & np.isfinite(zz), 1)
    window_ok = np.ones(z.shape, dtype=bool)
    for dr in range(3):  # the kernel skips the centre cell, but the whole window must be valid
        for dc in range(3):
            window_ok &= ok[dr : dr + z.shape[0], dc : dc + z.shape[1]]
    return np.where(window_ok, gx, np.nan), np.where(window_ok, gy, np.nan)


def slope_pct(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    return 100.0 * np.hypot(gx, gy)


def aspect_deg(gx: np.ndarray, gy: np.ndarray, min_slope_pct: float) -> np.ndarray:
    """Azimuth of the downslope direction, degrees clockwise from north, in [0, 360).

    NaN where slope is below ``min_slope_pct`` (its noise): there the direction is not known.
    """
    az = np.degrees(np.arctan2(-gx, -gy)) % 360.0
    return np.where(slope_pct(gx, gy) >= min_slope_pct, az, np.nan)


def slope_sigma_pct(sigma_v_m: float, cell_m: float) -> float:
    """1-sigma slope noise (percent) from independent cell errors through the Horn kernel.

    var(gx) = 12 sigma^2 / (8 h)^2, so sigma_slope = 100 * sqrt(12) / 8 * sigma / h. HRDEM errors
    are spatially correlated, so this is a pessimistic bound on the noise in slope.
    """
    return 100.0 * math.sqrt(12.0) / 8.0 * sigma_v_m / cell_m


def derived_status(mask: np.ndarray) -> np.ndarray:
    """Status of a 3x3-derived value: 2 (inferred) if any cell of its window is inferred,
    else the cell's own status (0 outside, 1 measured)."""
    inferred = np.pad(mask == 2, 1)
    near = np.zeros(mask.shape, dtype=bool)
    for dr in range(3):
        for dc in range(3):
            near |= inferred[dr : dr + mask.shape[0], dc : dc + mask.shape[1]]
    out = mask.copy()
    out[near & (mask > 0)] = 2
    return out


def sample_bilinear(z: np.ndarray, transform: Affine, x: float, y: float) -> float:
    """Bilinear value at (x, y); NaN if any of the 4 surrounding cell centres is invalid."""
    fc, fr = (~transform) @ (x, y)
    fc, fr = fc - 0.5, fr - 0.5
    c0, r0 = math.floor(fc), math.floor(fr)
    if c0 < 0 or r0 < 0 or c0 + 1 >= z.shape[1] or r0 + 1 >= z.shape[0]:
        return math.nan
    tc, tr = fc - c0, fr - r0
    block = z[r0 : r0 + 2, c0 : c0 + 2].astype("float64")
    if not np.isfinite(block).all():
        return math.nan
    w = np.array([[(1 - tc) * (1 - tr), tc * (1 - tr)], [(1 - tc) * tr, tc * tr]])
    return float((block * w).sum())


def spot_sigma(sigma_v_m: float, sigma_h_m: float, gradient: float) -> float:
    """Vertical sigma of a point whose horizontal position is uncertain by ``sigma_h_m``."""
    if not math.isfinite(gradient):
        raise ValueError("gradient is not known here; the horizontal term cannot be added")
    return math.hypot(sigma_v_m, sigma_h_m * abs(gradient))
