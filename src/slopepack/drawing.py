"""Freehand drawing to geometry (ADR 0024, homeowner P3).

A stroke is a list of EPSG:2955 points in double precision (the viewer raycasts in float32
relative to the pack origin and sends points as projected metres). Cleaning is a function of the
stroke and the named constants below, in this order: simplify, close, square, snap to a
house-aligned grid, then attach to nearby lot lines, house walls and objects. No model, no
randomness. Every change is written into a report with its size, so nothing is altered silently.

Pure module: no files, no network, no terrain. Studio calls it (`studio/drawing.py`).
"""

import math
from dataclasses import dataclass, field
from typing import Any, Literal

from shapely import MultiPoint
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points

Pt = tuple[float, float]

# The five constants of ADR 0024.
SIMPLIFY_TOLERANCE_M = 0.10
CLOSE_GAP_M = 0.5
SQUARE_TOLERANCE_DEG = 7.5
GRID_M = 0.25
FLAG_CHANGE_M = 0.25
# Added in P3 (assumed, not in the ADR): how near a corner must be to a lot line, house wall or
# object to be pulled onto it, and the smallest shape worth keeping.
ATTACH_M = 0.20
MIN_AREA_M2 = 0.25
MIN_LINE_M = 0.5
MIN_POINTS = 3
MAX_TRIM_POINTS = 4  # how many overshoot points a closing stroke may lose (assumed)
MAX_STROKE_LENGTH_M = 500.0  # a longer path is not a yard sketch (assumed)
POLYGON_KINDS = ("deck", "pergola", "fire_pit", "planting")
LINE_KINDS = ("fence",)
_EPS = 1e-9
_ANGLE_EPS = 1e-6  # degrees: coordinate rounding at 5.6e6 m is ~1e-9 m, ~1e-8 degrees on a 6 m edge


class DrawingError(ValueError):
    """A stroke that cannot become geometry. ``code`` is stable; the message is plain words."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class HouseFrame:
    """Metric frame aligned with the house: origin at a house corner, x along its main edge.

    ``heading_deg`` is the direction of the x axis, clockwise from north. The y axis is the x
    axis turned 90 degrees counter-clockwise. Rotation is done on offsets from the origin, so
    large projected coordinates do not cost precision.
    """

    origin: Pt
    heading_deg: float

    def _axes(self) -> tuple[Pt, Pt]:
        h = math.radians(self.heading_deg)
        return (math.sin(h), math.cos(h)), (-math.cos(h), math.sin(h))

    def to_frame(self, p: Pt) -> Pt:
        u, v = self._axes()
        dx, dy = p[0] - self.origin[0], p[1] - self.origin[1]
        return dx * u[0] + dy * u[1], dx * v[0] + dy * v[1]

    def from_frame(self, p: Pt) -> Pt:
        u, v = self._axes()
        return (
            self.origin[0] + p[0] * u[0] + p[1] * v[0],
            self.origin[1] + p[0] * u[1] + p[1] * v[1],
        )


def _polygons(geometry: BaseGeometry) -> list[Polygon]:
    """The polygons of a Polygon, MultiPolygon or collection (City data comes as MultiPolygon)."""
    if isinstance(geometry, Polygon):
        return [] if geometry.is_empty else [geometry]
    return [p for g in getattr(geometry, "geoms", []) for p in _polygons(g)]


def _outline(geometry: BaseGeometry) -> BaseGeometry:
    """The line to attach or measure to: a polygonal geometry's boundary, else the geometry."""
    return geometry.boundary if _polygons(geometry) else geometry


def house_frame(footprints: list[BaseGeometry]) -> HouseFrame | None:
    """The frame of the largest footprint: x along its longest edge, origin at its corner with
    the smallest (x, y) in that frame. None when there is no footprint."""
    polygons = [p for g in footprints for p in _polygons(g)]
    if not polygons:
        return None
    house = max(polygons, key=lambda g: g.area)
    ring = list(house.exterior.coords)[:-1]
    edges = list(zip(ring, ring[1:] + ring[:1], strict=True))
    a, b = max(edges, key=lambda e: math.dist(e[0], e[1]))
    heading = math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 180.0
    probe = HouseFrame(origin=ring[0], heading_deg=heading)
    corner = min(ring, key=lambda p: tuple(round(c, 6) for c in probe.to_frame(p)))
    return HouseFrame(origin=corner, heading_deg=heading)


@dataclass(frozen=True)
class Reference:
    """Something a corner may attach to, named in plain words ("the lot line")."""

    name: str
    geometry: BaseGeometry


@dataclass(frozen=True)
class EdgeTurn:
    edge: int
    degrees: float  # counter-clockwise positive, in the house frame


@dataclass(frozen=True)
class Attachment:
    vertex: int
    to: str
    distance_m: float


@dataclass(frozen=True)
class Correction:
    step: str  # simplify | close | square | snap | attach
    words: str
    size_m: float  # the largest distance this step moved any point (a gap, for close)


@dataclass(frozen=True)
class Report:
    headline: str
    sketch_width_m: float
    closed: bool
    gap_m: float
    points_in: int
    points_dropped: int
    simplify_tolerance_m: float
    squared_edges: list[EdgeTurn]
    snap_max_m: float
    attached: list[Attachment]
    total_change_m: float
    corrections: list[Correction]
    flags: list[str]
    kept_raw: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "headline": self.headline,
            "sketch_width_m": self.sketch_width_m,
            "closed": self.closed,
            "gap_m": self.gap_m,
            "points_in": self.points_in,
            "points_dropped": self.points_dropped,
            "simplify_tolerance_m": self.simplify_tolerance_m,
            "squared_edges": [{"edge": t.edge, "degrees": t.degrees} for t in self.squared_edges],
            "snap_max_m": self.snap_max_m,
            "attached": [
                {"vertex": a.vertex, "to": a.to, "distance_m": a.distance_m} for a in self.attached
            ],
            "total_change_m": self.total_change_m,
            "corrections": [
                {"step": c.step, "words": c.words, "size_m": c.size_m} for c in self.corrections
            ],
            "flags": self.flags,
            "kept_raw": self.kept_raw,
            "constants": {
                "simplify_m": SIMPLIFY_TOLERANCE_M,
                "close_gap_m": CLOSE_GAP_M,
                "square_deg": SQUARE_TOLERANCE_DEG,
                "grid_m": GRID_M,
                "flag_m": FLAG_CHANGE_M,
                "attach_m": ATTACH_M,
            },
        }


@dataclass(frozen=True)
class CleanResult:
    geometry: Polygon | LineString
    closed: bool
    report: Report
    allowed_kinds: tuple[str, ...] = field(default=())


# ---- the steps ---------------------------------------------------------------------------------


def _segment_distance(p: Pt, a: Pt, b: Pt) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 == 0.0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def simplify(points: list[Pt], tolerance: float = SIMPLIFY_TOLERANCE_M) -> list[Pt]:
    """Douglas-Peucker on an open polyline. Keeps both ends; drops a point within ``tolerance``
    of the line between the points kept around it."""
    n = len(points)
    if n <= 2:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        lo, hi = stack.pop()
        far, far_d = -1, tolerance
        for i in range(lo + 1, hi):
            dist = _segment_distance(points[i], points[lo], points[hi])
            if dist > far_d:
                far, far_d = i, dist
        if far >= 0:
            keep[far] = True
            stack += [(lo, far), (far, hi)]
    return [p for p, k in zip(points, keep, strict=True) if k]


def _simplify_ring(ring: list[Pt], tolerance: float = SIMPLIFY_TOLERANCE_M) -> list[Pt]:
    """Douglas-Peucker on a closed ring. It is anchored at the two mutually farthest points, so
    the place the pen started (often mid-edge) is not kept just because it was the start."""
    if len(ring) <= 3:
        return list(ring)
    a = max(range(len(ring)), key=lambda i: math.dist(ring[i], ring[0]))
    b = max(range(len(ring)), key=lambda i: math.dist(ring[i], ring[a]))
    a, b = min(a, b), max(a, b)
    first = simplify(ring[a : b + 1], tolerance)
    second = simplify([*ring[b:], *ring[: a + 1]], tolerance)
    return [*first[:-1], *second[:-1]]


def close(
    points: list[Pt], max_gap: float = CLOSE_GAP_M, *, trim: bool = False
) -> tuple[list[Pt] | None, float]:
    """(ring, gap): the points as a ring when the end is within ``max_gap`` of the start, else
    (None, gap). A last point equal to the first is dropped; otherwise the gap becomes the
    ring's closing edge. Fewer than three points never make a ring.

    With ``trim``, a stroke that overshoots its start (the pen runs on past where it began, so
    the closing edge would run back over an edge) has its last points dropped, up to
    ``MAX_TRIM_POINTS``, while the start lies within ``SIMPLIFY_TOLERANCE_M`` of the last
    segment. ``gap`` is always measured from
    the stroke's own start to its own end."""
    gap = math.dist(points[0], points[-1])
    if len(points) < MIN_POINTS or gap > max_gap:
        return None, gap
    if gap == 0.0:
        return list(points[:-1]), gap
    if trim:
        keep = list(points)
        # The pen ran past where it began when the start lies on the last stroke segment.
        for _ in range(MAX_TRIM_POINTS):
            if len(keep) <= MIN_POINTS:
                break
            if _segment_distance(keep[0], keep[-2], keep[-1]) > SIMPLIFY_TOLERANCE_M:
                break
            keep.pop()
        return keep, gap
    return list(points), gap


def _angle_offset(deg: float) -> float:
    """Signed offset of ``deg`` from the nearest multiple of 90, in [-45, 45)."""
    return (deg + 45.0) % 90.0 - 45.0


def _cross(a: Pt, b: Pt) -> float:
    return a[0] * b[1] - a[1] * b[0]


def square(
    points: list[Pt],
    *,
    closed: bool,
    frame: HouseFrame | None,
    tolerance_deg: float = SQUARE_TOLERANCE_DEG,
) -> tuple[list[Pt], list[EdgeTurn]]:
    """Turn each edge within ``tolerance_deg`` of the house direction (or its perpendicular) to
    match it, about the edge's midpoint; corners become the meeting points of the turned edges.
    Edges further off are left alone. With no frame nothing is turned."""
    if frame is None or len(points) < 2:
        return list(points), []
    pts = [frame.to_frame(p) for p in points]
    n = len(pts)
    count = n if closed else n - 1
    lines: list[tuple[Pt, Pt]] = []  # (midpoint, unit direction) of each edge, turned or not
    turns: list[EdgeTurn] = []
    for i in range(count):
        a, b = pts[i], pts[(i + 1) % n]
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        off = _angle_offset(angle)
        if _ANGLE_EPS < abs(off) <= tolerance_deg + _ANGLE_EPS:
            turns.append(EdgeTurn(edge=i, degrees=-off))
            angle -= off
        length = math.dist(a, b)
        direction = (
            (math.cos(math.radians(angle)), math.sin(math.radians(angle)))
            if length > 0
            else (1.0, 0.0)
        )
        lines.append((mid, direction))
    if not turns:
        return list(points), []
    turned = {t.edge for t in turns}
    out: list[Pt] = []
    for i in range(n):
        before = (i - 1) % n if closed else i - 1
        after = i if i < count else None
        touching = [e for e in (before if (closed or i > 0) else None, after) if e is not None]
        if not any(e in turned for e in touching):
            out.append(pts[i])
        elif len(touching) == 2:
            (m1, t1), (m2, t2) = lines[touching[0]], lines[touching[1]]
            cross = _cross(t1, t2)
            if abs(cross) < 1e-9:
                out.append(pts[i])
            else:
                s = _cross((m2[0] - m1[0], m2[1] - m1[1]), t2) / cross
                out.append((m1[0] + s * t1[0], m1[1] + s * t1[1]))
        else:  # an open line's end: slide along its own turned edge
            m, t = lines[touching[0]]
            s = (pts[i][0] - m[0]) * t[0] + (pts[i][1] - m[1]) * t[1]
            out.append((m[0] + s * t[0], m[1] + s * t[1]))
    return [frame.from_frame(p) for p in out], turns


def snap_to_grid(
    points: list[Pt], frame: HouseFrame, grid: float = GRID_M
) -> tuple[list[Pt], float]:
    """Round each point to ``grid`` metres in the house frame (never in ENU). Returns the points
    and the largest distance any point moved."""
    out: list[Pt] = []
    worst = 0.0
    for p in points:
        x, y = frame.to_frame(p)
        sx, sy = math.floor(x / grid + 0.5) * grid, math.floor(y / grid + 0.5) * grid
        worst = max(worst, math.hypot(sx - x, sy - y))
        out.append(frame.from_frame((sx, sy)))
    return out, worst


def attach(
    points: list[Pt], references: list[Reference], *, closed: bool
) -> tuple[list[Pt], list[Attachment]]:
    """Move each point within ATTACH_M of a reference's line onto the nearest such line."""
    del closed  # the rule is per point; kept so callers say what they pass
    out: list[Pt] = []
    moves: list[Attachment] = []
    for i, p in enumerate(points):
        best: tuple[float, Pt, str] | None = None
        for ref in references:
            line = _outline(ref.geometry)
            if line.is_empty:
                continue
            near = nearest_points(Point(p), line)[1]
            dist = math.dist(p, (near.x, near.y))
            if dist <= ATTACH_M and (best is None or dist < best[0]):
                best = (dist, (near.x, near.y), ref.name)
        if best is not None and best[0] > _EPS:
            out.append(best[1])
            moves.append(Attachment(vertex=i, to=best[2], distance_m=best[0]))
        else:
            out.append(p)
    return out, moves


# ---- the pipeline ------------------------------------------------------------------------------


def _checked(stroke: list[Pt]) -> list[Pt]:
    pts: list[Pt] = []
    for p in stroke:
        if len(p) != 2 or not all(isinstance(c, (int, float)) and math.isfinite(c) for c in p):
            raise DrawingError("bad_point", "The stroke has a point that is not a position.")
        q = (float(p[0]), float(p[1]))
        if not pts or q != pts[-1]:
            pts.append(q)
    if len(pts) >= MIN_POINTS and LineString(pts).length > MAX_STROKE_LENGTH_M:
        raise DrawingError(
            "too_long",
            f"That stroke is longer than {MAX_STROKE_LENGTH_M:g} m. Draw one shape at a time.",
        )
    if len(pts) < MIN_POINTS:
        raise DrawingError(
            "too_few_points", "That stroke is too short. Draw the shape again, a little slower."
        )
    return pts


def _shape(points: list[Pt], closed: bool) -> Polygon | LineString:
    return Polygon(points) if closed else LineString(points)


def _problem(geometry: Polygon | LineString, closed: bool) -> DrawingError | None:
    if closed:
        if not geometry.is_valid:
            return DrawingError(
                "crosses_itself", "The outline crosses itself. Draw it again without crossing."
            )
        if geometry.area < MIN_AREA_M2:
            return DrawingError(
                "too_small", f"That shape is smaller than {MIN_AREA_M2:g} m². Draw it larger."
            )
    else:
        if not geometry.is_simple:
            return DrawingError(
                "crosses_itself", "The line crosses itself. Draw it again without crossing."
            )
        if geometry.length < MIN_LINE_M:
            return DrawingError(
                "too_small", f"That line is shorter than {MIN_LINE_M:g} m. Draw it longer."
            )
    return None


def _distance_to(geometry: BaseGeometry, points: list[Pt]) -> float:
    boundary = _outline(geometry)
    return max((boundary.distance(Point(p)) for p in points), default=0.0)


def _densify(points: list[Pt], step: float = 0.05) -> list[Pt]:
    out: list[Pt] = []
    for a, b in zip(points, points[1:], strict=False):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return [*out, points[-1]]


def _largest_change(geometry: Polygon | LineString, raw: list[Pt]) -> float:
    """The larger of: how far any point of your stroke is from the result, and how far any point
    of the result is from your stroke (both ways, so a corner pushed out is counted)."""
    stroke = LineString(raw)
    result = geometry.exterior if isinstance(geometry, Polygon) else geometry
    to_result = _distance_to(geometry, _densify(raw))
    from_result = max(
        (stroke.distance(Point(p)) for p in _densify(list(result.coords))), default=0.0
    )
    return max(to_result, from_result)


def _dedupe(points: list[Pt], closed: bool) -> list[Pt]:
    out = [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]
    if closed and len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _bounding_rectangle(points: list[Pt]) -> tuple[float, float, float]:
    """(long side, short side, heading of the long side in [0, 180)) of the smallest rotated
    rectangle around ``points``. Computed on offsets from the centroid: GEOS lost about
    0.4 mm on 5.6 million northings in a test, so shapely's own version is not used."""
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    local = [(p[0] - cx, p[1] - cy) for p in points]
    hull_shape = MultiPoint(local).convex_hull
    hull = (
        list(hull_shape.exterior.coords)[:-1]
        if isinstance(hull_shape, Polygon)
        else (
            list(hull_shape.coords)  # a straight stroke: the hull is a line
        )
    )
    best: tuple[float, float, float, float] | None = None  # area, along, across, heading
    for a, b in zip(hull, hull[1:] + hull[:1], strict=True):
        length = math.dist(a, b)
        if length == 0.0:
            continue
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        along = [(p[0] - a[0]) * ux + (p[1] - a[1]) * uy for p in local]
        across = [-(p[0] - a[0]) * uy + (p[1] - a[1]) * ux for p in local]
        w, h = max(along) - min(along), max(across) - min(across)
        if best is None or w * h < best[0] - 1e-12:
            heading = math.degrees(math.atan2(ux, uy))
            best = (w * h, w, h, heading if w >= h else heading + 90.0)
    if best is None:
        return 0.0, 0.0, 0.0
    _, w, h, heading = best
    return max(w, h), min(w, h), heading % 180.0


def _sketch_width(raw: list[Pt]) -> float:
    return _bounding_rectangle(raw)[1]


def clean_stroke(
    stroke: list[Pt],
    *,
    frame: HouseFrame | None,
    references: list[Reference] | tuple[Reference, ...] = (),
    want: Literal["polygon", "line"] | None = None,
    cleanup: bool = True,
) -> CleanResult:
    """Clean one stroke. ``cleanup=False`` keeps every point as drawn and only closes it.

    ``want`` says what the object needs: a polygon (refused when the stroke stays open), a line
    (never closed), or None (closed when the ends are close enough).
    """
    raw = _checked(stroke)
    corrections: list[Correction] = []

    simplified = simplify(raw) if cleanup else list(raw)
    ring, gap = close(simplified, CLOSE_GAP_M, trim=cleanup) if want != "line" else (None, 0.0)
    if want == "line":
        gap = math.dist(simplified[0], simplified[-1])
    closed = ring is not None
    if want == "polygon" and not closed:
        raise DrawingError(
            "not_closed",
            f"The ends of your stroke are {gap:.1f} m apart. Finish within {CLOSE_GAP_M:g} m of "
            "where you started to make a closed shape.",
        )
    pts = ring if ring is not None else simplified
    if closed and cleanup:
        pts = _simplify_ring(pts)
    if closed and len(pts) < 3:
        raise DrawingError("too_small", "That shape has fewer than three corners.")
    base = _shape(pts, closed)
    if (problem := _problem(base, closed)) is not None:
        raise problem

    if cleanup:
        dropped = len(raw) - len(pts)
        size = _distance_to(base, raw)
        corrections.append(
            Correction(
                "simplify",
                f"Dropped {dropped} points that were within {SIMPLIFY_TOLERANCE_M:.2f} m of a "
                f"straight edge (largest move {size:.2f} m)."
                if dropped
                else "No points were within the straight-edge tolerance.",
                size,
            )
        )
    else:
        dropped = 0
    if closed and gap > 0.0:
        trimmed = len(simplified) - len(ring or [])
        plural = "s" if trimmed != 1 else ""
        words = f"Closed a {gap:.2f} m gap between your start and finish."
        if trimmed:
            words += f" Ignored the last {trimmed} point{plural}, drawn at or past your start."
        corrections.append(Correction("close", words, gap))
    elif not closed and want != "line":
        corrections.append(
            Correction(
                "close",
                f"Left open: the ends are {gap:.1f} m apart, more than {CLOSE_GAP_M:g} m, so "
                "this is a line.",
                0.0,
            )
        )

    turns: list[EdgeTurn] = []
    snap_max = 0.0
    attached: list[Attachment] = []
    if cleanup:
        squared, turns = square(pts, closed=closed, frame=frame)
        if turns and (problem := _problem(_shape(squared, closed), closed)) is not None:
            corrections.append(
                Correction("square", "Edges were not squared: it would cross itself.", 0.0)
            )
            turns = []
        elif turns:
            size = max(math.dist(a, b) for a, b in zip(pts, squared, strict=True))
            biggest = max(abs(t.degrees) for t in turns)
            corrections.append(
                Correction(
                    "square",
                    f"Turned {len(turns)} edge{'s' if len(turns) != 1 else ''} to line up with "
                    f"the house, by up to {biggest:.1f} degrees (moved a corner up to "
                    f"{size:.2f} m).",
                    size,
                )
            )
            pts = squared
        elif frame is None:
            corrections.append(
                Correction("square", "Not squared: no house outline was found for this lot.", 0.0)
            )
        gridded, snap_max = snap_to_grid(
            pts, frame or HouseFrame(origin=(0.0, 0.0), heading_deg=0.0)
        )
        gridded = _dedupe(gridded, closed)
        grid_problem = (
            DrawingError("too_small", "That shape collapsed when its corners were tidied.")
            if len(gridded) < (3 if closed else 2)
            else _problem(_shape(gridded, closed), closed)
        )
        if grid_problem is not None:
            raise grid_problem
        pts = gridded
        corrections.append(
            Correction(
                "snap",
                f"Moved corners onto a {GRID_M:g} m grid lined up with "
                f"{'the house' if frame else 'north'} (largest move {snap_max:.2f} m).",
                snap_max,
            )
        )
        if references:
            moved, attached = attach(pts, list(references), closed=closed)
            if attached and (problem := _problem(_shape(moved, closed), closed)) is None:
                names = sorted({a.to for a in attached})
                corrections.append(
                    Correction(
                        "attach",
                        f"Moved {len(attached)} corner{'s' if len(attached) != 1 else ''} onto "
                        f"{' and '.join(names)} (largest move "
                        f"{max(a.distance_m for a in attached):.2f} m).",
                        max(a.distance_m for a in attached),
                    )
                )
                pts = moved
            else:
                attached = []

    geometry: Polygon | LineString = _shape(pts, closed)
    if isinstance(geometry, Polygon):
        geometry = orient(geometry, 1.0)
    total = _largest_change(geometry, raw) if cleanup else 0.0
    width = _sketch_width(raw)
    flags = _flags(corrections, total)
    if not cleanup:
        tail = "We kept your stroke as you drew it."
    else:
        tail = "We cleaned the edges." if total > _EPS else "We kept it as drawn."
    lead = (
        f"Your sketch is {width:.1f} m wide."
        if closed
        else f"Your sketch is {LineString(raw).length:.1f} m long."
    )
    report = Report(
        headline=f"{lead} {tail}",
        sketch_width_m=width,
        closed=closed,
        gap_m=gap,
        points_in=len(raw),
        points_dropped=dropped,
        simplify_tolerance_m=SIMPLIFY_TOLERANCE_M if cleanup else 0.0,
        squared_edges=turns,
        snap_max_m=snap_max,
        attached=attached,
        total_change_m=total,
        corrections=corrections,
        flags=flags,
        kept_raw=not cleanup,
    )
    return CleanResult(
        geometry=geometry,
        closed=closed,
        report=report,
        allowed_kinds=POLYGON_KINDS if closed else LINE_KINDS,
    )


def _flags(corrections: list[Correction], total: float) -> list[str]:
    names = {
        "simplify": "Dropping points",
        "square": "Squaring",
        "snap": "Snapping to the grid",
        "attach": "Attaching to a line",
    }
    out = [
        f"{names[c.step]} moved your stroke {c.size_m:.2f} m, more than {FLAG_CHANGE_M:.2f} m. "
        "Check the shape, or keep your stroke as you drew it."
        for c in corrections
        if c.step in names and c.size_m > FLAG_CHANGE_M
    ]
    if total > FLAG_CHANGE_M:
        out.append(
            f"The cleaned shape is up to {total:.2f} m from your stroke, more than "
            f"{FLAG_CHANGE_M:.2f} m. Check the shape, or keep your stroke as you drew it."
        )
    return out


# ---- sizes for an object -----------------------------------------------------------------------


@dataclass(frozen=True)
class DrawnSize:
    """Size of a drawn footprint: its bounding rectangle (the smallest rotated rectangle), and
    the across of the footprint: its larger east-west or north-south extent, which is the
    `diameter_m` a fire pit's footprint is checked against (`objects.extent_problems`)."""

    length_m: float
    width_m: float
    heading_deg: float  # direction of the long side, clockwise from north, in [0, 180)
    diameter_m: float


def drawn_size(polygon: Polygon) -> DrawnSize:
    long_side, short_side, heading = _bounding_rectangle(list(polygon.exterior.coords)[:-1])
    return DrawnSize(
        length_m=long_side,
        width_m=short_side,
        heading_deg=heading,
        diameter_m=max(
            polygon.bounds[2] - polygon.bounds[0], polygon.bounds[3] - polygon.bounds[1]
        ),
    )
