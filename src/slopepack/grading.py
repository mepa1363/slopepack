"""Grading stamps rasterised onto a height grid (Yard Designer spec 5, plan M3).

This is the authority. `viewer/src/yard/kernel/` mirrors it in TypeScript for the live preview;
both read the shared fixtures in `tests/fixtures/yard/grading/`.

Layout is the same on both sides: row-major, row 0 is the north edge, heights live at cell
centres, and a cell is inside a polygon when its centre is (crossing number). Coordinates are
local metres, float64, in the projected working CRS (EPSG:2955) relative to a pack origin.
Heights are in the vertical datum of the existing raster (CGVD2013 for HRDEM); this module
never converts datums, it only subtracts and replaces heights on one grid. `level_m` and the
existing raster must share that one reference (the caller converts explicitly or refuses).

Batter edges daylight at `batter_ratio` H:V to the existing ground (spec 5.1); wall edges do not.
Order of effect (spec 5.2): terraces set heights in document order, the last one wins.
Cells set by a `concept` stamp are labelled so and are excluded from every check.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from affine import Affine
from shapely.geometry import LineString, Polygon

from slopepack.design import Surface, VolumeResult, WallResult, volume_result, wall_heights
from slopepack.options import Terrace, Wall
from slopepack.rules_model import RuleValue
from slopepack.terrain import sample_bilinear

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

    @property
    def transform(self) -> Affine:
        return Affine(self.cell, 0.0, self.x0, 0.0, -self.cell, self.y_top)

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
    # one letter per ring edge (ring[i] -> ring[i+1], closed): "w" retaining wall, "b" batter.
    # None means every edge is a wall.
    edges: str | None = None
    batter_ratio: float = 3.0  # H:V, horizontal metres per vertical metre


@dataclass(frozen=True)
class PathSpec:
    """A path ribbon along a centreline. Draped by default (heights untouched); with `regrade`
    every ribbon cell takes the height of the design so far (earlier stamps included) at its foot
    on the centreline, so the cross slope is 0 up to the grid resolution."""

    id: str
    line: list[Point]
    width_m: float
    max_cross_slope_pct: float = 2.0  # the stamp's own target, not a City rule
    max_long_slope_pct: float | None = None
    regrade: bool = False
    role: Role = "designed"


@dataclass(frozen=True)
class BermSpec:
    """A berm (height_m > 0) or swale (height_m < 0) along a centreline: a cosine profile that
    is `height_m` on the line and 0 at `width_m / 2` from it, added to the ground below."""

    id: str
    line: list[Point]
    height_m: float
    width_m: float
    role: Role = "designed"


def _shifted_line(geometry: Any, origin: Point) -> list[Point]:
    ox, oy = origin
    return [(x - ox, y - oy) for x, y in geometry.coords]


def specs_from_stamps(
    stamps: Sequence[Any], option: str, origin: Point = (0.0, 0.0)
) -> list[TerraceSpec | PathSpec | BermSpec]:
    """The specs of one option's stored stamps, in document order (terrace pads, paths and berms,
    then the concept-brush strokes, which apply last). Each item has `id`, `kind`, `option`,
    `geometry` (a shapely geometry) and `params` ({name: {value, source}}): `options.StampItem`.
    Coordinates are shifted by `origin`. Stored params are used as they are; nothing is defaulted
    here (defaults are written into the stamp when the op is applied). Steps are returned and
    are not rasterised: the rise is read from the finished design."""
    ox, oy = origin
    out: list[TerraceSpec | PathSpec | BermSpec] = []
    for item in stamps:
        if item.option != option:
            continue
        p = {name: entry["value"] for name, entry in item.params.items()}
        if item.kind == "terrace":
            ring = [(x - ox, y - oy) for x, y in list(item.geometry.exterior.coords)[:-1]]
            out.append(
                TerraceSpec(item.id, ring, float(p["level_m"]), "designed", p["edges"],
                            float(p["batter_ratio"]))
            )  # fmt: skip
        elif item.kind == "path":
            out.append(
                PathSpec(
                    item.id,
                    _shifted_line(item.geometry, origin),
                    float(p["width_m"]),
                    float(p["max_cross_slope_pct"]),
                    None if "max_long_slope_pct" not in p else float(p["max_long_slope_pct"]),
                    bool(p["regrade"]),
                    "designed",
                )
            )
        elif item.kind == "berm":
            out.append(
                BermSpec(
                    item.id,
                    _shifted_line(item.geometry, origin),
                    float(p["height_m"]),
                    float(p["width_m"]),
                    "designed",
                )
            )
        elif item.kind == "steps":
            line = [(x - ox, y - oy) for x, y in item.geometry.coords]
            out.append(
                StepsSpec(
                    item.id, line, float(p["max_riser_m"]), float(p["tread_m"]),
                    float(p["width_m"]) if "width_m" in p else 1.0,
                    int(p["landing_every_n"]) if "landing_every_n" in p else 0,
                )
            )  # fmt: skip
        elif item.kind == "concept_brush":
            sign = 1.0 if p["mode"] == "raise" else -1.0
            out.append(
                BermSpec(item.id, _shifted_line(item.geometry, origin),
                         sign * float(p["strength_m"]), 2 * float(p["radius_m"]), "concept")
            )  # fmt: skip
    return out


def grid_of(transform: Affine, shape: tuple[int, int]) -> Grid:
    """The grid of a north-up raster with square cells; anything else is refused."""
    if transform.b != 0.0 or transform.d != 0.0 or transform.e >= 0 or transform.a != -transform.e:
        raise ValueError("stamps need a north-up raster with square cells")
    return Grid(transform.c, transform.f, transform.a, shape[1], shape[0])


def cosine_profile(dist: np.ndarray, half_width: float, height: float) -> np.ndarray:
    """height * (1 + cos(pi * d / half)) / 2 for d < half, else 0. Exact 0 at the edge."""
    inside = dist < half_width
    return np.where(
        inside,
        height * (1.0 + np.cos(np.pi * np.minimum(dist, half_width) / half_width)) / 2.0,
        0.0,
    )


@dataclass(frozen=True)
class Rasterized:
    design: np.ndarray  # float64 (ny, nx): the designed surface
    role: np.ndarray  # uint8: 0 inherited, 1 designed, 2 concept
    owner: (
        np.ndarray
    )  # int32: index of the stamp whose pad or ribbon set the cell, or -1 (batter, berm: -1)
    # per stamp: False when its batter ran to the grid border without reaching the ground (the
    # ground is steeper than the batter, or the grid is too small), so volumes are understated
    daylit: list[bool]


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


def _edge_letters(spec: TerraceSpec) -> str:
    edges = spec.edges if spec.edges is not None else "w" * len(spec.ring)
    if len(edges) != len(spec.ring) or set(edges) - {"w", "b"}:
        raise ValueError(f"edges {edges!r} do not describe the {len(spec.ring)} edges of {spec.id}")
    return edges


def _segment_distance(x: np.ndarray, y: np.ndarray, a: Point, b: Point) -> np.ndarray:
    """Distance from every point to segment a-b. Same arithmetic as `distToSegment`."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    len2 = dx * dx + dy * dy
    if len2 == 0:
        t = np.zeros(x.shape)
    else:
        t = np.clip(((x - a[0]) * dx + (y - a[1]) * dy) / len2, 0.0, 1.0)
    return np.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy))


def _batter(
    existing: np.ndarray, x: np.ndarray, y: np.ndarray, spec: TerraceSpec, pad: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Cells outside the pad whose nearest pad edge is a batter edge and where the slope daylights.

    Fill (ground below the level) rises to the pad at 1 V : ratio H, cut mirrors it. The design
    there is clipped to the existing ground, so the batter ends where it meets the ground.
    """
    edges = _edge_letters(spec)
    if "b" not in edges:
        return np.zeros(existing.shape, dtype=bool), existing
    if not (math.isfinite(spec.batter_ratio) and spec.batter_ratio > 0):
        raise ValueError(f"batter_ratio of {spec.id} must be a finite number above 0")
    n = len(spec.ring)
    dist = np.stack(
        [_segment_distance(x, y, spec.ring[i], spec.ring[(i + 1) % n]) for i in range(n)]
    )
    nearest = dist.min(axis=0)
    batter_d = np.min(
        np.where(np.array([c == "b" for c in edges])[:, None, None], dist, np.inf), axis=0
    )
    use = ~pad & (batter_d <= nearest + 1e-9)
    slope = batter_d / spec.batter_ratio
    fill = np.maximum(existing, spec.level_m - slope)
    cut = np.minimum(existing, spec.level_m + slope)
    shaped = np.where(existing <= spec.level_m, fill, cut)
    return use & np.isfinite(existing) & (shaped != existing), shaped


def _check_path(spec: PathSpec) -> None:
    if len(spec.line) < 2 or not (math.isfinite(spec.width_m) and spec.width_m > 0):
        raise ValueError(f"path {spec.id} needs 2+ points and a width above 0")


def _foot_and_distance(
    x: np.ndarray, y: np.ndarray, line: list[Point]
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Nearest point on the polyline for every cell: (foot x, foot y, distance)."""
    best = np.full(x.shape, np.inf)
    fx = np.zeros(x.shape)
    fy = np.zeros(x.shape)
    for a, b in zip(line[:-1], line[1:], strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        len2 = dx * dx + dy * dy
        t = (
            np.zeros(x.shape)
            if len2 == 0
            else np.clip(((x - a[0]) * dx + (y - a[1]) * dy) / len2, 0.0, 1.0)
        )
        px, py = a[0] + t * dx, a[1] + t * dy
        d = np.hypot(x - px, y - py)
        closer = d < best
        best = np.where(closer, d, best)
        fx = np.where(closer, px, fx)
        fy = np.where(closer, py, fy)
    return fx, fy, best


def _regrade_ribbon(
    ground: np.ndarray, grid: Grid, x: np.ndarray, y: np.ndarray, spec: PathSpec
) -> tuple[np.ndarray, np.ndarray]:
    fx, fy, dist = _foot_and_distance(x, y, spec.line)
    ribbon = dist <= spec.width_m / 2
    heights = np.full(ground.shape, np.nan)
    for r, c in zip(*np.nonzero(ribbon), strict=True):
        heights[r, c] = sample_bilinear(ground, grid.transform, fx[r, c], fy[r, c])
    ribbon &= np.isfinite(heights)  # no ground data under the foot: the cell stays inherited
    return ribbon, heights


def rasterize_stamps(
    existing: np.ndarray, grid: Grid, specs: list[TerraceSpec | PathSpec | BermSpec]
) -> Rasterized:
    """Apply stamps to `existing`: terraces and paths in order, then berms; concept last."""
    if existing.shape != (grid.ny, grid.nx):
        raise ValueError(f"existing is {existing.shape}, grid is {(grid.ny, grid.nx)}")
    for spec in specs:
        if isinstance(spec, StepsSpec):
            continue  # steps do not regrade; the rise is read from the finished raster
        if isinstance(spec, BermSpec):
            if len(spec.line) < 2 or not (math.isfinite(spec.width_m) and spec.width_m > 0):
                raise ValueError(f"berm {spec.id} needs 2+ points and a width above 0")
            if not math.isfinite(spec.height_m):
                raise ValueError(f"berm {spec.id} needs a finite height_m")
        elif isinstance(spec, PathSpec):
            _check_path(spec)
        elif len(spec.ring) < 3 or not math.isfinite(spec.level_m):
            raise ValueError(f"stamp {spec.id} needs a ring of 3+ points and a finite level_m")
    design = np.array(existing, dtype=np.float64, copy=True)
    role = np.zeros(existing.shape, dtype=np.uint8)
    owner = np.full(existing.shape, -1, dtype=np.int32)
    daylit = [True] * len(specs)
    x, y = grid.centres()
    # concept goes last (spec 5.2): it overwrites designed cells under it and relabels them
    # `concept`, so those cells never reach a check. Within a role, document order, last wins.
    # berms and swales add on top of the terraces and paths of their role (spec 5.2)
    order = sorted(
        range(len(specs)),
        key=lambda i: (specs[i].role == "concept", isinstance(specs[i], BermSpec)),
    )
    for index in order:
        spec = specs[index]
        if isinstance(spec, StepsSpec):
            continue
        if isinstance(spec, BermSpec):
            _, _, dist = _foot_and_distance(x, y, spec.line)
            bump = cosine_profile(dist, spec.width_m / 2, spec.height_m)
            touched = (dist < spec.width_m / 2) & np.isfinite(design)
            design[touched] += bump[touched]
            role[touched] = ROLE_CONCEPT if spec.role == "concept" else ROLE_DESIGNED
            continue
        if isinstance(spec, PathSpec):
            if spec.regrade:
                ribbon, heights = _regrade_ribbon(design, grid, x, y, spec)
                design[ribbon] = heights[ribbon]
                role[ribbon] = ROLE_CONCEPT if spec.role == "concept" else ROLE_DESIGNED
                owner[ribbon] = index
            continue
        pad = points_in_ring(x, y, spec.ring)
        daylight, shaped = _batter(existing, x, y, spec, pad)
        mark = ROLE_CONCEPT if spec.role == "concept" else ROLE_DESIGNED
        edge = (
            daylight[0, :].any()
            or daylight[-1, :].any()
            or daylight[:, 0].any()
            or daylight[:, -1].any()
        )
        daylit[index] = not edge
        # a batter never rewrites a cell that a pad (any stamp's) has already set
        daylight &= owner == -1
        design[daylight] = shaped[daylight]
        role[daylight] = mark
        design[pad] = spec.level_m
        role[pad] = mark
        owner[pad] = index
    return Rasterized(design=design, role=role, owner=owner, daylit=daylit)


def cut_fill_design(
    surface: Surface, design: np.ndarray, role: np.ndarray, daylit: list[bool]
) -> VolumeResult:
    """Cut and fill of a design raster against the existing surface, with 2-sigma ranges.

    Reuses the engine's volume method (`design.volume_result`, the one `design.cut_fill` runs
    for a terrace). Only `designed` cells count; `concept` cells are excluded from every check
    and reported in `details["concept_cells"]`.
    """
    if design.shape != surface.z.shape or role.shape != design.shape:
        raise ValueError("design, role and surface must share one grid")
    concept = int((role == ROLE_CONCEPT).sum())
    if not all(daylit):
        # a batter that never reaches the ground would understate both volumes: say unknown.
        # (Over-cautious for a concept stamp's batter, which feeds no check; never optimistic.)
        result = VolumeResult(
            None, None, None, None, None, None, 0.0, 0.0, 0.0,
            reason="a batter does not reach the existing ground inside the grid",
        )  # fmt: skip
        result.details["concept_cells"] = float(concept)
        return result
    rows, cols = np.nonzero(role == ROLE_DESIGNED)
    if rows.size == 0:
        result = VolumeResult(0.0, 0.0, 0.0, 0.0, (0.0, 0.0), (0.0, 0.0), 0.0, 0.0, 0.0)
        if concept:
            result.reason = f"concept: {concept} cells are concept ground and excluded from checks"
    else:
        result = volume_result(
            surface, rows, cols, np.ones(rows.size), design[rows, cols], "the design"
        )
    result.details["concept_cells"] = float(concept)
    return result


# --- walls (M3-05) -------------------------------------------------------------------------


@dataclass(frozen=True)
class DerivedWall:
    id: str  # "<stamp id>:e<edge index>"; derived, never stored in the document
    line: list[Point]


def terrace_walls(spec: TerraceSpec) -> list[DerivedWall]:
    """The wall edges of a terrace as wall lines. A concept terrace feeds no check: no walls."""
    if spec.role == "concept":
        return []
    edges = _edge_letters(spec)
    n = len(spec.ring)
    return [
        DerivedWall(f"{spec.id}:e{i}", [spec.ring[i], spec.ring[(i + 1) % n]])
        for i in range(n)
        if edges[i] == "w"
    ]


WALL_LABEL_FAIL = "needs a permit / professional review"


@dataclass(frozen=True)
class WallReport:
    result: WallResult  # heights from design.wall_heights, the engine method
    status: Literal["pass", "fail", "unknown"]
    label: str | None  # shown on a fail
    reason: str
    rule_status: str  # confirmed | default | placeholder, shown next to the chip
    rule_value_m: float
    # for a placeholder rule: what the status would be if the working value were right, shown
    # as indicative only (never a pass)
    indicative: Literal["pass", "fail", "unknown"] | None
    prov: list[str]  # provenance keys of the rule behind this chip


def wall_report(
    surface: Surface, line: list[Point], terraces: list[TerraceSpec], rule: RuleValue
) -> WallReport:
    """Height of one wall against `retaining_wall.permit_height_m`.

    Heights are the engine's `design.wall_heights` (the step between the two sides, with a
    2-sigma range). `pass` only when even the upper bound is under the threshold, `fail` only
    when even the lower bound reaches it; anything else, and any placeholder rule, is `unknown`.
    Concept terraces are excluded from checks. As in the engine, a side that is not inside a
    designed terrace is read from the existing ground on the wall line, not from the design
    raster, so a batter, berm or path on that side is not seen by this check.
    """
    options = [
        Terrace(t.id, i, "A", t.level_m, "lawn", Polygon(t.ring))
        for i, t in enumerate(terraces)
        if t.role == "designed"
    ]
    wall = Wall("wall", 0, "A", "retaining", LineString(line))
    result = wall_heights(surface, wall, options, None, rule.value)
    if result.permit is None:
        status: Literal["pass", "fail", "unknown"] = "unknown"
    else:
        status = "fail" if result.permit else "pass"
    prov = ["rules.retaining_wall.permit_height_m", rule.source, "dem.measured", "options"]
    if rule.status == "placeholder":
        return WallReport(
            result, "unknown", None, "the permit height rule is a placeholder; not confirmed",
            rule.status, rule.value, status, prov,
        )  # fmt: skip
    label = WALL_LABEL_FAIL if status == "fail" else None
    return WallReport(
        result, status, label, result.reason or "", rule.status, rule.value, None, prov
    )


# --- steps (M3-07) -------------------------------------------------------------------------


@dataclass(frozen=True)
class StepsSpec:
    id: str
    line: list[Point]  # start (low or high) to end; direction does not matter for the layout
    max_riser_m: float
    tread_m: float
    width_m: float = 1.0
    landing_every_n: int = 0  # a landing after every n risers (not at the top); 0 = none
    role: Role = "designed"


@dataclass(frozen=True)
class StepLayout:
    risers: int
    riser_m: float  # equal risers, never above the maximum
    treads: int  # one fewer than the risers: the top is the upper level
    run_m: float
    landings: int


def step_layout(
    rise_m: float, max_riser_m: float, tread_m: float, landing_every_n: int = 0
) -> StepLayout:
    """Equal risers no taller than `max_riser_m` that cover `rise_m` (spec 5.1)."""
    if not all(map(math.isfinite, (rise_m, max_riser_m, tread_m))):
        raise ValueError("rise_m, max_riser_m and tread_m must be finite numbers")
    if max_riser_m <= 0 or tread_m <= 0 or landing_every_n < 0:
        raise ValueError("max_riser_m and tread_m must be above 0 and landing_every_n 0 or more")
    dh = abs(rise_m)
    risers = math.ceil(dh / max_riser_m - 1e-9) if dh > 1e-9 else 0
    riser = dh / risers if risers else 0.0
    treads = max(risers - 1, 0)
    landings = (risers - 1) // landing_every_n if landing_every_n and risers else 0
    return StepLayout(risers, riser, treads, treads * tread_m, landings)


def steps_status(layout: StepLayout, rule: RuleValue) -> Literal["pass", "fail", "unknown"]:
    """The riser against `steps.max_riser_m`. A placeholder rule is never a pass."""
    if rule.status == "placeholder":
        return "unknown"
    return "pass" if layout.riser_m <= rule.value + 1e-9 else "fail"


@dataclass(frozen=True)
class StepsReport:
    rise_m: float | None  # None when an end has no design height
    layout: StepLayout | None
    status: Literal["pass", "fail", "unknown"]
    rule_status: str
    reason: str
    # for a placeholder rule: what the status would be if the working value were right
    indicative: Literal["pass", "fail", "unknown"] | None
    prov: list[str]


def steps_report(design: np.ndarray, grid: Grid, spec: StepsSpec, rule: RuleValue) -> StepsReport:
    """Rise between the two ends of the line on the design raster, laid out in equal risers.

    The rise is read from the design heights as given: the ends are designed levels, so no
    sigma is added (an end on untouched ground carries the DEM sigma, which this does not
    widen; see docs/verification/yard-m3.md). Concept steps feed no check.
    """
    prov = ["rules.steps.max_riser_m", rule.source, "options"]
    if spec.role == "concept":
        return StepsReport(
            None, None, "unknown", rule.status, "concept: excluded from checks", None, prov
        )
    (ax, ay), (bx, by) = spec.line[0], spec.line[-1]
    za = sample_bilinear(design, grid.transform, ax, ay)
    zb = sample_bilinear(design, grid.transform, bx, by)
    if not (math.isfinite(za) and math.isfinite(zb)):
        return StepsReport(
            None, None, "unknown", rule.status,
            "no design height at an end of the steps", None, prov,
        )  # fmt: skip
    rise = abs(zb - za)
    layout = step_layout(rise, spec.max_riser_m, spec.tread_m, spec.landing_every_n)
    status = steps_status(layout, RuleValue(value=rule.value, status="default", source=rule.source))
    if rule.status == "placeholder":
        return StepsReport(
            rise, layout, "unknown", rule.status,
            "the riser rule is a placeholder; not confirmed", status, prov,
        )  # fmt: skip
    why = (
        f"riser {layout.riser_m:.3f} m is within {rule.value:g} m"
        if status == "pass"
        else f"riser {layout.riser_m:.3f} m is above {rule.value:g} m"
    )
    return StepsReport(rise, layout, status, rule.status, why, None, prov)


# --- path slopes (M3-08) -------------------------------------------------------------------


@dataclass(frozen=True)
class PathSlopes:
    long_pct_max: float | None
    long_pct_mean: float | None
    cross_pct_max: float | None
    cross_pct_mean: float | None
    over_target: bool | None  # None when nothing could be measured
    over_stretches: list[tuple[float, float]]  # chainage ranges above max_long_slope_pct
    unknown: int  # samples with no data under them


def _polyline_length(line: list[Point]) -> float:
    return sum(
        math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(line[:-1], line[1:], strict=True)
    )


def _along(line: list[Point], s: float) -> Point:
    rest = max(s, 0.0)
    for i, (a, b) in enumerate(zip(line[:-1], line[1:], strict=True)):
        seg = math.hypot(b[0] - a[0], b[1] - a[1])
        if rest <= seg or i == len(line) - 2:
            t = 0.0 if seg == 0 else min(rest / seg, 1.0)
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        rest -= seg
    return line[0]


def path_slopes(design: np.ndarray, grid: Grid, spec: PathSpec, step: float = 0.25) -> PathSlopes:
    """Long and cross slope (percent) of a path on a design raster, sampled every `step` m.

    Long slope is the height change along the centreline between samples; cross slope is the
    height difference across the ribbon at a sample divided by the distance spanned. A sample
    with no data under it is counted in `unknown` (centreline or cross), never read as flat.
    `over_target` is True when anything measured is over a target, None when nothing is over
    but part of the path is unmeasured, False only when all of it was measured.

    A draped path is read at its two edges. A regraded ribbon is a flat band of whole cells, so
    it is read inside it, far enough from each edge that the bilinear blend stays on ribbon cells
    (one cell plus the diagonal spread); on a ribbon too narrow for that, it falls back to the
    edges and so reports a conservatively high cross slope, never a falsely flat one.
    """
    _check_path(spec)
    if not (math.isfinite(step) and step > 0):
        raise ValueError("step must be above 0")
    max_cross = 2.0 if spec.max_cross_slope_pct is None else spec.max_cross_slope_pct
    length = _polyline_length(spec.line)
    n = max(1, math.ceil(length / step - 1e-9))
    chain = [min(k * step, length) for k in range(n)] + [length]
    tf = grid.transform
    half = spec.width_m / 2
    zs: list[float] = []
    cross: list[float] = []
    unknown = 0
    for s in chain:
        p = _along(spec.line, s)
        a, b = _along(spec.line, max(s - 0.01, 0.0)), _along(spec.line, min(s + 0.01, length))
        norm = math.hypot(b[0] - a[0], b[1] - a[1])
        zs.append(sample_bilinear(design, tf, *p))
        zl = zr = math.nan
        if norm >= 1e-9:
            nx, ny = -(b[1] - a[1]) / norm, (b[0] - a[0]) / norm
            off = half
            if spec.regrade:
                inset = half - grid.cell * (abs(nx) + abs(ny))
                off = inset if inset >= grid.cell / 2 else half
            zl = sample_bilinear(design, tf, p[0] + off * nx, p[1] + off * ny)
            zr = sample_bilinear(design, tf, p[0] - off * nx, p[1] - off * ny)
        if math.isfinite(zl) and math.isfinite(zr):
            cross.append(abs(zl - zr) / (2 * off) * 100.0)
        else:
            unknown += 1
        if not math.isfinite(zs[-1]):
            unknown += 1
    longs: list[float] = []
    stretches: list[tuple[float, float]] = []
    for k in range(1, len(chain)):
        ds = chain[k] - chain[k - 1]
        if ds <= 1e-9 or not (math.isfinite(zs[k]) and math.isfinite(zs[k - 1])):
            continue
        slope = abs(zs[k] - zs[k - 1]) / ds * 100.0
        longs.append(slope)
        if spec.max_long_slope_pct is not None and slope > spec.max_long_slope_pct + 1e-9:
            if stretches and abs(stretches[-1][1] - chain[k - 1]) < 1e-9:
                stretches[-1] = (stretches[-1][0], chain[k])
            else:
                stretches.append((chain[k - 1], chain[k]))
    if not cross or not longs:
        return PathSlopes(None, None, None, None, None, [], unknown)
    over_now = max(cross) > max_cross + 1e-9 or bool(stretches)
    over: bool | None = True if over_now else (None if unknown else False)
    return PathSlopes(
        max(longs), sum(longs) / len(longs), max(cross), sum(cross) / len(cross),
        over, stretches, unknown,
    )  # fmt: skip
