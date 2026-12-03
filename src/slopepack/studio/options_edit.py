"""Create, duplicate, rename and delete a design option (A, B or C), homeowner P4.

Every change goes through the same transaction as an object edit, so the checks and the
per-option summary are recomputed and published with it, or nothing changes.
"""

from collections.abc import Callable
from uuid import uuid4

from slopepack.project import LotPaths
from slopepack.studio.core import Job, StudioError
from slopepack.studio.design import Draft, Slot
from slopepack.studio.objects import edit_objects

SLOTS: tuple[Slot, ...] = ("A", "B", "C")
NO_SLOT = "There are already three options (A, B and C). Delete one first."


def free_slot(draft: Draft) -> Slot | None:
    return next((s for s in SLOTS if s not in draft.options), None)


def _require(draft: Draft, slot: str) -> None:
    if slot not in draft.options:
        raise StudioError("no_option", f"Option {slot} does not exist.", status=404)


def create_option(
    lot: LotPaths,
    job: Job,
    expected: int,
    *,
    name: str | None = None,
    duplicate_of: Slot | None = None,
    new_id: Callable[[], str] = lambda: uuid4().hex,
) -> dict:
    created: list[Slot] = []

    def change(draft: Draft, _surface) -> Draft:
        slot = free_slot(draft)
        if slot is None:
            raise StudioError("no_slot", NO_SLOT, status=409)
        data = draft.model_dump(mode="json")
        label = name or f"Option {slot}"
        if duplicate_of is not None:
            _require(draft, duplicate_of)
            label = name or f"{draft.options[duplicate_of]} copy"[:256]
            copied: dict[str, str] = {}
            for kind in ("features", "objects", "stamps", "brushes", "plants"):
                for item in [i for i in data[kind] if i.get("option") == duplicate_of]:
                    copied[item["id"]] = new_id()
                    data[kind].append({**item, "id": copied[item["id"]], "option": slot})
            for plant in data["plants"]:
                if plant["option"] == slot and plant.get("bed_id") in copied:
                    plant["bed_id"] = copied[plant["bed_id"]]
        data["options"][slot] = label
        created.append(slot)
        return Draft.model_validate(data)

    result = edit_objects(lot, job, expected, change, action="option")
    return {**result, "slot": created[0]}


def rename_option(lot: LotPaths, job: Job, expected: int, slot: Slot, name: str) -> dict:
    def change(draft: Draft, _surface) -> Draft:
        _require(draft, slot)
        data = draft.model_dump(mode="json")
        data["options"][slot] = name
        return Draft.model_validate(data)

    return edit_objects(lot, job, expected, change, action="option")


def delete_option(lot: LotPaths, job: Job, expected: int, slot: Slot) -> dict:
    def change(draft: Draft, _surface) -> Draft:
        _require(draft, slot)
        data = draft.model_dump(mode="json")
        del data["options"][slot]
        for kind in ("features", "objects", "stamps", "brushes", "plants"):
            data[kind] = [i for i in data[kind] if i.get("option") != slot]
        return Draft.model_validate(data)

    return edit_objects(lot, job, expected, change, action="option")
