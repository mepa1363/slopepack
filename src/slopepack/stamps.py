"""Grading stamps and concept brushes in the design document (spec 5.1, ADR 0029).

One param table per kind, mirrored by `viewer/src/yard/doc/stamps.ts`; the fixture
`tests/fixtures/yard/ops/stamp_params.json` keeps the two equal. Nothing here reads files or the
terrain. Every param is stored `{value, source}`; defaults are written into the item when the op
is applied (source `default`), never filled in on read, so an old design's numbers cannot change
by a later change to a default.
"""

from collections.abc import Sequence
from typing import Any

from slopepack.objects import SOURCES

TERRACE = "terrace"
PATH = "path"
BERM = "berm"
STEPS = "steps"
BRUSH = "concept_brush"
LINE_KINDS = (PATH, BERM, STEPS)  # a centreline; a wall stamp is not one of these

MAX_EDGES = 80  # terrace outline edges; also the length of `edges` (the schema's text limit)
MAX_STORED_EDGES = 499  # a patio drawn before M3-11a may have up to 499 edges; it is kept as it is
MAX_STAMPS = 100
DEFAULT_BATTER_RATIO = 3.0  # H:V
MAX_BATTER_RATIO = 100.0
EDGE_LETTERS = "wb"  # w = retaining wall, b = batter (gentle slope)
DEFAULT_EDGE = "w"

DEFAULT_PATH_WIDTH_M = 1.0
DEFAULT_PATH_CROSS_PCT = 2.0
MAX_PATH_WIDTH_M = 20.0
MAX_SLOPE_PCT = 100.0
DEFAULT_BERM_HEIGHT_M = 0.5
DEFAULT_BERM_WIDTH_M = 2.0
MAX_BERM_HEIGHT_M = 5.0
MAX_BERM_WIDTH_M = 20.0
DEFAULT_STEP_RISER_M = 0.17  # the placeholder rule's working value, not a confirmed riser
DEFAULT_STEP_TREAD_M = 0.30
DEFAULT_STEP_WIDTH_M = 1.0  # as built; the spec table's 1.2 is not this default
DEFAULT_STEP_LANDING_N = 0  # as built: no landings
MAX_RISER_M = 1.0
MAX_TREAD_M = 2.0
MAX_STEP_WIDTH_M = 5.0
MAX_LANDING_N = 100

BRUSH_MODES = ("raise", "lower")  # `smooth` is deferred (refused as not_implemented)
MAX_BRUSH_RADIUS_M = 20.0
MAX_BRUSH_STRENGTH_M = 5.0
MAX_BRUSH_POINTS = 500  # one stroke, and one line stamp (the op schema's LineString cap)
MAX_BRUSHES = 300
MAX_BRUSH_POINTS_TOTAL = 50_000

LEVEL_MIN, LEVEL_MAX = -1000.0, 10_000.0  # exclusive

PARAMS: dict[str, dict[str, str]] = {
    TERRACE: {"level_m": "number", "edges": "text", "batter_ratio": "number"},
    PATH: {"width_m": "number", "max_cross_slope_pct": "number", "regrade": "bool"},
    BERM: {"height_m": "number", "width_m": "number"},
    STEPS: {
        "max_riser_m": "number",
        "tread_m": "number",
        "width_m": "number",
        "landing_every_n": "number",
    },
    BRUSH: {"mode": "text", "radius_m": "number", "strength_m": "number"},
}
SIMPLIFY = "Simplify the outline: a terrace has at most 80 edges."


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _in_range(value: Any, limit: float) -> bool:
    return _number(value) and 0 < value <= limit


def value_problem(kind: str, name: str, value: Any, strict: bool = True) -> str | None:
    """Why `value` is not allowed for param `name` of `kind`, or None. Range and type only.
    `strict` is the limit for new work; a stored terrace may keep up to 499 edges."""
    if kind == TERRACE:
        if name == "level_m":
            ok = _number(value) and LEVEL_MIN < value < LEVEL_MAX
            return None if ok else "`level_m` must be a number from -1000 to 10000."
        if name == "edges":
            ok = (
                isinstance(value, str)
                and 1 <= len(value) <= (MAX_EDGES if strict else MAX_STORED_EDGES)
                and all(c in EDGE_LETTERS for c in value)
            )
            return None if ok else "`edges` is one letter per edge: w (wall) or b (batter)."
        ok = _number(value) and 0 < value <= MAX_BATTER_RATIO
        return None if ok else "`batter_ratio` must be a number above 0 and at most 100."
    if kind == PATH:
        if name == "regrade":
            return None if isinstance(value, bool) else "`regrade` must be true or false."
        limit = MAX_PATH_WIDTH_M if name == "width_m" else MAX_SLOPE_PCT
        if _in_range(value, limit):
            return None
        return f"`{name}` must be a number above 0 and at most {limit:g}."
    if kind == BERM:
        if name == "height_m":
            ok = _number(value) and value != 0 and abs(value) <= MAX_BERM_HEIGHT_M
            return None if ok else "`height_m` must be a number other than 0, from -5 to 5."
        if _in_range(value, MAX_BERM_WIDTH_M):
            return None
        return "`width_m` must be a number above 0 and at most 20."
    if kind == STEPS:
        if name == "landing_every_n":
            ok = _number(value) and float(value) == int(value) and 0 <= value <= MAX_LANDING_N
            return None if ok else "`landing_every_n` must be a whole number from 0 to 100."
        limit = {
            "max_riser_m": MAX_RISER_M,
            "tread_m": MAX_TREAD_M,
            "width_m": MAX_STEP_WIDTH_M,
        }[name]
        if _in_range(value, limit):
            return None
        return f"`{name}` must be a number above 0 and at most {limit:g}."
    if name == "mode":
        ok = isinstance(value, str) and value in BRUSH_MODES
        return None if ok else "`mode` must be raise or lower."
    limit = MAX_BRUSH_RADIUS_M if name == "radius_m" else MAX_BRUSH_STRENGTH_M
    ok = _number(value) and 0 < value <= limit
    return None if ok else f"`{name}` must be a number above 0 and at most {limit:g}."


def edge_count(ring: Sequence[Any]) -> int:
    return len(ring) - 1


def outline_problems(geometry: dict, strict: bool = True) -> list[str]:
    """Problems with a terrace outline alone: one closed ring of at most 80 edges (499 when
    stored by an older version and left as it is)."""
    rings = geometry["coordinates"]
    if len(rings) != 1:
        return ["A terrace outline is one ring without holes."]
    ring = rings[0]
    if len(ring) < 4 or list(ring[0]) != list(ring[-1]):
        return ["A terrace outline must be a closed ring."]
    if edge_count(ring) > (MAX_EDGES if strict else MAX_STORED_EDGES):
        return [SIMPLIFY]
    return []


def terrace_problems(params: dict[str, dict], geometry: dict, strict: bool = True) -> list[str]:
    """Problems with a terrace stamp: the outline, then one `edges` letter for each edge."""
    if problems := outline_problems(geometry, strict):
        return problems
    edges = params.get("edges", {}).get("value")
    if isinstance(edges, str) and len(edges) != edge_count(geometry["coordinates"][0]):
        return ["`edges` needs one letter for each edge of the outline."]
    return []


def line_problems(geometry: dict) -> list[str]:
    """Problems with a path, berm or steps centreline: a line of 2 to 500 points."""
    if geometry.get("type") != "LineString":
        return ["A path, berm or steps stamp is a line."]
    coords = geometry["coordinates"]
    if not 2 <= len(coords) <= MAX_BRUSH_POINTS:
        return [f"A line stamp has 2 to {MAX_BRUSH_POINTS} points."]
    return []


def params_problems(kind: str, params: dict[str, dict], geometry: dict) -> list[str]:
    """Every problem with a stored stamp or brush: names, `{value, source}` form, ranges. The
    stored form is lenient about outline size (see MAX_STORED_EDGES); ops are strict."""
    table = PARAMS[kind]
    problems: list[str] = []
    required = ("level_m", "edges", "batter_ratio") if kind == TERRACE else tuple(table)
    if set(params) != set(required):
        return [f"A {kind} has exactly these params: {', '.join(required)}."]
    for name, entry in params.items():
        if (
            not isinstance(entry, dict)
            or set(entry) != {"value", "source"}
            or entry["source"] not in SOURCES
        ):
            problems.append(f"`{name}` must be {{value, source}}.")
        elif message := value_problem(kind, name, entry["value"], strict=False):
            problems.append(message)
    if problems:
        return problems
    if kind == TERRACE:
        return terrace_problems(params, geometry, strict=False)
    if kind == BRUSH:
        if not 2 <= len(geometry["coordinates"]) <= MAX_BRUSH_POINTS:
            return [f"A brush stroke has 2 to {MAX_BRUSH_POINTS} points."]
        return []
    return line_problems(geometry)


def default_terrace_params(ring_edges: int) -> dict[str, dict]:
    """The params a new terrace gets when the op leaves them out, labelled `default`."""
    return {
        "edges": {"value": DEFAULT_EDGE * ring_edges, "source": "default"},
        "batter_ratio": {"value": DEFAULT_BATTER_RATIO, "source": "default"},
    }
