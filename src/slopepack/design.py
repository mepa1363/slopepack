"""Design surface and earthworks (SPEC section 7, ADR 0007).

The design surface equals the existing surface except inside a terrace (and outside every keep
area), where it is the terrace's ``level_m``. Volumes are bank volumes on the DEM grid: each cell
contributes in proportion to the share of it inside the terrace.

All inputs and results are in EPSG:2955 metres and CGVD2013 heights. Nothing here reads files.
"""

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from affine import Affine
from shapely.geometry.base import BaseGeometry

from slopepack.options import Terrace

CORR_LENGTH_M = 1.0  # placeholder correlation length of random LiDAR error (ADR 0007)


@dataclass(frozen=True)
class Sigmas:
    """Vertical sigmas by cell class. ``random_*`` is the cell-to-cell part (None if unknown, in
    which case the whole sigma is treated as a shared offset)."""

    measured: float
    random_measured: float | None
    inferred: float
    random_inferred: float | None

    def __post_init__(self) -> None:
        for total, rand, name in (
            (self.measured, self.random_measured, "measured"),
            (self.inferred, self.random_inferred, "inferred"),
        ):
            if total <= 0 or (rand is not None and not (0 < rand <= total)):
                raise ValueError(f"bad sigma split for {name} cells: total {total}, random {rand}")

    @property
    def systematic_measured(self) -> float:
        """Shared offset of measured cells: sqrt(sigma^2 - random^2), or all of sigma."""
        r = self.random_measured
        return self.measured if r is None else math.sqrt(self.measured**2 - r**2)

    @property
    def systematic_inferred(self) -> float:
        r = self.random_inferred
        return self.inferred if r is None else math.sqrt(self.inferred**2 - r**2)

    @property
    def random(self) -> float:
        return self.random_measured or 0.0

    @property
    def random_under_roofs(self) -> float:
        return self.random_inferred or 0.0


@dataclass
class Surface:
    z: np.ndarray  # existing heights, NaN where unknown; row 0 is north
    mask: np.ndarray  # 0 outside the DEM, 1 measured, 2 inferred (under a roofline)
    transform: Affine
    sigmas: Sigmas

    def __post_init__(self) -> None:
        t = self.transform
        if not (t.b == 0 and t.d == 0 and t.e == -t.a and t.a > 0):
            raise ValueError("the surface grid must be north-up with square cells")
        if self.z.shape != self.mask.shape:
            raise ValueError("z and mask must have the same shape")

    @property
    def cell(self) -> float:
        return float(self.transform.a)


@dataclass
class VolumeResult:
    cut: float | None
    fill: float | None
    sigma_cut: float | None
    sigma_fill: float | None
    cut_range: tuple[float, float] | None
    fill_range: tuple[float, float] | None
    changed_area: float
    inferred_area: float
    uncovered_area: float
    reason: str | None = None
    cut_area: float = 0.0
    fill_area: float = 0.0
    details: dict[str, float] = field(default_factory=dict)


def effective_geometry(terrace: Terrace, keep: BaseGeometry | None) -> BaseGeometry:
    """The part of the terrace that is actually reshaped: keep areas stay as they are."""
    return terrace.geometry if keep is None else terrace.geometry.difference(keep)


def _coverage(surface: Surface, geom: BaseGeometry) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(rows, cols, fraction) of every grid cell that the geometry touches. Rows and columns may
    lie outside the array (the geometry can extend past the DEM)."""
    t, cell = surface.transform, surface.cell
    minx, miny, maxx, maxy = geom.bounds
    c0, c1 = math.floor((minx - t.c) / cell), math.ceil((maxx - t.c) / cell)
    r0, r1 = math.floor((t.f - maxy) / cell), math.ceil((t.f - miny) / cell)
    rows, cols = np.meshgrid(np.arange(r0, r1), np.arange(c0, c1), indexing="ij")
    rows, cols = rows.ravel(), cols.ravel()
    x0, y1 = t.c + cols * cell, t.f - rows * cell
    cells = shapely.box(x0, y1 - cell, x0 + cell, y1)
    shapely.prepare(geom)
    touched = shapely.intersects(geom, cells)  # the prepared geometry must come first
    rows, cols, cells = rows[touched], cols[touched], cells[touched]
    inside = shapely.contains(geom, cells)
    frac = np.ones(rows.size)
    edge = ~inside
    if edge.any():
        frac[edge] = shapely.area(shapely.intersection(cells[edge], geom)) / (cell * cell)
    keep = frac > 1e-12
    return rows[keep], cols[keep], frac[keep]


def cut_fill(surface: Surface, terrace: Terrace, keep: BaseGeometry | None) -> VolumeResult:
    """Cut and fill of one terrace against the existing surface, with 2-sigma ranges."""
    geom = effective_geometry(terrace, keep)
    if geom.is_empty:
        return VolumeResult(0.0, 0.0, 0.0, 0.0, (0.0, 0.0), (0.0, 0.0), 0.0, 0.0, 0.0)
    cell_area = surface.cell**2
    rows, cols, frac = _coverage(surface, geom)
    h, w = surface.z.shape
    inside = (rows >= 0) & (rows < h) & (cols >= 0) & (cols < w)
    z = np.full(rows.size, np.nan)
    mask = np.zeros(rows.size, dtype=int)
    z[inside] = surface.z[rows[inside], cols[inside]]
    mask[inside] = surface.mask[rows[inside], cols[inside]]
    known = np.isfinite(z) & (mask > 0)
    uncovered = float(frac[~known].sum() * cell_area)
    changed = float(frac[known].sum() * cell_area)
    inferred = float(frac[known & (mask == 2)].sum() * cell_area)
    if uncovered > 1e-9:
        return VolumeResult(
            None, None, None, None, None, None, changed, inferred, uncovered,
            reason=f"{uncovered:.2f} m2 of the terrace is outside the DEM or has no data",
        )  # fmt: skip
    dz = z - terrace.level_m
    sig = surface.sigmas
    length = max(surface.cell, CORR_LENGTH_M)
    roof = mask == 2
    sys_cell = np.where(roof, sig.systematic_inferred, sig.systematic_measured)

    def volumes(d: np.ndarray) -> tuple[float, float]:
        c = float((frac * np.where(d > 0, d, 0.0)).sum() * cell_area)
        f = float((-frac * np.where(d < 0, d, 0.0)).sum() * cell_area)
        return c, f

    cut, fill = volumes(dz)
    # Systematic part: the whole surface may sit higher or lower by 2 sigma_sys, which is the
    # same as moving the level the other way. Computing the volumes at the shifted levels keeps
    # the band right where the level crosses the ground (a linear model gives 0 there).
    cut_up, fill_down = volumes(dz + 2 * sys_cell)  # existing surface higher
    cut_down, fill_up = volumes(dz - 2 * sys_cell)  # existing surface lower

    def random_sigma(selected: np.ndarray) -> float:
        """1 sigma of the independent random parts over the cells of one quantity."""
        a_open = float(frac[selected & ~roof].sum() * cell_area)
        a_roof = float(frac[selected & roof].sum() * cell_area)
        # correlated over L: sigma_r * L * sqrt(A) for A >= L^2, and sigma_r * A below that
        open_term = sig.random * math.sqrt(a_open * min(a_open, length**2))
        return math.hypot(open_term, sig.random_under_roofs * a_roof)

    def band(
        v: float, up: float, down: float, selected: np.ndarray
    ) -> tuple[float, tuple[float, float]]:
        r = random_sigma(selected)
        hi = math.hypot(up - v, 2 * r)
        lo = math.hypot(v - down, 2 * r)
        one_sigma = math.hypot(((up - v) + (v - down)) / 4.0, r)
        return one_sigma, (max(v - lo, 0.0), v + hi)

    sigma_cut, cut_range = band(cut, cut_up, cut_down, dz > 0)
    sigma_fill, fill_range = band(fill, fill_up, fill_down, dz < 0)
    return VolumeResult(
        cut, fill, sigma_cut, sigma_fill, cut_range, fill_range,
        changed, inferred, 0.0,
        cut_area=float(frac[dz > 0].sum() * cell_area),
        fill_area=float(frac[dz < 0].sum() * cell_area),
    )  # fmt: skip
