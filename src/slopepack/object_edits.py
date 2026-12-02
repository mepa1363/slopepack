"""Engine edits of placed objects for chat (ADR 0025, homeowner P4): resize, anchor and move.

Pure geometry on EPSG:2955 metres. A size the homeowner states is stored with source
`user-set`; every other param keeps its `default`. A shape that is not the one the engine would
build from its params (a hand-drawn footprint) cannot be resized by name: it is refused.
"""

import math
from fractions import Fraction
from typing import Any

from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, polylabel

from slopepack import objects
from slopepack.grounding import to_fraction

MAX_DIM_M = 30.0  # an input guard against typos, not a rule
ANCHOR_GAP_M = 0.05  # a placement default: a new object sits this far off the house
SAME_SHAPE_M2 = 1e-6

FOOTPRINT_PARAMS = {
    "deck": ("length_m", "width_m"),
    "pergola": ("length_m", "width_m"),
    "planting": ("length_m", "width_m"),
    "fire_pit": ("diameter_m",),
    "fence": (),
    "planter": ("length_m", "width_m"),
    "bench": ("length_m", "width_m"),
    "shed_pad": ("length_m", "width_m"),
    "play_area": ("length_m", "width_m"),
}
RESIZABLE: dict[str, tuple[str, ...]] = {
    "deck": ("length_m", "width_m", "top_m_above_ground", "rail_height_m"),
    "pergola": ("length_m", "width_m", "height_m", "post_spacing_m"),
    "fire_pit": ("diameter_m",),
    "planting": ("length_m", "width_m", "mature_height_m"),
    "fence": ("height_m",),
    "planter": ("length_m", "width_m", "height_m"),
    "bench": ("length_m", "width_m", "height_m"),
    "shed_pad": ("length_m", "width_m"),
    "play_area": ("length_m", "width_m"),
}
DIRECTIONS = {
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
}


class EditRefused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_parametric(
    kind: str, geometry: BaseGeometry, heading_deg: float, params: dict[str, Any]
) -> bool:
    """True when the footprint is what the engine builds from its params."""
    if kind == objects.FENCE:
        return True
    cx, cy = objects.centre(geometry)
    rebuilt = objects.build_geometry(kind, cx, cy, heading_deg, params)
    return geometry.symmetric_difference(rebuilt).area <= SAME_SHAPE_M2


def resize(
    kind: str,
    geometry: BaseGeometry,
    heading_deg: float,
    params: dict[str, Any],
    name: str,
    *,
    to_m: Fraction | None = None,
    by_m: Fraction | None = None,
) -> tuple[BaseGeometry, dict[str, Any], dict[str, float | None]]:
    """Set (``to_m``) or change by (``by_m``) one param. Returns the new footprint, the new
    params and {old, new} for the reply. The sum for a delta is exact; it becomes a float once."""
    if kind == objects.FENCE and name == "length_m":
        raise EditRefused(
            "not_supported",
            "A fence's length comes from its two ends; drag an end to change it.",
        )
    if name not in RESIZABLE[kind]:
        raise EditRefused("not_a_param", f"A {kind} has no `{name}`.")
    if (to_m is None) == (by_m is None):
        raise EditRefused("not_supported", "Give either a new size or a change, not both.")
    old = Fraction(to_fraction(params[name]["value"]))
    new = to_m if to_m is not None else old + by_m  # type: ignore[operator]
    if new <= 0:
        raise EditRefused("not_positive", f"That would make the {name} {float(new):g}, below zero.")
    if new > Fraction(str(MAX_DIM_M)):
        raise EditRefused(
            "out_of_range", f"{float(new):g} m is more than the {MAX_DIM_M:g} m limit."
        )
    footprint = name in FOOTPRINT_PARAMS[kind]
    if footprint and not is_parametric(kind, geometry, heading_deg, params):
        raise EditRefused(
            "not_parametric",
            "This shape was drawn by hand, so I cannot resize it by name. Draw it again.",
        )
    out = {**params, name: {"value": float(new), "source": "user-set"}}
    if footprint:
        cx, cy = objects.centre(geometry)
        geometry = objects.build_geometry(kind, cx, cy, heading_deg, out)
    return geometry, out, {"old": float(old), "new": float(new)}


def _yard(parcel: BaseGeometry, roofs: BaseGeometry | None) -> BaseGeometry:
    free = parcel if roofs is None else parcel.difference(roofs)
    parts = list(getattr(free, "geoms", [free]))
    return max(parts, key=lambda g: g.area)


def yard_centre(parcel: BaseGeometry, roofs: BaseGeometry | None) -> tuple[float, float]:
    p = polylabel(_yard(parcel, roofs), tolerance=0.1)
    return p.x, p.y


def _half_across(kind: str, params: dict[str, Any]) -> float:
    if kind == "fire_pit":
        return float(params["diameter_m"]["value"]) / 2
    return float(params["width_m"]["value"]) / 2


def _half_long(kind: str, params: dict[str, Any]) -> float:
    if kind == "fire_pit":
        return float(params["diameter_m"]["value"]) / 2
    return float(params["length_m"]["value"]) / 2


def _segments(g: BaseGeometry) -> list[LineString]:
    out = []
    for poly in getattr(g, "geoms", [g]):
        c = list(poly.exterior.coords)
        out += [LineString([a, b]) for a, b in zip(c, c[1:], strict=False)]
    return out


def anchor_point(
    anchor: str,
    *,
    kind: str,
    params: dict[str, Any],
    parcel: BaseGeometry,
    roofs: BaseGeometry | None,
    ref_geometry: BaseGeometry | None = None,
) -> tuple[float, float, float]:
    """(x, y, heading_deg) for a new object. Fences are never anchored."""
    cx, cy = yard_centre(parcel, roofs)
    if anchor == "yard_centre":
        return cx, cy, 0.0
    if anchor == "against_house":
        if roofs is None or roofs.is_empty:
            raise EditRefused("no_anchor", "I do not have the house outline for this lot.")
        seg = min(_segments(roofs), key=lambda s: s.distance(Point(cx, cy)))
        q = nearest_points(seg, Point(cx, cy))[0]
        (x0, y0), (x1, y1) = seg.coords[0], seg.coords[-1]
        length = math.hypot(x1 - x0, y1 - y0)
        dx, dy = (x1 - x0) / length, (y1 - y0) / length
        nx, ny = -dy, dx
        if nx * (cx - q.x) + ny * (cy - q.y) < 0:
            nx, ny = -nx, -ny
        off = _half_across(kind, params) + ANCHOR_GAP_M
        heading = math.degrees(math.atan2(dx, dy)) % 180.0
        return q.x + nx * off, q.y + ny * off, heading
    if anchor == "next_to" and ref_geometry is not None:
        rx, ry = objects.centre(ref_geometry)
        if roofs is not None and not roofs.is_empty:
            hx, hy = roofs.centroid.x, roofs.centroid.y
            vx, vy = rx - hx, ry - hy
        else:
            vx, vy = 1.0, 0.0
        n = math.hypot(vx, vy) or 1.0
        ux, uy = vx / n, vy / n
        support = max((x - rx) * ux + (y - ry) * uy for x, y in _all_coords(ref_geometry))
        off = support + _half_long(kind, params) + ANCHOR_GAP_M
        return rx + ux * off, ry + uy * off, 0.0
    raise EditRefused("no_anchor", f"I cannot place something '{anchor}'.")


def _all_coords(g: BaseGeometry) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for part in getattr(g, "geoms", [g]):
        c = part.exterior.coords if hasattr(part, "exterior") else part.coords
        out += [(p[0], p[1]) for p in c]
    return out


def move_by(
    geometry: BaseGeometry, direction: str, distance_m: Fraction, roofs: BaseGeometry | None
) -> BaseGeometry:
    """Shift the footprint ``distance_m`` along grid north, south, east or west of EPSG:2955, or
    toward or away from the nearest part of the house."""
    cx, cy = objects.centre(geometry)
    if direction in DIRECTIONS:
        ux, uy = DIRECTIONS[direction]
    else:
        if roofs is None or roofs.is_empty:
            raise EditRefused("no_anchor", "I do not have the house outline for this lot.")
        q = nearest_points(roofs, Point(cx, cy))[0]
        d = math.hypot(q.x - cx, q.y - cy)
        if d == 0:
            raise EditRefused("no_anchor", "That object is already inside the house outline.")
        ux, uy = (q.x - cx) / d, (q.y - cy) / d
        if direction == "away_from_house":
            ux, uy = -ux, -uy
    step = float(distance_m)
    return objects.move_geometry(geometry, cx + ux * step, cy + uy * step)
