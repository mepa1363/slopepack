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
    """Vertical sigmas by cell class. ``random_*`` is the cell-to-cell part (None if unknown)."""

    measured: float
    random_measured: float | None
    inferred: float
    random_inferred: float | None

    @property
    def systematic(self) -> float:
        """Shared offset of measured cells: sqrt(sigma^2 - random^2), or all of sigma."""
        r = self.random_measured
        return self.measured if r is None else math.sqrt(max(self.measured**2 - r**2, 0.0))

    @property
    def random(self) -> float:
        return self.random_measured or 0.0

    @property
    def random_under_roofs(self) -> float:
        return self.random_inferred if self.random_inferred is not None else self.inferred


@dataclass
class Surface:
    z: np.ndarray  # existing heights, NaN where unknown; row 0 is north
    mask: np.ndarray  # 0 outside the DEM, 1 measured, 2 inferred (under a roofline)
    transform: Affine
    sigmas: Sigmas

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
    touched = shapely.intersects(cells, geom)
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
    is_cut, is_fill = dz > 0, dz < 0
    cut = float((frac * np.where(is_cut, dz, 0.0)).sum() * cell_area)
    fill = float((-frac * np.where(is_fill, dz, 0.0)).sum() * cell_area)
    s = surface.sigmas
    length = max(surface.cell, CORR_LENGTH_M)

    def sigma(selected: np.ndarray) -> tuple[float, float]:
        total = float(frac[selected].sum() * cell_area)
        under_roofs = float(frac[selected & (mask == 2)].sum() * cell_area)
        in_open = total - under_roofs
        sig = (
            s.systematic * total
            + s.random * length * math.sqrt(max(in_open, 0.0))
            + s.random_under_roofs * under_roofs
        )
        return sig, total

    sig_cut, a_cut = sigma(is_cut)
    sig_fill, a_fill = sigma(is_fill)

    def band(v: float, sg: float) -> tuple[float, float]:
        return (max(v - 2 * sg, 0.0), v + 2 * sg)

    return VolumeResult(
        cut, fill, sig_cut, sig_fill, band(cut, sig_cut), band(fill, sig_fill),
        changed, inferred, 0.0, cut_area=a_cut, fill_area=a_fill,
    )  # fmt: skip
