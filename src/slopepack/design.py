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
from shapely.geometry.polygon import orient

from slopepack.options import Keep, Terrace, Wall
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
    rows, cols, frac = _coverage(surface, geom)
    return volume_result(surface, rows, cols, frac, terrace.level_m, "the terrace")


def volume_result(
    surface: Surface,
    rows: np.ndarray,
    cols: np.ndarray,
    frac: np.ndarray,
    level: "float | np.ndarray",
    label: str,
) -> VolumeResult:
    """Cut and fill over the listed cells (each weighted by `frac`) against a design height that
    is one level or one height per cell, with the 2-sigma ranges of `cut_fill`."""
    cell_area = surface.cell**2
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
            reason=f"{uncovered:.2f} m2 of {label} is outside the DEM or has no data",
        )  # fmt: skip
    dz = z - level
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
PARALLEL_COS = math.cos(math.radians(30.0))  # walls within 30 degrees of parallel can stack
MIN_STACK_OVERLAP_M = 0.25


def _mm(v: float) -> float:
    """Round to a millimetre (nearest float, so 0.071 stays 0.071 in checks.json)."""
    return round(v, 3)


@dataclass
class WallResult:
    samples: list[tuple[float, float | None, float | None]]  # (chainage, height, sigma)
    length: float
    max_height: float | None  # highest known sample
    sigma_at_max: float | None
    at_chainage: float | None
    permit: bool | None
    reason: str | None
    lower: float | None = None  # max over known samples of height - 2 sigma
    upper: float | None = None  # max over known samples of height + 2 sigma
    unknown: int = 0  # samples with no data


def _covering(geoms: list[Terrace], keep: BaseGeometry | None, p: Point) -> list[Terrace]:
    if keep is not None and keep.covers(p):
        return []
    return [t for t in geoms if t.geometry.covers(p)]


def _existing(surface: Surface, x: float, y: float) -> tuple[float, float] | None:
    """(height, sigma) of the existing ground at a point, or None if there is no data. The sigma
    is the largest of the four cells the bilinear sample blends, so ground next to a building
    does not borrow the smaller measured sigma."""
    z = sample_bilinear(surface.z, surface.transform, x, y)
    if not math.isfinite(z):
        return None
    fc, fr = (~surface.transform) @ (x, y)
    c0, r0 = math.floor(fc - 0.5), math.floor(fr - 0.5)
    block = surface.mask[r0 : r0 + 2, c0 : c0 + 2]
    if block.shape != (2, 2) or (block == 0).any():
        return None
    sig = surface.sigmas
    return z, (sig.inferred if (block == 2).any() else sig.measured)


def _decide_bounds(
    lower: float | None, upper: float | None, unknown: int, threshold: float
) -> tuple[bool | None, str | None]:
    """Permit answer from the bounds of the height: True when even the lower bound reaches the
    threshold, False only when every sample is known and the upper bound is below it, else None."""
    eps = 1e-9
    if lower is not None and lower >= threshold - eps:
        return True, None
    if unknown == 0 and upper is not None and upper < threshold - eps:
        return False, None
    if unknown:
        return None, f"no data under {unknown} sample(s) of the wall"
    return None, f"the height is within 2 sigma of the {threshold:g} m threshold"


def wall_side_levels(
    surface: Surface,
    wall: Wall,
    option_terraces: list[Terrace],
    keep: BaseGeometry | None,
    chainage: float,
    offset: float = SIDE_OFFSET_M,
) -> tuple[float, float, float] | None:
    """Select the absolute left and right levels and sigma used by the wall check."""
    g = wall.geometry
    a = g.interpolate(max(chainage - 0.01, 0.0))
    b = g.interpolate(min(chainage + 0.01, g.length))
    tx, ty = b.x - a.x, b.y - a.y
    norm = math.hypot(tx, ty)
    if norm < 1e-9:
        return None
    nx, ny = -ty / norm, tx / norm
    p = g.interpolate(chainage)
    cand = [
        _covering(option_terraces, keep, Point(p.x + k * offset * nx, p.y + k * offset * ny))
        for k in (1, -1)
    ]
    existing = _existing(surface, p.x, p.y)
    options = [
        [(t.level_m, True) for t in side] or [(existing[0], False) if existing else None]
        for side in cand
    ]
    best = None
    highest_upper = -math.inf
    for left in options[0]:
        for right in options[1]:
            if left is None or right is None:
                continue
            sigma = existing[1] if left[1] != right[1] and existing else 0.0
            upper = _mm(abs(left[0] - right[0])) + 2 * sigma
            if upper > highest_upper:
                best = left[0], right[0], sigma
                highest_upper = upper
    return best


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
    side is not biased by the offset. Where several terraces cover a side point (a shared edge),
    the pairing with the larger step is used: the conservative choice. Heights are rounded to a
    millimetre. A wall with no data on some samples reports the highest known height and says so.
    """
    g = wall.geometry
    length = float(g.length)
    n = max(1, math.ceil(length / step - 1e-9))
    chain = [min(k * step, length) for k in range(n)] + [length]
    samples: list[tuple[float, float | None, float | None]] = []
    for s in chain:
        profile = wall_side_levels(surface, wall, option_terraces, keep, s, offset)
        if profile is None:
            samples.append((s, None, None))
        else:
            left, right, sigma = profile
            samples.append((s, _mm(abs(left - right)), sigma))
    known = [(h, sg) for _, h, sg in samples if h is not None and sg is not None]
    unknown = len(samples) - len(known)
    if not known:
        return WallResult(
            samples, length, None, None, None, None,
            f"no data under {unknown} sample(s) of the wall", None, None, unknown,
        )  # fmt: skip
    lower = max(h - 2 * sg for h, sg in known)
    upper = max(h + 2 * sg for h, sg in known)
    top = max(range(len(samples)), key=lambda i: (samples[i][1] is not None, samples[i][1] or -1.0))
    permit, reason = _decide_bounds(lower, upper, unknown, permit_height_m)
    if reason is None:
        shown = "yes" if permit else "no"
        reason = f"retains {samples[top][1]:.3f} m; threshold {permit_height_m:g} m ({shown})"
        if unknown:
            reason += f"; {unknown} sample(s) have no data"
    return WallResult(
        samples, length, samples[top][1], samples[top][2], samples[top][0], permit, reason,
        lower, upper, unknown,
    )  # fmt: skip


@dataclass
class CombinedWall:
    permit: bool | None
    combined_height: float | None
    combined_with: list[str]
    reason: str | None


def _stacked(a: Wall, b: Wall) -> bool:
    """True if wall b stands behind wall a, as in terraces: roughly parallel and overlapping
    along their length. An L-shaped corner drawn as two features is not stacked."""

    def direction(w: Wall) -> tuple[float, float]:
        (x0, y0), (x1, y1) = w.geometry.coords[0][:2], w.geometry.coords[-1][:2]
        d = math.hypot(x1 - x0, y1 - y0) or 1.0
        return (x1 - x0) / d, (y1 - y0) / d

    da, db = direction(a), direction(b)
    if abs(da[0] * db[0] + da[1] * db[1]) < PARALLEL_COS:
        return False

    def span(w: Wall) -> tuple[float, float]:
        t = [p[0] * da[0] + p[1] * da[1] for p in w.geometry.coords]
        return min(t), max(t)

    (a0, a1), (b0, b1) = span(a), span(b)
    return min(a1, b1) - max(a0, b0) >= MIN_STACK_OVERLAP_M


def combine_walls(
    walls: list[Wall],
    results: list[WallResult],
    combine_within_m: float,
    permit_height_m: float,
) -> list[CombinedWall]:
    """Stacked walls of one option within ``combine_within_m`` count together (ADR 0007).

    Their maximum heights add. The bounds add too (linear sums are safe whatever the signs of the
    shared systematic offset): the group is a permit if the sum of the lower bounds reaches the
    threshold, and not a permit only if every member is fully known and the sum of the upper
    bounds stays below it. Nearby walls that are not stacked (an L-shaped corner drawn as two
    features) are not combined.
    """
    n = len(walls)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            close = walls[i].geometry.distance(walls[j].geometry) <= combine_within_m + 1e-9
            if walls[i].option == walls[j].option and close and _stacked(walls[i], walls[j]):
                parent[find(i)] = find(j)
    out: list[CombinedWall] = []
    for i, r in enumerate(results):
        group = [k for k in range(n) if find(k) == find(i)]
        others = [walls[k].id for k in group if k != i]
        if len(group) == 1:
            out.append(CombinedWall(r.permit, r.max_height, [], r.reason))
            continue
        members = [results[k] for k in group]
        if any(m.lower is None for m in members):
            own = True if r.permit is True else None
            out.append(CombinedWall(own, None, others, "a combined wall has no data"))
            continue
        h = _mm(sum(m.max_height for m in members))  # type: ignore[misc]
        lower = sum(m.lower for m in members)  # type: ignore[misc]
        upper = sum(m.upper for m in members)  # type: ignore[misc]
        unknown = sum(m.unknown for m in members)
        gp, greason = _decide_bounds(lower, upper, unknown, permit_height_m)
        if r.permit is True or gp is True:
            permit: bool | None = True
        elif r.permit is False and gp is False:
            permit = False
        else:
            permit = None
        why = (
            f"combined with {', '.join(others)}: retains {h:.3f} m; threshold {permit_height_m:g} m"
        )
        out.append(
            CombinedWall(permit, h, others, why if permit is not None else greason or r.reason)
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


def takeoff(r: WallResult, rules: TakeoffRulesIn) -> TakeoffResult:
    """Quantities for one wall: block courses (whole courses, rounded up from the highest point;
    no buried course is assumed), base gravel and the drainage backfill behind it. Ranges use the
    height bounds (height -/+ 2 sigma)."""
    gravel = r.length * rules.base_width_m * rules.base_depth_m
    if r.max_height is None or r.unknown:
        return TakeoffResult(None, None, gravel, None, None)
    courses = _courses(r.max_height, rules.block_course_m)
    low = _courses(r.lower if r.lower is not None else r.max_height, rules.block_course_m)
    high = _courses(r.upper if r.upper is not None else r.max_height, rules.block_course_m)

    def backfill(sign: int) -> float:
        total = 0.0
        for (s0, h0, g0), (s1, h1, g1) in zip(r.samples, r.samples[1:], strict=False):
            a = max((h0 or 0.0) + sign * 2 * (g0 or 0.0), 0.0)
            b = max((h1 or 0.0) + sign * 2 * (g1 or 0.0), 0.0)
            total += (a + b) / 2.0 * (s1 - s0)
        return total * rules.drain_zone_m

    return TakeoffResult(courses, (low, high), gravel, backfill(0), (backfill(-1), backfill(1)))


# --- drainage ------------------------------------------------------------------------------

TRANSECT_STEP_M = 0.25
MAX_SHIFT_M = 3.0  # how far from the foundation line to look for the first usable ground


@dataclass(frozen=True)
class DrainageRulesIn:
    zone_m: float
    min_slope_pct: float
    foundation_offset_m: float | None  # roofline to foundation; None = unknown
    placeholder: bool  # True if zone, slope or offset is a placeholder: never a pass or fail


@dataclass
class DrainageResult:
    status: str  # pass | fail | unknown
    reason: str | None
    indicative: str | None
    transects: int
    failing: int
    unknown_count: int
    min_fall_pct: float | None
    min_fall_sigma: float | None
    blocked: int = 0  # transects that run into a building and are not counted
    max_shift_m: float = 0.0  # furthest the start was moved out past the eaves
    min_fall_existing_only: bool = False  # the lowest fall used existing ground at both ends


def _ground(surface: Surface, x: float, y: float) -> tuple[float, float, bool] | None:
    """(height, sigma, on inferred ground) of the existing surface, or None if no data."""
    ex = _existing(surface, x, y)
    if ex is None:
        return None
    fc, fr = (~surface.transform) @ (x, y)
    c0, r0 = math.floor(fc - 0.5), math.floor(fr - 0.5)
    inferred = bool((surface.mask[r0 : r0 + 2, c0 : c0 + 2] == 2).any())
    return ex[0], ex[1], inferred


def _end(
    surface: Surface, terraces: list[Terrace], keep: list[Keep], x: float, y: float
) -> tuple[float, float, str] | str:
    """(height, sigma, kind) at a point, or the reason it cannot be used. kind is 'designed' or
    'existing'."""
    p = Point(x, y)
    for k in keep:
        if k.geometry.covers(p) and k.kind == "deck":
            return "a deck covers the point"
    if not any(k.geometry.covers(p) for k in keep):
        for t in terraces:
            if t.geometry.covers(p):
                return (t.level_m, 0.0, "designed")
    g = _ground(surface, x, y)
    if g is None:
        return "no DEM data"
    if g[2]:
        return "ground is inferred (under a roofline)"
    return (g[0], g[1], "existing")


def drainage(
    surface: Surface,
    footprints: list[BaseGeometry],
    terraces: list[Terrace],
    keep: list[Keep],
    rules: DrainageRulesIn,
) -> DrainageResult:
    """Does the ground fall away from the foundation at least ``min_slope_pct`` over ``zone_m``?

    Transects start every 0.25 m along the foundation line and run straight out. The roofline
    band is inferred ground, so each transect starts at the first usable (measured or designed)
    point outside it, up to 3 m out, and covers ``zone_m`` from there (ADR 0007). The fall uses the
    design surface at both ends, and any rise along the way (a berm or raised bed) is a fail.
    Each transect passes or fails only beyond 2 sigma, else it is unknown. A transect that runs
    into a building is not counted (``blocked``). Ends under a deck or off the DEM are unknown.
    Placeholder thresholds or an unknown foundation offset never give pass or fail: the answer is
    unknown and what the numbers would say is kept as ``indicative``.
    """
    offset = rules.foundation_offset_m or 0.0
    zone, minimum = rules.zone_m, rules.min_slope_pct
    n_zone = max(1, round(zone / TRANSECT_STEP_M))
    n_far = round(MAX_SHIFT_M / TRANSECT_STEP_M) + n_zone
    sig = surface.sigmas
    counts = {"pass": 0, "fail": 0, "unknown": 0}
    reasons: dict[str, int] = {}
    min_fall: tuple[float, float, bool] | None = None
    blocked, max_shift = 0, 0.0
    all_fp = [g for fp in footprints for g in (list(fp.geoms) if hasattr(fp, "geoms") else [fp])]

    def note(kind: str, why: str) -> None:
        counts[kind] += 1
        reasons[why] = reasons.get(why, 0) + 1

    for poly in all_fp:
        shrunk = poly.buffer(-offset) if offset > 0 else poly
        for part in list(shrunk.geoms) if hasattr(shrunk, "geoms") else [shrunk]:
            if part.is_empty:
                continue
            coords = list(orient(part, 1.0).exterior.coords)  # counter-clockwise: outside = right
            for (x0, y0), (x1, y1) in zip(coords, coords[1:], strict=False):
                seg = math.hypot(x1 - x0, y1 - y0)
                if seg < 1e-9:
                    continue
                ux, uy = (x1 - x0) / seg, (y1 - y0) / seg
                nx, ny = uy, -ux
                stops = (
                    [TRANSECT_STEP_M * k for k in range(1, math.ceil(seg / TRANSECT_STEP_M))]
                    if seg > 2 * TRANSECT_STEP_M
                    else [seg / 2]
                )
                for d0 in stops:
                    px, py = x0 + ux * d0, y0 + uy * d0
                    pts = [
                        (px + nx * TRANSECT_STEP_M * k, py + ny * TRANSECT_STEP_M * k)
                        for k in range(n_far + 1)
                    ]
                    prof = [_end(surface, terraces, keep, x, y) for x, y in pts]
                    in_building = [any(g.covers(Point(x, y)) for g in all_fp) for x, y in pts]
                    start = next(
                        (
                            k
                            for k in range(n_far - n_zone + 1)
                            if not in_building[k] and not isinstance(prof[k], str)
                        ),
                        None,
                    )
                    if start is None:
                        first = next((r for r in prof if isinstance(r, str)), "no usable ground")
                        note("unknown", f"no usable ground within {MAX_SHIFT_M:g} m ({first})")
                        continue
                    end = start + n_zone
                    seg_idx = range(start, end + 1)
                    if any(in_building[k] for k in seg_idx):
                        blocked += 1
                        continue
                    bad = next((prof[k] for k in seg_idx if isinstance(prof[k], str)), None)
                    if bad is not None:
                        note("unknown", bad)  # type: ignore[arg-type]
                        continue
                    a, b = prof[start], prof[end]
                    max_shift = max(max_shift, start * TRANSECT_STEP_M)
                    fall = 100.0 * (a[0] - b[0]) / zone  # type: ignore[index]
                    both_existing = a[2] == "existing" and b[2] == "existing"  # type: ignore[index]
                    sd = (
                        math.sqrt(2.0) * (sig.random_measured or sig.measured)
                        if both_existing
                        else max(a[1], b[1])  # type: ignore[index]
                    )
                    sigma = 100.0 * sd / zone
                    # a rise away from the house inside the zone ponds water against it
                    tol = 2.0 * sd
                    heights = [prof[k][0] for k in seg_idx]  # type: ignore[index]
                    ponds = any(h2 - h1 > tol for h1, h2 in zip(heights, heights[1:], strict=False))
                    if min_fall is None or fall < min_fall[0]:
                        min_fall = (fall, sigma, both_existing)
                    if ponds:
                        note("fail", "the ground rises away from the house inside the zone")
                    elif fall + 2 * sigma < minimum:
                        counts["fail"] += 1
                    elif fall - 2 * sigma >= minimum:
                        counts["pass"] += 1
                    else:
                        note("unknown", f"the fall is within 2 sigma of the {minimum:g} % minimum")
    total = sum(counts.values())
    if total == 0:
        computed = "unknown"
        why_text: str | None = (
            "every transect runs into a building" if blocked else "no foundation line to check"
        )
    elif counts["fail"]:
        computed, why_text = "fail", None
    elif counts["unknown"]:
        top = max(reasons, key=lambda k: reasons[k])
        computed, why_text = "unknown", f"{counts['unknown']} transect(s) unknown, mostly: {top}"
    else:
        computed, why_text = "pass", None
    status, reason, indicative = computed, why_text, None
    if rules.placeholder:
        status, indicative = "unknown", computed
        reason = "the drainage zone, minimum slope or foundation offset is a placeholder"
    elif rules.foundation_offset_m is None:
        status, indicative = "unknown", computed
        reason = "foundation offset unknown: footprints are rooflines, not foundations (ADR 0001)"
    return DrainageResult(
        status, reason, indicative, total, counts["fail"], counts["unknown"],
        None if min_fall is None else min_fall[0],
        None if min_fall is None else min_fall[1],
        blocked, max_shift, False if min_fall is None else min_fall[2],
    )  # fmt: skip


def design_height_at(
    surface: Surface,
    option_terraces: list[Terrace],
    keep: BaseGeometry | None,
    x: float,
    y: float,
) -> float:
    """Height of the design surface at a point: a terrace level inside a terrace (and outside keep
    areas), else the existing ground (NaN where there is no data). The viewer mirrors this rule."""
    p = Point(x, y)
    if keep is None or not keep.covers(p):
        for t in option_terraces:
            if t.geometry.covers(p):
                return t.level_m
    return sample_bilinear(surface.z, surface.transform, x, y)
