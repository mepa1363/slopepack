"""M6-04: chat can propose its edit as a pending diff. Nothing is published until the client
posts the issued batch; an op nobody issued is still refused on the hand endpoint (ADR 0025)."""

import json
from pathlib import Path

import pytest
from tests.studio.test_chat import FakeProvider, objects_of
from tests.studio.test_chat_ops import counter
from tests.studio.test_objects_endpoint import DAY, add_deck, job

from slopepack.studio import chat, design, engine, oplog
from slopepack.studio.core import StudioError

GOLDEN = Path(__file__).parent.parent / "fixtures" / "chat" / "ops" / "widen_feet.json"
MESSAGE = "make the deck 2 feet wider"


def propose(lot, expected=3, fixture="widen_feet", message=MESSAGE):
    return chat.run_chat(
        lot, job(lot), expected, message=message, option="A", acknowledged=True,
        provider=FakeProvider(fixture), today=DAY, new_op_id=counter(), propose=True,
    )  # fmt: skip


def test_a_proposal_returns_the_golden_batch_and_changes_nothing(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    before = (design.design_state(lot), objects_of(lot))
    result = propose(lot)
    assert result["outcome"] == "proposed"
    assert result["batch"] == json.loads(GOLDEN.read_text())
    assert result["batch"]["origin"] == "chat"
    assert result["revision"] == 3
    after = (design.design_state(lot), objects_of(lot))
    assert after == before  # no revision, no log entry, no draft change


def test_accepting_posts_exactly_one_chat_batch_and_reject_posts_nothing(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    log_before = len(design.design_state(lot)["log"])
    batch = propose(lot)["batch"]
    assert len(design.design_state(lot)["log"]) == log_before  # reject = do nothing
    out = design.post_ops(lot, 3, [batch], issued=oplog.issued(lot))
    assert out["revision"] == 4
    log = design.design_state(lot)["log"]
    assert len(log) == log_before + 1 and log[-1] == batch and log[-1]["origin"] == "chat"


def test_a_chat_batch_nobody_issued_is_refused(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    batch = json.loads(GOLDEN.read_text())
    with pytest.raises(StudioError) as err:
        design.post_ops(lot, 3, [batch], issued=oplog.issued(lot))
    assert err.value.code == "origin"


def test_an_issued_batch_that_was_changed_is_refused(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    batch = propose(lot)["batch"]
    batch["ops"][0]["values"]["width_m"]["v"] = 99.0
    with pytest.raises(StudioError):
        design.post_ops(lot, 3, [batch], issued=oplog.issued(lot))


def test_a_refused_message_proposes_nothing(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    result = propose(lot, fixture="ungrounded", message="make the deck wider")
    assert result["outcome"] == "refused" and "batch" not in result
    assert oplog.issued(lot) == {}


def test_the_proposal_text_says_the_checks_have_not_run(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    assert "not checked yet" in propose(lot)["text"].lower()
    assert engine.state(lot)["revision"] == 3


def test_a_proposal_is_refused_once_the_design_has_changed(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    batch = propose(lot)["batch"]
    hand = {"op": "update", "op_id": "e" * 32, "origin": "hand", "at": "2026-12-02",
            "id": "c" * 32, "values": {"top_m_above_ground": {"v": 1.0, "src": "user"}}}  # fmt: skip
    deck_id = objects_of(lot)[0]["id"]
    hand["id"] = deck_id
    out = design.post_ops(lot, 3, [hand])
    with pytest.raises(StudioError) as err:
        design.post_ops(lot, out["revision"], [batch], issued=oplog.issued(lot))
    assert err.value.code == "origin"


def test_the_digest_ignores_how_a_whole_number_is_written() -> None:
    a = {"op": "x", "v": 4.0, "p": [1.0, 2.5]}
    b = json.loads('{"p": [1, 2.5], "v": 4, "op": "x"}')
    assert oplog.op_digest(a) == oplog.op_digest(b)


def test_a_sent_back_batch_with_whole_numbers_still_matches(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    batch = propose(lot)["batch"]
    echoed = json.loads(json.dumps(batch))  # what a browser sends back
    out = design.post_ops(lot, 3, [echoed], issued=oplog.issued(lot))
    assert out["revision"] == 4
