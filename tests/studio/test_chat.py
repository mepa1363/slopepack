"""Chat edits (ADR 0025): a fake provider returns recorded-shape fixtures; no network, no key."""

import json
import re
from pathlib import Path

import pytest
from shapely.geometry import shape
from tests.studio.test_objects_endpoint import DAY, DECK, add_deck, job, lot_at_2  # noqa: F401

from slopepack.options import load_options
from slopepack.sources import llm
from slopepack.studio import chat, design, engine
from slopepack.studio.core import Projects, StudioError

FIXTURES = Path(__file__).parent.parent / "fixtures" / "chat"


class FakeProvider:
    def __init__(self, name: str | None = None, *, response: dict | None = None) -> None:
        self.response = response or json.loads((FIXTURES / f"{name}.json").read_text())
        self.payloads: list[dict] = []

    def __call__(self):  # the server builds the provider inside the job
        return self

    def edit_ops(self, payload: dict) -> dict:
        self.payloads.append(payload)
        return llm.tool_input(self.response)


def say(lot, fixture, message, expected=2, option="A", **kw):
    provider = FakeProvider(fixture)
    result = chat.run_chat(
        lot, job(lot), expected, message=message, option=option, acknowledged=True,
        provider=provider, today=DAY, new_id=lambda: "c" * 32, **kw,
    )  # fmt: skip
    return result, provider


def objects_of(lot) -> list[dict]:
    return engine.state(lot)["draft"]["objects"]


def test_a_deck_with_written_sizes_is_added_with_user_set_params(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    result, provider = say(lot, "add_deck_sizes", "Add a deck 5 by 4 m")
    assert (result["outcome"], result["revision"], result["check_revision"]) == ("applied", 3, 3)
    (deck,) = objects_of(lot)
    assert deck["id"] == "c" * 32
    assert deck["params"]["length_m"] == {"value": 5.0, "source": "user-set"}
    assert deck["params"]["width_m"] == {"value": 4.0, "source": "user-set"}
    assert deck["params"]["top_m_above_ground"]["source"] == "default"
    assert shape(deck["geometry_projected"]).area == pytest.approx(20.0)
    assert result["text"].startswith(
        "I added Deck 1 to Deck: 5.00 m by 4.00 m (sizes you set: length_m, width_m). Checks: "
    )
    assert (
        "deck_min_setback is unknown: I do not have that rule "
        "(deck.min_setback_m is a placeholder)." in result["text"]
    )
    assert design.checks(lot)["status"] == "current"
    assert provider.payloads[0]["model"] == "claude-sonnet-5-5"


def test_a_deck_without_sizes_uses_labelled_defaults(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    result, _ = say(lot, "add_deck_default", "Put a deck off the back door, big enough for a table")
    assert result["outcome"] == "applied"
    assert "4.80 m by 3.60 m (default sizes)" in result["text"]
    (deck,) = objects_of(lot)
    assert all(p["source"] == "default" for p in deck["params"].values())
    assert shape(deck["geometry_projected"]).area == pytest.approx(17.28)
    assert "Placed from a chat request" in deck["provenance"]["method"]


def test_a_relative_resize_in_feet_is_converted_and_added_by_the_engine(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    result, _ = say(lot, "widen_feet", "make the deck 2 feet wider", expected=3)
    assert result["outcome"] == "applied"
    (deck,) = objects_of(lot)
    assert deck["params"]["width_m"] == {"value": 4.2096, "source": "user-set"}
    assert shape(deck["geometry_projected"]).area == pytest.approx(4.8 * 4.2096)
    assert result["text"].startswith(
        "I changed Deck 1: width_m 3.60 m + 0.61 m = 4.21 m (2 feet at 0.3048 m per foot (exact))."
    )
    assert deck["provenance"]["method"].endswith("Sizes set in chat: width_m = 4.2096 m.")
    assert "except the sizes noted below" in deck["provenance"]["method"]


def test_a_smaller_change_carries_its_sign(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    say(lot, "shrink_by_feet", "make the deck 2 feet narrower", expected=3)
    assert objects_of(lot)[0]["params"]["width_m"]["value"] == pytest.approx(2.9904)


def test_an_ungrounded_number_refuses_and_changes_nothing(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    before = (lot.root / "options.gpkg").read_bytes()
    state = engine.state(lot)
    result, _ = say(lot, "ungrounded", "make the deck wider", expected=3)
    assert result["outcome"] == "refused"
    assert [r["code"] for r in result["refusals"]] == ["ungrounded_number"]
    assert result["text"] == (
        "I did not change anything. 7.3 is not in your message, so I cannot use it."
    )
    assert engine.state(lot)["revision"] == state["revision"] == 3
    assert engine.state(lot)["draft"] == state["draft"]
    assert (lot.root / "options.gpkg").read_bytes() == before


def test_one_bad_operation_means_none_are_applied(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    result, _ = say(lot, "two_ops_one_bad", "add a fire pit and widen the deck", expected=3)
    assert result["outcome"] == "refused" and len(objects_of(lot)) == 1


@pytest.mark.parametrize("fixture", ["unknown_op", "extra_field"])
def test_a_reply_outside_the_schema_is_refused(lot_at_2, fixture) -> None:  # noqa: F811
    result, _ = say(lot_at_2, fixture, "do something")
    assert result["outcome"] == "refused"
    assert [r["code"] for r in result["refusals"]] == ["invalid_reply"]
    assert engine.state(lot_at_2)["revision"] == 2


def test_an_unknown_object_and_a_clarify_are_refused(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    result, _ = say(lot, "unknown_ref", "remove deck 9")
    assert [r["code"] for r in result["refusals"]] == ["unknown_object"]
    result, _ = say(lot, "clarify", "make it nicer")
    assert [r["code"] for r in result["refusals"]] == ["clarify"]


def test_a_rule_question_on_a_placeholder_is_unknown_never_a_pass(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    result, _ = say(lot, "ask_fence_rule", "how far must a fire pit be from the fence?")
    assert result["outcome"] == "answered" and result["revision"] == 2
    (rule,) = result["rules"]
    assert rule["status"] == "unknown"
    assert result["text"].startswith("I do not have that rule.")
    assert "pass" not in result["text"].lower()
    assert engine.state(lot)["revision"] == 2


def test_a_fire_pit_added_next_to_a_deck_reports_its_placeholder_checks_as_unknown(
    lot_at_2,  # noqa: F811
) -> None:
    lot = lot_at_2
    add_deck(lot)
    result, _ = say(lot, "add_fire_pit", "add a fire pit next to the deck", expected=3)
    assert result["outcome"] == "applied"
    assert "fire_pit_clear_of_fence is unknown: I do not have that rule" in result["text"]
    assert "Fire pit 2" in result["text"] or "Fire pit" in result["text"]
    pit = [o for o in objects_of(lot) if o["kind"] == "fire_pit"][0]
    deck = shape(objects_of(lot)[0]["geometry_projected"])
    assert shape(pit["geometry_projected"]).centroid.distance(deck.centroid) > 2.4


def test_move_north_three_metres_moves_the_centre_exactly(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    say(lot, "move_north", "move the deck 3 m north", expected=3)
    assert shape(objects_of(lot)[0]["geometry_projected"]).centroid.y == pytest.approx(5_659_033.0)


def test_removing_the_last_object_removes_the_design(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    result, _ = say(lot, "remove_deck", "remove the deck", expected=3)
    assert result["text"] == "I removed Deck 1." and objects_of(lot) == []
    assert not (lot.root / "options.gpkg").exists()


def test_a_stale_revision_never_reaches_the_provider(lot_at_2) -> None:  # noqa: F811
    provider = FakeProvider("add_deck_default")
    with pytest.raises(StudioError) as err:
        chat.run_chat(
            lot_at_2, job(lot_at_2), 1, message="x", option="A", acknowledged=True,
            provider=provider,
        )  # fmt: skip
    assert err.value.code == "stale_revision" and provider.payloads == []


def test_chat_needs_the_homeowners_agreement_first(lot_at_2) -> None:  # noqa: F811
    provider = FakeProvider("add_deck_default")
    with pytest.raises(StudioError) as err:
        chat.run_chat(
            lot_at_2, job(lot_at_2), 2, message="x", option="A", acknowledged=False,
            provider=provider,
        )  # fmt: skip
    assert err.value.code == "chat_consent" and provider.payloads == []


def test_one_undo_restores_the_design_before_a_chat_edit(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    say(lot, "add_deck_default", "a deck")
    assert engine.state(lot)["undo"][-1]["objects"] == []


def test_the_payload_has_exactly_the_documented_content(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    _, provider = say(lot, "move_north", "move the deck north please", expected=3)
    (payload,) = provider.payloads
    assert set(payload) == {"model", "max_tokens", "system", "tools", "tool_choice", "messages"}
    assert payload["tool_choice"] == {"type": "tool", "name": "edit_ops"}
    (message,) = payload["messages"]
    content = json.loads(message["content"])
    assert set(content) == {"message", "kinds", "facts", "active_option", "objects"}
    assert content["objects"] == [{"ref": "deck-1", "kind": "deck"}]
    assert set(content["facts"]) == {
        "lot_width_m", "lot_depth_m", "house_width_m", "house_depth_m", "free_option_slots",
    }  # fmt: skip
    assert content["facts"]["lot_width_m"] == 30.0 and content["facts"]["lot_depth_m"] == 40.0
    body = json.dumps(payload).lower()
    record = Projects(lot.root.parent).record(lot)
    site = json.loads((lot.work / "site.json").read_text())
    address = site["parcel"].get("address")
    for private in (address, record.id, lot.root.name, str(lot.root), "705", "5659"):
        if private:
            assert str(private).lower() not in body, private
    for word in ("cpid", "roll_number", "parcel_id", "scan", "photo", "terrain"):
        assert word not in body, word
    assert not re.findall(r"\d{4,}", json.dumps(content))


def test_the_log_keeps_the_conversation_locally(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    say(lot, "ask_fence_rule", "how far from the fence?")
    log = chat.chat_status(lot)["log"]
    assert [(e["message"], e["outcome"]) for e in log] == [("how far from the fence?", "answered")]
    assert load_options  # imported for the gpkg-based checks above


def test_a_ref_removed_earlier_in_the_message_cannot_be_used_again(lot_at_2) -> None:  # noqa: F811
    lot = lot_at_2
    add_deck(lot)
    reply = {
        "content": [
            {
                "type": "tool_use",
                "name": "edit_ops",
                "input": {
                    "ops": [
                        {"op": "remove_object", "ref": "deck-1"},
                        {
                            "op": "move_object", "ref": "deck-1", "direction": "north",
                            "distance": {"value": 2, "unit": "m"},
                        },
                    ]
                },
            }
        ]
    }  # fmt: skip
    provider = FakeProvider(response=reply)
    result = chat.run_chat(
        lot, job(lot), 3, message="remove the deck then move it 2 m north", option="A",
        acknowledged=True, provider=provider, today=DAY,
    )  # fmt: skip
    assert [r["code"] for r in result["refusals"]] == ["unknown_object"]
    assert len(objects_of(lot)) == 1 and engine.state(lot)["revision"] == 3
