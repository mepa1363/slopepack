"""Chat edits are design ops (M1-07): each applying fixture compiles to a golden `batch`, the log
folds to the stored draft, and a refused message leaves the log alone."""

import json
import os
from pathlib import Path

import pytest
from tests.studio.test_chat import say
from tests.studio.test_chat_p4_goldens import SCENARIOS, run_scenario
from tests.studio.test_objects_endpoint import add_deck

from slopepack import design_ops
from slopepack.canonical import canonical_json
from slopepack.studio import design, engine

GOLDENS = Path(__file__).parent.parent / "fixtures" / "chat" / "ops"


def counter():
    n = iter(range(1, 1000))
    return lambda: f"{next(n):032x}"


def say_with_ids(lot, fixture, message, expected):
    return say(lot, fixture, message, expected=expected, new_op_id=counter())


@pytest.mark.parametrize(("fixture", "message", "with_deck"), SCENARIOS)
def test_each_applying_fixture_compiles_to_its_golden_batch(
    lot_at_2, fixture, message, with_deck
) -> None:
    lot = lot_at_2
    if with_deck:
        add_deck(lot)
    result, _ = say_with_ids(lot, fixture, message, 3 if with_deck else 2)
    assert result["outcome"] == "applied"
    log = design.design_state(lot)["log"]
    assert len(log) == 1 and log[0]["op"] == "batch" and log[0]["origin"] == "chat"
    path = GOLDENS / f"{fixture}.json"
    if os.environ.get("SLOPEPACK_UPDATE_GOLDENS") == "1":
        path.write_text(json.dumps(log[0], indent=2, sort_keys=True) + "\n")
    assert log[0] == json.loads(path.read_text())


@pytest.mark.parametrize(("fixture", "message", "with_deck"), SCENARIOS)
def test_the_log_replays_to_the_stored_draft_and_matches_p4(
    lot_at_2, fixture, message, with_deck
) -> None:
    lot = lot_at_2
    run_scenario(lot, fixture, message, with_deck)
    view = design.design_state(lot)
    doc = view["base"]
    for op in view["log"]:
        doc = design_ops.apply(doc, op)
    assert canonical_json(doc) == canonical_json(view["draft"])
    assert view["draft"] == engine.state(lot)["draft"]


def test_a_chat_edit_after_another_appends_one_batch_each(lot_at_2) -> None:
    lot = lot_at_2
    say_with_ids(lot, "add_deck_sizes", "Add a deck 5 by 4 m", 2)
    ops = iter(range(100, 200))
    say(
        lot, "move_north", "move the deck 3 m north", expected=3,
        new_op_id=lambda: f"{next(ops):032x}",
    )  # fmt: skip
    view = design.design_state(lot)
    assert [op["op"] for op in view["log"]] == ["batch", "batch"]
    doc = view["base"]
    for op in view["log"]:
        doc = design_ops.apply(doc, op)
    assert canonical_json(doc) == canonical_json(view["draft"])


@pytest.mark.parametrize(
    ("fixture", "message"),
    [
        ("ungrounded", "make the deck wider"),
        ("two_ops_one_bad", "add a fire pit and widen the deck"),
        ("unknown_ref", "move deck 9 north"),
        ("clarify", "do the thing"),
    ],
)
def test_a_refused_message_leaves_the_log_and_the_draft_alone(lot_at_2, fixture, message) -> None:
    lot = lot_at_2
    add_deck(lot)
    before = design.design_state(lot)
    result, _ = say(lot, fixture, message, expected=3)
    assert result["outcome"] == "refused"
    after = design.design_state(lot)
    assert (after["log"], after["draft"], after["revision"]) == (
        before["log"],
        before["draft"],
        before["revision"],
    )


def test_compiled_chat_values_never_claim_a_user_source(lot_at_2) -> None:
    lot = lot_at_2
    say_with_ids(lot, "add_deck_sizes", "Add a deck 5 by 4 m", 2)
    (batch,) = design.design_state(lot)["log"]
    (leaf,) = batch["ops"]
    sources = {n: v["src"] for n, v in leaf["values"].items()}
    assert sources["length_m"] == sources["width_m"] == "text"
    assert leaf["values"]["length_m"]["text"] and "user" not in sources.values()
    assert sources["top_m_above_ground"] == "default"
