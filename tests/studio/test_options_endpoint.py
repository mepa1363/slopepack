"""Studio options: create, duplicate, rename, delete. Checks and summary stay current."""

import json

import pytest
from tests.studio.test_objects_endpoint import DECK, add_deck, job, lot_at_2  # noqa: F401

from slopepack.studio import design, engine, options_edit
from slopepack.studio.core import StudioError, studio_dir
from slopepack.studio.server import OptionCreateRequest, OptionRenameRequest


def checked_options(lot) -> dict[str, dict]:
    state = engine.state(lot)
    pack = studio_dir(lot) / "previews" / state["check_preview_id"] / "pack.json"
    return {o["option"]: o for o in json.loads(pack.read_bytes())["checks"]["options"]}


def test_duplicate_copies_the_objects_with_new_ids_and_checks_both(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    ids = iter(["b" * 32])
    result = options_edit.create_option(
        lot, job(lot), 3, duplicate_of="A", new_id=lambda: next(ids)
    )
    assert result["slot"] == "B" and engine.state(lot)["revision"] == 4
    draft = engine.state(lot)["draft"]
    assert draft["options"] == {"A": "Deck", "B": "Deck copy"}
    assert sorted((o["option"], o["id"]) for o in draft["objects"]) == [
        ("A", DECK),
        ("B", "b" * 32),
    ]
    assert design.checks(lot)["status"] == "current"
    options = checked_options(lot)
    for slot in "AB":
        summary = options[slot]["summary"]
        assert summary["usable_area_m2"]["value"] == pytest.approx(17.28)
        assert summary["soil_to_add_m3"]["value"] == 0.0
        assert summary["checks"]["passed"]["value"] > 0


def test_a_fourth_option_is_refused_and_a_new_one_takes_the_first_free_slot(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    assert options_edit.create_option(lot, job(lot), 3, name="Patio")["slot"] == "B"
    assert options_edit.create_option(lot, job(lot), 4)["slot"] == "C"
    with pytest.raises(StudioError) as err:
        options_edit.create_option(lot, job(lot), 5)
    assert (err.value.code, err.value.status) == ("no_slot", 409)
    assert engine.state(lot)["draft"]["options"] == {"A": "Deck", "B": "Patio", "C": "Option C"}
    options_edit.delete_option(lot, job(lot), 5, "B")
    assert options_edit.create_option(lot, job(lot), 6)["slot"] == "B"


def test_rename_and_delete_keep_the_checks_current(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    options_edit.create_option(lot, job(lot), 3, duplicate_of="A")
    options_edit.rename_option(lot, job(lot), 4, "B", "Shady")
    assert engine.state(lot)["draft"]["options"]["B"] == "Shady"
    assert design.checks(lot)["status"] == "current"
    options_edit.delete_option(lot, job(lot), 5, "B")
    draft = engine.state(lot)["draft"]
    assert draft["options"] == {"A": "Deck"} and len(draft["objects"]) == 1
    assert set(checked_options(lot)) == {"A"}
    with pytest.raises(StudioError) as err:
        options_edit.rename_option(lot, job(lot), 6, "C", "x")
    assert err.value.code == "no_option"


def test_requests_refuse_extra_fields_and_bad_slots() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        OptionCreateRequest.model_validate({"expected_revision": 1, "duplicate_of": "D"})
    with pytest.raises(ValidationError):
        OptionRenameRequest.model_validate({"expected_revision": 1, "name": "x", "slot": "A"})
