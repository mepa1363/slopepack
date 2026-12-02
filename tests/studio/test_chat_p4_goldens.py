"""What the P4 chat code (ADR 0025) produced for each applying fixture, kept as golden JSON.

The goldens were written from the code as it was before chat was split into compile + apply (M1-07).
`SLOPEPACK_UPDATE_GOLDENS=1` rewrites them; a normal run only compares. Since the split the draft is
made by `design_ops.apply`, and one thing differs on purpose: an op carries no ground sigma, so an
added object's `provenance.sigma_v_m` is null (the checks sample the ground themselves). The goldens
keep the P4 value; the comparison sets it aside.
"""

import json
import os
from pathlib import Path

import pytest
from tests.studio.test_chat import objects_of, say
from tests.studio.test_objects_endpoint import add_deck

GOLDENS = Path(__file__).parent.parent / "fixtures" / "chat" / "p4"

# fixture, message, whether a deck exists first
SCENARIOS = [
    ("add_deck_default", "Put a deck off the back door, big enough for a table", False),
    ("add_deck_sizes", "Add a deck 5 by 4 m", False),
    ("add_fire_pit", "add a fire pit next to the deck", True),
    ("move_north", "move the deck 3 m north", True),
    ("widen_feet", "make the deck 2 feet wider", True),
    ("shrink_by_feet", "make the deck 2 feet narrower", True),
    ("remove_deck", "remove the deck", True),
]


def run_scenario(lot, fixture: str, message: str, with_deck: bool) -> dict:
    if with_deck:
        add_deck(lot)
    result, _ = say(lot, fixture, message, expected=3 if with_deck else 2)
    assert result["outcome"] == "applied"
    return {"text": result["text"], "objects": objects_of(lot)}


def without_sigma(objects: list[dict]) -> list[dict]:
    return [{**o, "provenance": {**o["provenance"], "sigma_v_m": None}} for o in objects]


@pytest.mark.parametrize(("fixture", "message", "with_deck"), SCENARIOS)
def test_the_chat_edit_matches_its_p4_golden(lot_at_2, fixture, message, with_deck) -> None:
    got = run_scenario(lot_at_2, fixture, message, with_deck)
    path = GOLDENS / f"{fixture}.json"
    if os.environ.get("SLOPEPACK_UPDATE_GOLDENS") == "1":
        path.write_text(json.dumps(got, indent=2, sort_keys=True) + "\n")
    want = json.loads(path.read_text())
    assert got["text"] == want["text"]
    assert without_sigma(got["objects"]) == without_sigma(want["objects"])
