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
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

from slopepack.options import Terrace, Wall
from slopepack.terrain import sample_bilinear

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


# --- walls ---------------------------------------------------------------------------------

WALL_STEP_M = 0.25
SIDE_OFFSET_M = 0.25
HEIGHT_ROUND_M = 0.001  # heights are rounded to a millimetre before any comparison


def _mm(v: float) -> float:
    return round(v / HEIGHT_ROUND_M) * HEIGHT_ROUND_M


@dataclass
class WallResult:
    samples: list[tuple[float, float | None, float | None]]  # (chainage, height, sigma)
    length: float
    max_height: float | None
    sigma_at_max: float | None
    at_chainage: float | None
    permit: bool | None
    reason: str | None


def _inside(geoms: list[Terrace], keep: BaseGeometry | None, p: Point) -> Terrace | None:
    if keep is not None and keep.covers(p):
        return None
    for t in geoms:
        if t.geometry.covers(p):
            return t
    return None


def _existing(surface: Surface, x: float, y: float) -> tuple[float, float] | None:
    """(height, total sigma) of the existing ground at a point, or None if there is no data."""
    z = sample_bilinear(surface.z, surface.transform, x, y)
    if not math.isfinite(z):
        return None
    fc, fr = (~surface.transform) @ (x, y)
    r, c = int(math.floor(fr)), int(math.floor(fc))
    cls = (
        int(surface.mask[r, c])
        if 0 <= r < surface.mask.shape[0] and 0 <= c < surface.mask.shape[1]
        else 0
    )
    if cls == 0:
        return None
    return z, (surface.sigmas.inferred if cls == 2 else surface.sigmas.measured)


def _decide(
    h_sig: list[tuple[float, float]], unknown: int, threshold: float
) -> tuple[bool | None, str | None]:
    """Permit answer from (height, sigma) pairs: True beyond 2 sigma above, False only when every
    sample is known and beyond 2 sigma below, else None with the reason."""
    eps = 1e-9
    if any(h - 2 * s >= threshold - eps for h, s in h_sig):
        return True, None
    if unknown == 0 and h_sig and all(h + 2 * s < threshold - eps for h, s in h_sig):
        return False, None
    if unknown:
        return None, f"no data under {unknown} sample(s) of the wall"
    return None, f"the height is within 2 sigma of the {threshold:g} m threshold"


def wall_heights(
    surface: Surface,
    wall: Wall,
    option_terraces: list[Terrace],
    keep: BaseGeometry | None,
    permit_height_m: float,
    step: float = WALL_STEP_M,
    offset: float = SIDE_OFFSET_M,
) -> WallResult:
    """Height of a wall = the step between the two sides, sampled every ``step`` metres.

    A side inside a terrace of this option (and outside keep areas) has that terrace's level;
    any other side is the existing ground, taken on the wall line itself so a sloping untouched
    side is not biased by the offset. Heights are rounded to a millimetre.
    """
    g = wall.geometry
    length = float(g.length)
    n = max(1, math.ceil(length / step - 1e-9))
    chain = [min(k * step, length) for k in range(n)] + [length]
    samples: list[tuple[float, float | None, float | None]] = []
    for s in chain:
        a, b = g.interpolate(max(s - 0.01, 0.0)), g.interpolate(min(s + 0.01, length))
        tx, ty = b.x - a.x, b.y - a.y
        norm = math.hypot(tx, ty)
        nx, ny = -ty / norm, tx / norm
        p = g.interpolate(s)
        sides = [
            _inside(option_terraces, keep, Point(p.x + sgn * offset * nx, p.y + sgn * offset * ny))
            for sgn in (1, -1)
        ]
        existing = _existing(surface, p.x, p.y)
        heights: list[float] = []
        ok = True
        for t in sides:
            if t is not None:
                heights.append(t.level_m)
            elif existing is None:
                ok = False
            else:
                heights.append(existing[0])
        if not ok:
            samples.append((s, None, None))
            continue
        designed = sum(t is not None for t in sides)
        sigma = 0.0 if designed != 1 else existing[1]  # type: ignore[index]
        samples.append((s, _mm(abs(heights[0] - heights[1])), sigma))
    known = [(h, sg) for _, h, sg in samples if h is not None and sg is not None]
    unknown = len(samples) - len(known)
    if not known:
        return WallResult(
            samples,
            length,
            None,
            None,
            None,
            None,
            f"no data under {unknown} sample(s) of the wall",
        )
    top = max(range(len(samples)), key=lambda i: (samples[i][1] is not None, samples[i][1] or -1.0))
    permit, reason = _decide(known, unknown, permit_height_m)
    return WallResult(
        samples, length, samples[top][1], samples[top][2], samples[top][0], permit, reason
    )


@dataclass
class CombinedWall:
    permit: bool | None
    combined_height: float | None
    combined_with: list[str]
    reason: str | None


def combine_walls(
    walls: list[Wall],
    results: list[WallResult],
    combine_within_m: float,
    permit_height_m: float,
) -> list[CombinedWall]:
    """Walls of one option whose nearest points are within ``combine_within_m`` count together:
    their maximum heights add (conservative), and a group at or above the permit height flags
    every member."""
    n = len(walls)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            if (
                walls[i].option == walls[j].option
                and walls[i].geometry.distance(walls[j].geometry) <= combine_within_m + 1e-9
            ):
                parent[find(i)] = find(j)
    out: list[CombinedWall] = []
    for i, r in enumerate(results):
        group = [k for k in range(n) if find(k) == find(i)]
        others = [walls[k].id for k in group if k != i]
        if len(group) == 1:
            out.append(CombinedWall(r.permit, r.max_height, [], r.reason))
            continue
        if any(results[k].max_height is None for k in group):
            out.append(
                CombinedWall(
                    r.permit if r.permit else None, None, others, "a combined wall has no data"
                )
            )
            continue
        h = _mm(sum(results[k].max_height for k in group))  # type: ignore[misc]
        sg = math.sqrt(sum((results[k].sigma_at_max or 0.0) ** 2 for k in group))
        gp, greason = _decide([(h, sg)], 0, permit_height_m)
        if r.permit is True or gp is True:
            permit: bool | None = True
        elif r.permit is False and gp is False:
            permit = False
        else:
            permit = None
        out.append(
            CombinedWall(permit, h, others, None if permit is not None else greason or r.reason)
        )
    return out


# --- takeoff -------------------------------------------------------------------------------


@dataclass(frozen=True)
class TakeoffRulesIn:
    block_course_m: float
    base_depth_m: float
    base_width_m: float
    drain_zone_m: float


@dataclass
class TakeoffResult:
    block_courses: int | None
    block_courses_range: tuple[int, int] | None
    base_gravel_m3: float
    backfill_m3: float | None
    backfill_range: tuple[float, float] | None


def _courses(height: float, course: float) -> int:
    return max(0, math.ceil(height / course - 1e-9))


def takeoff(wall: Wall, r: WallResult, rules: TakeoffRulesIn) -> TakeoffResult:
    """Quantities for one wall: block courses (whole courses, rounded up), base gravel and the
    drainage backfill behind it. Ranges use height -/+ 2 sigma."""
    gravel = r.length * rules.base_width_m * rules.base_depth_m
    if r.max_height is None or any(h is None for _, h, _ in r.samples):
        return TakeoffResult(None, None, gravel, None, None)
    sg = r.sigma_at_max or 0.0
    courses = _courses(r.max_height, rules.block_course_m)
    rng = (
        _courses(r.max_height - 2 * sg, rules.block_course_m),
        _courses(r.max_height + 2 * sg, rules.block_course_m),
    )

    def backfill(sign: int) -> float:
        total = 0.0
        for (s0, h0, g0), (s1, h1, g1) in zip(r.samples, r.samples[1:], strict=False):
            a = max((h0 or 0.0) + sign * 2 * (g0 or 0.0), 0.0)
            b = max((h1 or 0.0) + sign * 2 * (g1 or 0.0), 0.0)
            total += (a + b) / 2.0 * (s1 - s0)
        return total * rules.drain_zone_m

    return TakeoffResult(courses, rng, gravel, backfill(0), (backfill(-1), backfill(1)))
