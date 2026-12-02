"""Studio edits of design objects: add, move, rotate, delete (ADR 0023, homeowner P2).

Studio only says where (a projected point) and which kind. The footprint comes from the engine's
named default dimensions (`slopepack.objects`), the ground sigma under it from the terrain surface,
and the checks from the check step, all in one transaction with the draft change: the edit and its
checks are published together at the next revision, or rolled back with nothing changed.
"""

from collections.abc import Callable
from datetime import date

from shapely.geometry import box, mapping, shape

from slopepack import objects as design_objects
from slopepack.object_checks import sample_ground
from slopepack.options import refuse_unsaved_edits
from slopepack.project import LotPaths
from slopepack.steps.check import _surface
from slopepack.studio.core import Job, StudioError, Transaction, trusted
from slopepack.studio.design import (
    MAX_HISTORY,
    Draft,
    DraftObject,
    Slot,
    assert_options_source,
    checked_publish,
    imported_options,
    options_signature,
    read_draft,
    rules_file,
)
from slopepack.studio.engine import (
    engine_errors,
    preview_pack,
    require_revision,
    require_spatial_surface,
    save_preview,
)

NO_OPTION = "Choose or add an option first: objects belong to an option."


def _provenance(kind: str, geometry, surface, today: date, method: str | None = None) -> dict:
    sigma = sample_ground(surface, geometry).sigma
    dims = (
        "a line from the dragged points or the default length"
        if kind == design_objects.FENCE
        else "named default dimensions"
    )
    return {
        "source": "studio",
        "method": method
        or f"Placed on the terrain by clicking in Studio. Footprint from {dims}; no "
        "dimension was typed or measured. sigma_v_m is the vertical sigma of the ground under it.",
        "acquired": today.isoformat(),
        "status": "designed",
        "sigma_v_m": None if sigma is None else round(sigma, 4),
    }


def _require_near_terrain(geometry, surface) -> None:
    """Refuse a footprint that does not touch the terrain's extent, before sampling the ground."""
    t, (rows, cols) = surface.transform, surface.z.shape
    x0, y1 = t.c, t.f
    extent = box(x0, y1 - rows * surface.cell, x0 + cols * surface.cell, y1)
    if not extent.intersects(geometry):
        raise StudioError(
            "outside_terrain",
            "That place is outside the site terrain. Place the object on the yard.",
        )


def _object_dict(
    object_id: str,
    kind: str,
    option: str,
    geometry,
    heading: float,
    params: dict,
    surface,
    today,
    method: str | None = None,
) -> dict:
    return {
        "id": object_id,
        "kind": kind,
        "option": option,
        "geometry_projected": mapping(geometry),
        "heading_deg": heading,
        "params": params,
        "status": "designed",
        "provenance": _provenance(kind, geometry, surface, today, method),
    }


def _edit(
    lot: LotPaths,
    job: Job,
    expected: int,
    change: Callable[[Draft, object], Draft],
    *,
    action: str,
) -> dict:
    """Apply ``change`` to the draft, then check and publish at revision expected + 1."""
    trusted(lot)
    current = require_revision(lot, expected)
    fused, surface_fingerprint = require_spatial_surface(lot, current)
    with engine_errors():
        surface, _ = _surface(lot, fused)
    original = (
        current["draft"] if "draft" in current else imported_options(lot)[0].model_dump(mode="json")
    )
    updated = change(read_draft(original), surface)
    undo = [*current.get("undo", []), original][-MAX_HISTORY:]
    changes = {
        "revision": expected + 1,
        "draft": updated.model_dump(mode="json"),
        "undo": undo,
        "redo": [],
    }
    if not updated.objects and not any(f.kind == "terrace" for f in updated.features):
        return _publish_without_design(lot, job, current, changes, fused, surface_fingerprint)
    result = checked_publish(
        lot, job, current, updated, fused, surface_fingerprint, expected + 1, changes
    )
    return {**result, "action": action}


def _publish_without_design(
    lot: LotPaths, job: Job, current: dict, changes: dict, fused: bool, surface_fingerprint: str
) -> dict:
    """The last object (and no terrace) is gone: there is nothing to check. Remove the options
    file and the check outputs together, so the pack and the checks never disagree."""
    with engine_errors(), Transaction(lot) as txn:
        assert_options_source(lot, current)  # the same two refusals checked_publish makes
        refuse_unsaved_edits(lot.root / "options.gpkg")
        (lot.root / "options.gpkg").unlink(missing_ok=True)
        for name in ("checks.json", "options.json", "check_surface.sha256"):
            (lot.work / name).unlink(missing_ok=True)
        job.step(
            "Prepare design preview", lambda: preview_pack(lot, fused=fused, rules=rules_file(lot))
        )
        preview = save_preview(lot)
        txn.publish(
            job,
            {
                **current,
                **changes,
                "check_fingerprint": None,
                "surface_fingerprint": surface_fingerprint,
                "preview_id": preview,
                "check_preview_id": preview,
                "feature_map": {},
                "source_options_sha": options_signature(lot),
            },
        )
    return {"check_revision": None, "feature_map": {}, "action": "delete"}


def add_object(
    lot: LotPaths,
    job: Job,
    expected: int,
    *,
    kind: str,
    option: str,
    x: float,
    y: float,
    heading_deg: float = 0.0,
    end: tuple[float, float] | None = None,
    object_id: str,
    today: date | None = None,
) -> dict:
    day = today or date.today()

    def change(draft: Draft, surface) -> Draft:
        if option not in draft.options:
            raise StudioError("no_option", NO_OPTION)
        params = design_objects.default_params(kind)
        try:
            geometry = design_objects.build_geometry(kind, x, y, heading_deg, params, end)
        except ValueError as err:
            raise StudioError("invalid", str(err)) from err
        _require_near_terrain(geometry, surface)
        if kind == design_objects.FENCE:
            heading_deg_ = design_objects.line_heading_deg(geometry)
        else:
            heading_deg_ = design_objects.normal_heading(heading_deg)
        placed = _object_dict(object_id, kind, option, geometry, heading_deg_, params, surface, day)
        data = draft.model_dump(mode="json")
        data["objects"].append(placed)
        return Draft.model_validate(data)

    return _edit(lot, job, expected, change, action="add")


def _find(draft: Draft, object_id: str) -> DraftObject:
    found = next((o for o in draft.objects if o.id == object_id), None)
    if found is None:
        raise StudioError("no_object", "That object is not in this design.", status=404)
    return found


def update_object(
    lot: LotPaths,
    job: Job,
    expected: int,
    object_id: str,
    *,
    x: float | None = None,
    y: float | None = None,
    heading_deg: float | None = None,
    today: date | None = None,
) -> dict:
    """Move an object so its centre is at (x, y), and/or turn it to ``heading_deg``."""
    day = today or date.today()

    def change(draft: Draft, surface) -> Draft:
        old = _find(draft, object_id)
        geometry = shape(old.geometry_projected.model_dump(mode="json"))
        heading = old.heading_deg
        if heading_deg is not None:
            new = design_objects.normal_heading(heading_deg)
            geometry = design_objects.rotate_geometry(geometry, heading, new)
            heading = new
        if x is not None and y is not None:
            geometry = design_objects.move_geometry(geometry, x, y)
        _require_near_terrain(geometry, surface)
        if old.kind == design_objects.FENCE:
            heading = design_objects.line_heading_deg(geometry)
        moved = _object_dict(
            old.id, old.kind, old.option, geometry, heading, old.params, surface, day,
            old.provenance.method,
        )  # fmt: skip
        objs = [moved if o.id == object_id else o.model_dump(mode="json") for o in draft.objects]
        return Draft.model_validate({**draft.model_dump(mode="json"), "objects": objs})

    return _edit(lot, job, expected, change, action="update")


def remove_object(lot: LotPaths, job: Job, expected: int, object_id: str) -> dict:
    def change(draft: Draft, _surface) -> Draft:
        _find(draft, object_id)
        if any(p.bed_id == object_id for p in draft.plants):
            raise StudioError("bed_in_use", "Remove the plants in this bed first.", status=409)
        keep = [o.model_dump(mode="json") for o in draft.objects if o.id != object_id]
        return Draft.model_validate({**draft.model_dump(mode="json"), "objects": keep})

    return _edit(lot, job, expected, change, action="delete")


def edit_objects(
    lot: LotPaths,
    job: Job,
    expected: int,
    change: Callable[[Draft, object], Draft],
    *,
    action: str,
) -> dict:
    """Apply any draft change (several objects, an option) with the checks, in one transaction."""
    return _edit(lot, job, expected, change, action=action)


__all__ = ["Slot", "add_object", "edit_objects", "remove_object", "update_object"]
