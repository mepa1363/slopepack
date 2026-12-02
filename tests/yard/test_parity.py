"""Design-op apply parity, Python side (M1-03). The same fixtures run in
viewer/tests/yard/parity.test.ts; both compare to the same expected canonical JSON."""

import json
from pathlib import Path

import pytest

from slopepack.canonical import CanonicalError, canonical_json
from slopepack.design_ops import OpRefused, apply

OPS = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "ops"
BASIC = json.loads((OPS / "basic.json").read_text())
REFUSALS = json.loads((OPS / "refusals.json").read_text())


def test_basic_ops_give_the_expected_document_after_each_step() -> None:
    doc = BASIC["base"]
    for number, step in enumerate(BASIC["steps"], 1):
        doc = apply(doc, step["op"])
        assert canonical_json(doc) == canonical_json(step["expected"]), f"step {number}"


def test_apply_does_not_change_its_input() -> None:
    before = canonical_json(BASIC["base"])
    apply(BASIC["base"], BASIC["steps"][0]["op"])
    assert canonical_json(BASIC["base"]) == before


@pytest.mark.parametrize("case", REFUSALS["cases"], ids=lambda c: c["name"])
def test_refusals_carry_the_expected_code_and_leave_the_document_alone(case) -> None:
    doc = REFUSALS["docs"][case["doc"]]
    before = canonical_json(doc)
    with pytest.raises(OpRefused) as refused:
        apply(doc, case["op"])
    assert refused.value.code == case["code"]
    assert canonical_json(doc) == before


def test_canonical_json_rules() -> None:
    assert (
        canonical_json({"b": 1.0, "a": [1.5, True, None, "é"]}) == '{"a":[1.5,true,null,"é"],"b":1}'
    )
    for bad in (float("nan"), float("inf"), 1e-5, 1e15):
        with pytest.raises(CanonicalError):
            canonical_json({"x": bad})
    assert canonical_json(0) == "0" and canonical_json(-0.0) == "0"
