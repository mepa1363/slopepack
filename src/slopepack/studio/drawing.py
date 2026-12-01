"""Studio turns a freehand stroke into a design object (ADR 0024, homeowner P3).

The viewer raycasts the pen onto the terrain and sends the hits as EPSG:2955 points. Everything
else happens here, in doubles: the stroke is cleaned by `slopepack.drawing`, the house frame and the
things to snap to come from the lot's site data and the draft, and the result is stored as a P2
object with the same checks as any other. The edit and its checks are published together.
The cleaned shape is recomputed from the raw stroke on the server, never taken from the client.
"""

import json
from datetime import date

from shapely.geometry import mapping, shape

from slopepack import drawing
from slopepack import objects as design_objects
from slopepack.object_checks import sample_ground
from slopepack.project import LotPaths
from slopepack.studio.core import Job, StudioError
from slopepack.studio.design import (
    Draft,
    imported_options,
    read_draft,
)
from slopepack.studio.engine import require_revision
from slopepack.studio.objects import NO_OPTION, _edit

OBJECT_NAMES = {
    "deck": "an existing deck",
    "pergola": "an existing pergola",
    "fire_pit": "an existing fire pit",
    "planting": "an existing planting bed",
    "fence": "an existing fence",
}


def _draft(lot: LotPaths, current: dict) -> Draft:
    original = (
        current["draft"] if "draft" in current else imported_options(lot)[0].model_dump(mode="json")
    )
    return read_draft(original)


def _site(lot: LotPaths) -> dict:
    path = lot.work / "site.json"
    if not path.is_file():
        raise StudioError("no_site", "Build the project first: the lot's outline is missing.")
    return json.loads(path.read_text())


def frame_and_references(
    lot: LotPaths, draft: Draft, option: str
) -> tuple[drawing.HouseFrame | None, list[drawing.Reference]]:
    """The house frame, and the lot line, house walls and other objects a corner may attach to."""
    site = _site(lot)
    footprints = [shape(f["geometry"]) for f in site.get("footprints", [])]
    references = [drawing.Reference("the lot line", shape(site["parcel"]["geometry"]))]
    references += [drawing.Reference("the house wall", g) for g in footprints]
    for o in draft.objects:
        if o.option == option:
            geometry = shape(o.geometry_projected.model_dump(mode="json"))
            references.append(drawing.Reference(OBJECT_NAMES[o.kind], geometry))
    return drawing.house_frame(footprints), references


STROKE_MARGIN_M = 100.0  # a stroke further than this from the lot is not a sketch of it (assumed)


def _near_the_lot(lot: LotPaths, stroke: list[tuple[float, float]]) -> None:
    west, south, east, north = shape(_site(lot)["parcel"]["geometry"]).bounds
    m = STROKE_MARGIN_M
    if any(not (west - m <= x <= east + m and south - m <= y <= north + m) for x, y in stroke):
        raise StudioError(
            "invalid_drawing",
            f"Draw on or within {m:g} m of the lot. Part of that stroke is further.",
        )


def _clean(
    lot: LotPaths,
    draft: Draft,
    option: str,
    stroke: list[tuple[float, float]],
    cleanup: bool,
    want: str | None,
) -> drawing.CleanResult:
    _near_the_lot(lot, stroke)
    frame, references = frame_and_references(lot, draft, option)
    try:
        return drawing.clean_stroke(
            stroke,
            frame=frame,
            references=references,
            want=want,  # type: ignore[arg-type]
            cleanup=cleanup,
        )
    except drawing.DrawingError as err:
        raise StudioError("invalid_drawing", str(err)) from err


def preview(
    lot: LotPaths,
    expected: int,
    *,
    option: str,
    stroke: list[tuple[float, float]],
    cleanup: bool,
) -> dict:
    """Clean a stroke and report what changed. Reads the draft; changes nothing."""
    current = require_revision(lot, expected)
    draft = _draft(lot, current)
    if option not in draft.options:
        raise StudioError("no_option", NO_OPTION)
    result = _clean(lot, draft, option, stroke, cleanup, None)
    return {
        "geometry": mapping(result.geometry),
        "closed": result.closed,
        "allowed_kinds": list(result.allowed_kinds),
        "report": result.report.to_dict(),
    }


def _drawn_params(kind: str, geometry) -> tuple[dict, float]:
    """Params for a drawn footprint, and its heading. Sizes come from the drawing and say
    `user-set`; every other param stays a named default."""
    params = design_objects.default_params(kind)
    if kind == design_objects.FENCE:
        return params, design_objects.line_heading_deg(geometry)
    size = drawing.drawn_size(geometry)
    drawn = {
        "fire_pit": {"diameter_m": size.diameter_m},
        "deck": {"length_m": size.length_m, "width_m": size.width_m},
        "pergola": {"length_m": size.length_m, "width_m": size.width_m},
        "planting": {"length_m": size.length_m, "width_m": size.width_m},
    }[kind]
    for name, value in drawn.items():
        params[name] = {"value": value, "source": "user-set"}
    return params, size.heading_deg


def add_drawn_object(
    lot: LotPaths,
    job: Job,
    expected: int,
    *,
    kind: str,
    option: str,
    stroke: list[tuple[float, float]],
    cleanup: bool,
    object_id: str,
    today: date | None = None,
) -> dict:
    """Store a drawn shape as an object of ``kind`` and check it, at revision expected + 1."""
    day = today or date.today()
    want = "line" if kind == design_objects.FENCE else "polygon"

    def change(draft: Draft, surface) -> Draft:
        if option not in draft.options:
            raise StudioError("no_option", NO_OPTION)
        result = _clean(lot, draft, option, stroke, cleanup, want)
        params, heading = _drawn_params(kind, result.geometry)
        sigma = sample_ground(surface, result.geometry).sigma
        report = result.report
        method = (
            "Drawn freehand on the terrain in Studio (ADR 0024). "
            f"{report.headline} "
            + " ".join(c.words for c in report.corrections)
            + " Length and width are those of the drawn shape's bounding rectangle (a diameter, "
            "for a fire pit, is the larger east-west or north-south extent); other values are "
            "named "
            "defaults. "
            "sigma_v_m is the vertical sigma of the ground under it."
        ).replace("  ", " ")
        placed = {
            "id": object_id,
            "kind": kind,
            "option": option,
            "geometry_projected": mapping(result.geometry),
            "heading_deg": design_objects.normal_heading(heading),
            "params": params,
            "status": "designed",
            "provenance": {
                "source": "studio",
                "method": method,
                "acquired": day.isoformat(),
                "status": "designed",
                "sigma_v_m": None if sigma is None else round(sigma, 4),
            },
        }
        data = draft.model_dump(mode="json")
        data["objects"].append(placed)
        return Draft.model_validate(data)

    return _edit(lot, job, expected, change, action="add")


__all__ = ["add_drawn_object", "frame_and_references", "preview"]
