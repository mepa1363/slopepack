"""M6-03: a new project is offered the three starters, and each applies to its option."""

from slopepack import design_ops, starters
from slopepack.studio import design, starter_offer


def test_a_new_project_is_offered_three_starters_that_apply(lot_at_2) -> None:
    lot = lot_at_2
    offer = starter_offer.offer(lot, "A", seed=3)
    assert offer["offered"] is True
    assert [s["title"] for s in offer["starters"]] == [
        "Level patio by the house",
        "Terraced garden",
        "Low-maintenance",
    ]
    base = design.design_state(lot)["draft"]
    for entry in offer["starters"]:
        assert entry["reason"] is None and entry["sha256"] == starters.ops_sha256(entry["ops"])
        doc = base
        for op in entry["ops"]:
            assert op["origin"] == "template"
            doc = design_ops.apply(doc, op)
        assert doc["options"]["A"] == entry["title"]


def test_the_same_seed_gives_the_same_offer(lot_at_2) -> None:
    first = starter_offer.offer(lot_at_2, "A", seed=3)
    second = starter_offer.offer(lot_at_2, "A", seed=3)
    assert [s["sha256"] for s in first["starters"]] == [s["sha256"] for s in second["starters"]]


def test_starters_post_through_the_log_for_two_slots_and_chat_is_still_refused(lot_at_2) -> None:
    import pytest

    from slopepack.studio.core import StudioError

    lot = lot_at_2
    revision = design.design_state(lot)["revision"]
    first = starter_offer.offer(lot, "A", seed=0)["starters"][0]
    result = design.post_ops(lot, revision, first["ops"], origins=("hand", "template"))
    assert result["skipped"] == []
    second = starter_offer.offer(lot, "B", seed=0)["starters"][0]
    ids = {o["id"] for o in first["ops"] if o["op"] == "add"}
    assert not ids & {o["id"] for o in second["ops"] if o["op"] == "add"}
    design.post_ops(lot, result["revision"], second["ops"], origins=("hand", "template"))
    chat_op = {**first["ops"][0], "origin": "chat", "op_id": "f" * 32}
    with pytest.raises(StudioError):
        design.post_ops(lot, result["revision"] + 1, [chat_op], origins=("hand", "template"))
