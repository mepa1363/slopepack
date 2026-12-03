"""Offer the three starter layouts to a project that has nothing designed in an option yet.

The layouts come from `slopepack.starters` (deterministic ops, origin `template`). This module
only reads the lot's parcel, house footprints and ground surface and hands them over.
"""

import json
from datetime import date

from shapely.geometry import shape

from slopepack import starters
from slopepack.project import LotPaths
from slopepack.steps.check import _surface
from slopepack.studio import design, oplog
from slopepack.studio.core import StudioError
from slopepack.studio.engine import state


def _empty(draft: design.Draft, slot: str) -> bool:
    items = (draft.features, draft.objects, draft.stamps, draft.brushes, draft.plants)
    return not any(i.option == slot for group in items for i in group)


def offer(lot: LotPaths, slot: str, *, seed: int = 0, today: date | None = None) -> dict:
    """The starters for an option, and whether to offer them (the option is empty)."""
    current = state(lot)
    raw = (
        current["draft"]
        if "draft" in current
        else design.imported_options(lot)[0].model_dump(mode="json")
    )
    draft = design.read_draft(raw)
    create = slot not in draft.options
    if create and len(draft.options) >= 3:
        raise StudioError("no_slot", "There are already three options (A, B and C).")
    site = json.loads((lot.work / "site.json").read_text())
    surface, _ = _surface(lot)
    layouts = starters.layouts(
        shape(site["parcel"]["geometry"]),
        [shape(f["geometry"]) for f in site["footprints"]],
        surface,
        seed=seed,
        day=(today or date.today()).isoformat(),
        slot=slot,
        create=create,
        salt=oplog.digest(raw),
    )
    return {
        "option": slot,
        "offered": create or _empty(draft, slot),
        "label": "Ideas to start from. They are not checked against the rules yet.",
        "starters": [
            {
                "key": s.key,
                "title": s.title,
                "blurb": s.blurb,
                "reason": s.reason,
                "sha256": starters.ops_sha256(s.ops),
                "ops": list(s.ops),
            }
            for s in layouts
        ],
    }
