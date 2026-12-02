"""Grading stamps rasterised onto a height grid (Yard Designer spec 5, plan M3).

This is the authority. `viewer/src/yard/kernel/` mirrors it in TypeScript for the live preview;
both read the shared fixtures in `tests/fixtures/yard/grading/`.

Layout is the same on both sides: row-major, row 0 is the north edge, heights live at cell
centres, and a cell is inside a polygon when its centre is (crossing number). Coordinates are
local metres, float64, in the projected working CRS (EPSG:2955) relative to a pack origin.
Heights are in the vertical datum of the existing raster (CGVD2013 for HRDEM); this module
never converts datums, it only subtracts and replaces heights on one grid. `level_m` and the
existing raster must share that one reference (the caller converts explicitly or refuses).

Order of effect (spec 5.2): terraces set heights in document order, the last one wins.
Cells set by a `concept` stamp are labelled so and are excluded from every check.
"""

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

Role = Literal["designed", "concept"]
ROLE_INHERITED, ROLE_DESIGNED, ROLE_CONCEPT = 0, 1, 2
Point = tuple[float, float]


@dataclass(frozen=True)
class Grid:
    x0: float  # west edge
    y_top: float  # north edge
    cell: float
    nx: int
    ny: int

    def centres(self) -> tuple[np.ndarray, np.ndarray]:
        """x and y of every cell centre, each shaped (ny, nx)."""
        xs = self.x0 + (np.arange(self.nx) + 0.5) * self.cell
        ys = self.y_top - (np.arange(self.ny) + 0.5) * self.cell
        return np.meshgrid(xs, ys)


@dataclass(frozen=True)
class TerraceSpec:
    id: str
    ring: list[Point]
    level_m: float
    role: Role = "designed"


@dataclass(frozen=True)
class Rasterized:
    design: np.ndarray  # float64 (ny, nx): the designed surface
    role: np.ndarray  # uint8: 0 inherited, 1 designed, 2 concept
    owner: np.ndarray  # int32: index of the stamp that set the cell, or -1


def points_in_ring(x: np.ndarray, y: np.ndarray, ring: list[Point]) -> np.ndarray:
    """Crossing-number test. Same arithmetic and order as `pointInRing` in the viewer."""
    inside = np.zeros(x.shape, dtype=bool)
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if yi != yj:
            crosses = (yi > y) != (yj > y)
            xcross = ((xj - xi) * (y - yi)) / (yj - yi) + xi
            inside ^= crosses & (x < xcross)
        j = i
    return inside


def rasterize_stamps(existing: np.ndarray, grid: Grid, specs: list[TerraceSpec]) -> Rasterized:
    """Apply terrace stamps to `existing`. Cells outside every pad keep their existing height."""
    if existing.shape != (grid.ny, grid.nx):
        raise ValueError(f"existing is {existing.shape}, grid is {(grid.ny, grid.nx)}")
    for spec in specs:
        if len(spec.ring) < 3 or not math.isfinite(spec.level_m):
            raise ValueError(f"stamp {spec.id} needs a ring of 3+ points and a finite level_m")
    design = np.array(existing, dtype=np.float64, copy=True)
    role = np.zeros(existing.shape, dtype=np.uint8)
    owner = np.full(existing.shape, -1, dtype=np.int32)
    x, y = grid.centres()
    # concept goes last (spec 5.2): it overwrites designed cells under it and relabels them
    # `concept`, so those cells never reach a check. Within a role, document order, last wins.
    order = sorted(range(len(specs)), key=lambda i: specs[i].role == "concept")
    for index in order:
        spec = specs[index]
        pad = points_in_ring(x, y, spec.ring)
        design[pad] = spec.level_m
        role[pad] = ROLE_CONCEPT if spec.role == "concept" else ROLE_DESIGNED
        owner[pad] = index
    return Rasterized(design=design, role=role, owner=owner)
