"""Design objects: deck, pergola, fire pit, planting and fence (ADR 0023, homeowner P2).

An object is a designed thing placed on the terrain. Its footprint is a polygon (a line for a
fence) in EPSG:2955 metres, built here from named constants. Every one of those dimensions is a
DEFAULT, not a rule and not a measurement, and each param records whether it is `default` or
`user-set`. Nothing here reads files or the terrain: the numbers that depend on the ground live
in `object_checks`.

Heading is the direction of the long side in degrees clockwise from north (0 = north, 90 = east).
"""

import math
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry

CHAT_KINDS = ("deck", "pergola", "fire_pit", "planting", "fence")  # what chat edits (M6 extends)
ChatKind = Literal["deck", "pergola", "fire_pit", "planting", "fence"]
KINDS = (*CHAT_KINDS, "planter", "bench", "shed_pad", "play_area")
Kind = Literal[
    "deck", "pergola", "fire_pit", "planting", "fence", "planter", "bench", "shed_pad", "play_area"
]
DECORATIVE_KINDS = ("bench",)  # no checks and no quantities (spec §11)
PAD_KINDS = ("fire_pit", "shed_pad", "play_area")  # sit on an implicit balanced pad (spec §6.2)
SOURCES = ("user-set", "default")
FENCE = "fence"

# Default sizes, metres. Defaults only: a homeowner's first guess, never a rule.
DECK_LENGTH_M = 4.8
DECK_WIDTH_M = 3.6
DECK_TOP_M_ABOVE_GROUND = 0.6  # deck floor above the ground at its near edge
DECK_RAIL_DEFAULT = True
DECK_RAIL_HEIGHT_M = 0.9
PERGOLA_LENGTH_M = 4.0
PERGOLA_WIDTH_M = 3.0
PERGOLA_HEIGHT_M = 2.4
PERGOLA_POST_SPACING_M = 2.0
FIRE_PIT_DIAMETER_M = 1.0
PLANTING_LENGTH_M = 3.0
PLANTING_WIDTH_M = 1.2
PLANTING_MATURE_HEIGHT_M = 1.0
PLANTING_SPECIES_CLASS = "shrub"
PLANTING_BED_DEPTH_M = (
    0.30  # soil laid over the existing ground; a default, confirm with a contractor
)
PLANTING_BED_DEPTH_TOLERANCE_M = 0.05  # assumed spread of the depth, for the low/high range
FENCE_HEIGHT_M = 1.8
FENCE_PANEL_M = 2.4  # default panel length; a default, confirm with a contractor
FENCE_FOLLOW = ("step", "rake")
FENCE_PANEL_MIN_M = 0.3  # shortest panel a request may ask for (bounds the work per fence)
FIRE_PIT_PAD_MARGIN_M = 0.3  # the implicit pad reaches this far past the pit; a default
PLANTER_LENGTH_M, PLANTER_WIDTH_M, PLANTER_HEIGHT_M = 2.0, 1.0, 0.4
BENCH_LENGTH_M, BENCH_WIDTH_M, BENCH_HEIGHT_M = 1.5, 0.5, 0.45
SHED_PAD_LENGTH_M, SHED_PAD_WIDTH_M = 3.0, 2.0
PLAY_AREA_LENGTH_M, PLAY_AREA_WIDTH_M = 4.0, 3.0
FENCE_DEFAULT_LENGTH_M = 3.0  # when a fence is placed by a click, not a drag
# Bounds, so a request cannot ask for work on a continent-sized object (nothing is sampled first).
OBJECT_MAX_VALUE_M = 100.0  # any numeric param
FENCE_MAX_LENGTH_M = 100.0
SIZE_TOLERANCE = 0.02  # a footprint's extent may differ from its size params by this share
CIRCLE_SEGMENTS = 32  # the fire pit circle is this many straight sides

_RECT = ("length_m", "width_m")
_PARAMS: dict[str, dict[str, Any]] = {
    "deck": {
        "length_m": DECK_LENGTH_M,
        "width_m": DECK_WIDTH_M,
        "top_m_above_ground": DECK_TOP_M_ABOVE_GROUND,
        "rail": DECK_RAIL_DEFAULT,
        "rail_height_m": DECK_RAIL_HEIGHT_M,
    },
    "pergola": {
        "length_m": PERGOLA_LENGTH_M,
        "width_m": PERGOLA_WIDTH_M,
        "height_m": PERGOLA_HEIGHT_M,
        "post_spacing_m": PERGOLA_POST_SPACING_M,
    },
    "fire_pit": {"diameter_m": FIRE_PIT_DIAMETER_M},
    "planting": {
        "length_m": PLANTING_LENGTH_M,
        "width_m": PLANTING_WIDTH_M,
        "species_class": PLANTING_SPECIES_CLASS,
        "mature_height_m": PLANTING_MATURE_HEIGHT_M,
    },
    "fence": {"height_m": FENCE_HEIGHT_M},
    "planter": {
        "length_m": PLANTER_LENGTH_M,
        "width_m": PLANTER_WIDTH_M,
        "height_m": PLANTER_HEIGHT_M,
    },
    "bench": {"length_m": BENCH_LENGTH_M, "width_m": BENCH_WIDTH_M, "height_m": BENCH_HEIGHT_M},
    "shed_pad": {"length_m": SHED_PAD_LENGTH_M, "width_m": SHED_PAD_WIDTH_M},
    "play_area": {"length_m": PLAY_AREA_LENGTH_M, "width_m": PLAY_AREA_WIDTH_M},
}
# Optional params: may be missing, and default_params never writes them, so drafts and goldens
# from before M4 stay byte-identical. A choice param holds one of the listed texts.
_OPTIONAL_PARAMS: dict[str, dict[str, Any]] = {
    "fence": {"follow": FENCE_FOLLOW, "panel_m": FENCE_PANEL_M},
}


class ObjectProvenance(BaseModel):
    """Source, method, date and status of an object, with the sigma of the ground under it."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    source: Literal["studio"]
    method: str = Field(min_length=1)
    acquired: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: Literal["designed"]
    sigma_v_m: float | None = Field(None, ge=0)  # None: no ground data under the object


@dataclass(frozen=True)
class DesignObject:
    id: str
    fid: int
    kind: str
    option: str
    heading_deg: float
    params: dict[str, dict[str, Any]]
    geometry: BaseGeometry
    provenance: ObjectProvenance
    studio_id: str | None = None


def default_params(kind: str) -> dict[str, dict[str, Any]]:
    """Every param of a kind at its named default, each marked `default`."""
    return {name: {"value": v, "source": "default"} for name, v in _PARAMS[kind].items()}


def params_problems(kind: str, params: dict[str, Any]) -> list[str]:
    """Why ``params`` is not a valid set for ``kind``; empty when it is."""
    problems: list[str] = []
    expected = _PARAMS[kind]
    optional = _OPTIONAL_PARAMS.get(kind, {})
    for name in params:
        if name not in expected and name not in optional:
            problems.append(f"`{name}` is not a {kind} param")
    for name, default in {**expected, **optional}.items():
        if name not in params:
            if name not in optional:
                problems.append(f"{kind} param `{name}` is missing")
            continue
        entry = params[name]
        if not isinstance(entry, dict) or set(entry) != {"value", "source"}:
            problems.append(f"{kind} param `{name}` must be {{value, source}}")
            continue
        if entry["source"] not in SOURCES:
            problems.append(f"{kind} param `{name}` source must be user-set or default")
        value = entry["value"]
        if isinstance(default, tuple):
            if value not in default:
                problems.append(f"{kind} param `{name}` must be one of {', '.join(default)}")
        elif isinstance(default, bool):
            if not isinstance(value, bool):
                problems.append(f"{kind} param `{name}` must be true or false")
        elif isinstance(default, str):
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{kind} param `{name}` must be text")
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            problems.append(f"{kind} param `{name}` must be a number")
        elif not math.isfinite(value):
            problems.append(f"{kind} param `{name}` must be finite")
        elif value <= 0:
            problems.append(f"{kind} param `{name}` must be positive")
        elif name == "panel_m" and value < FENCE_PANEL_MIN_M:
            problems.append(f"{kind} param `panel_m` must be at least {FENCE_PANEL_MIN_M:g}")
        elif value > OBJECT_MAX_VALUE_M:
            problems.append(f"{kind} param `{name}` must be at most {OBJECT_MAX_VALUE_M:g}")
    return problems


def fence_panels(length_m: float, panel_m: float) -> list[tuple[float, float]]:
    """(start, end) chainage of each panel along a fence: whole panels, then a short last one."""
    n = math.ceil(length_m / panel_m - 1e-9)
    return [(i * panel_m, min((i + 1) * panel_m, length_m)) for i in range(n)]


def pad_geometry(o: "DesignObject") -> BaseGeometry | None:
    """The implicit pad of an object, or None. A fire pit's pad is its circle plus a margin
    (a default); a shed pad and a play area are their own footprint."""
    if o.kind == "fire_pit":
        return o.geometry.buffer(FIRE_PIT_PAD_MARGIN_M, quad_segs=CIRCLE_SEGMENTS // 4)
    if o.kind in PAD_KINDS:
        return o.geometry
    return None


def normal_heading(deg: float) -> float:
    """Degrees clockwise from north in [0, 360)."""
    return deg % 360.0


def _value(params: dict[str, Any], name: str) -> float:
    return float(params[name]["value"])


def line_heading_deg(line: BaseGeometry) -> float:
    (x0, y0), (x1, y1) = line.coords[0][:2], line.coords[-1][:2]
    return normal_heading(math.degrees(math.atan2(x1 - x0, y1 - y0)))


def build_geometry(
    kind: str,
    x: float,
    y: float,
    heading_deg: float,
    params: dict[str, Any],
    end: tuple[float, float] | None = None,
) -> BaseGeometry:
    """The footprint of a new object centred at (x, y); a fence starts at (x, y) instead.

    A fence runs to ``end`` when given, else FENCE_DEFAULT_LENGTH_M along the heading.
    """
    if kind == FENCE:
        if end is None:
            h = math.radians(heading_deg)
            end = (
                x + FENCE_DEFAULT_LENGTH_M * math.sin(h),
                y + FENCE_DEFAULT_LENGTH_M * math.cos(h),
            )
        if math.dist((x, y), end) <= 0:
            raise ValueError("a fence has no length: the start and end points are the same")
        if math.dist((x, y), end) > FENCE_MAX_LENGTH_M:
            raise ValueError(f"a fence is at most {FENCE_MAX_LENGTH_M:g} m long")
        return LineString([(x, y), end])
    if kind == "fire_pit":
        r = _value(params, "diameter_m") / 2
        return Point(x, y).buffer(r, quad_segs=CIRCLE_SEGMENTS // 4)
    half_long, half_short = _value(params, "length_m") / 2, _value(params, "width_m") / 2
    h = math.radians(heading_deg)
    along, across = (math.sin(h), math.cos(h)), (math.cos(h), -math.sin(h))
    corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    ring = [
        (
            x + sl * half_long * along[0] + ss * half_short * across[0],
            y + sl * half_long * along[1] + ss * half_short * across[1],
        )
        for sl, ss in corners
    ]
    return Polygon(ring)


def extent_problems(kind: str, params: dict[str, Any], geometry: BaseGeometry) -> list[str]:
    """Why a footprint is not the size its params say (or a fence is too long); empty if it is.

    Turning keeps the size, so a footprint of any heading passes; a footprint that does not match
    its own `length_m`, `width_m` or `diameter_m` is refused before anything is sampled.
    """
    if kind == FENCE:
        length = geometry.length
        if length > FENCE_MAX_LENGTH_M:
            return [f"a fence is at most {FENCE_MAX_LENGTH_M:g} m long, this one is {length:.0f} m"]
        return []
    if kind == "fire_pit":
        wanted = _value(params, "diameter_m")
        x0, y0, x1, y1 = geometry.bounds
        got = max(x1 - x0, y1 - y0)
        if abs(got - wanted) > max(0.02, SIZE_TOLERANCE * wanted):
            return [f"footprint is {got:.2f} m across and does not match diameter_m {wanted:g}"]
        return []
    ring = list(geometry.minimum_rotated_rectangle.exterior.coords)
    sides = sorted((math.dist(ring[0], ring[1]), math.dist(ring[1], ring[2])), reverse=True)
    wanted_sides = sorted((_value(params, "length_m"), _value(params, "width_m")), reverse=True)
    if any(
        abs(g - w) > max(0.02, SIZE_TOLERANCE * w) for g, w in zip(sides, wanted_sides, strict=True)
    ):
        return [
            f"footprint is {sides[0]:.2f} x {sides[1]:.2f} m and does not match its length_m and "
            f"width_m ({wanted_sides[0]:g} x {wanted_sides[1]:g})"
        ]
    return []


def centre(geometry: BaseGeometry) -> tuple[float, float]:
    c = geometry.centroid
    return c.x, c.y


def move_geometry(geometry: BaseGeometry, x: float, y: float) -> BaseGeometry:
    """The same shape with its centre (the midpoint of a fence) at (x, y)."""
    cx, cy = centre(geometry)
    return affinity.translate(geometry, x - cx, y - cy)


def rotate_geometry(geometry: BaseGeometry, old_deg: float, new_deg: float) -> BaseGeometry:
    """Turn the shape clockwise about its centre by new - old degrees."""
    return affinity.rotate(geometry, -(new_deg - old_deg), origin=centre(geometry))
