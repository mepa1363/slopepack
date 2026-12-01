"""The closed EditOp schema (ADR 0025)."""

import pytest
from pydantic import ValidationError

from slopepack.editops import ModelReply


def reply(*ops: dict) -> dict:
    return {"ops": list(ops)}


ADD = {"op": "add_object", "kind": "deck"}


def test_a_valid_reply_parses() -> None:
    r = ModelReply.model_validate(
        reply({**ADD, "sizes": [{"param": "width_m", "to": {"value": 5, "unit": "m"}}]})
    )
    assert r.ops[0].sizes[0].to.value == 5


@pytest.mark.parametrize(
    "bad",
    [
        reply({"op": "delete_everything"}),
        reply({**ADD, "colour": "red"}),
        reply({**ADD, "width_m": 7.3}),
        reply({**ADD, "near": "next_to"}),  # next_to needs a ref
        reply({**ADD, "sizes": [{"param": "width_m", "by": {"value": 1, "unit": "m"}}]}),
        reply({"op": "resize_object", "ref": "deck-1", "change": {"param": "width_m"}}),
        reply(
            {
                "op": "resize_object",
                "ref": "deck-1",
                "change": {
                    "param": "width_m",
                    "to": {"value": 1, "unit": "m"},
                    "by": {"value": 1, "unit": "m"},
                },
            }
        ),
        reply({"op": "remove_object", "ref": "../etc"}),
        reply({"op": "move_object", "ref": "deck-1", "direction": "north"}),
        reply(
            {
                "op": "resize_object",
                "ref": "deck-1",
                "change": {"param": "width_m", "to": {"value": 1, "unit": "yards"}},
            }
        ),
        {"ops": []},
        {"ops": [ADD], "extra": 1},
    ],
)
def test_anything_outside_the_schema_is_rejected(bad: dict) -> None:
    with pytest.raises(ValidationError):
        ModelReply.model_validate(bad)


def _walk(node, path=()):
    if isinstance(node, dict):
        if node.get("type") == "number":
            yield path
        for k, v in node.items():
            yield from _walk(v, (*path, k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, (*path, i))


def test_a_number_can_only_be_an_amount_value() -> None:
    schema = ModelReply.model_json_schema()
    paths = list(_walk(schema))
    assert paths and all(p[-3:-1] == ("Amount", "properties") or "value" in p for p in paths), paths
    assert all(p[1] == "Amount" for p in (q[q.index("$defs") :] for q in paths))
