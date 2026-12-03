"""Design-op apply parity, Python side (M1-03). The same fixtures run in
viewer/tests/yard/parity.test.ts; both compare to the same expected canonical JSON."""

import json
from pathlib import Path

import pytest

from slopepack.canonical import CanonicalError, canonical_json
from slopepack.design_ops import OpRefused, apply

OPS = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "ops"
BASIC = json.loads((OPS / "basic.json").read_text())
STAMPS = json.loads((OPS / "stamps.json").read_text())
REFUSALS = json.loads((OPS / "refusals.json").read_text())


def test_basic_ops_give_the_expected_document_after_each_step() -> None:
    doc = BASIC["base"]
    for number, step in enumerate(BASIC["steps"], 1):
        doc = apply(doc, step["op"])
        assert canonical_json(doc) == canonical_json(step["expected"]), f"step {number}"
        assert canonical_json(doc) == step["canonical"], f"step {number} bytes"


def test_stamp_and_brush_ops_give_the_expected_document_after_each_step() -> None:
    doc = STAMPS["base"]
    for number, step in enumerate(STAMPS["steps"], 1):
        doc = apply(doc, step["op"])
        assert canonical_json(doc) == canonical_json(step["expected"]), f"step {number}"
        assert canonical_json(doc) == step["canonical"], f"step {number} bytes"


def test_stamp_and_brush_params_are_stored_with_their_labels() -> None:
    steps = STAMPS["steps"]
    first = steps[0]["expected"]["stamps"][0]["params"]
    assert first == {  # defaults are written into the item, labelled `default`
        "level_m": {"value": 1091.9, "source": "default"},
        "edges": {"value": "wwww", "source": "default"},
        "batter_ratio": {"value": 3.0, "source": "default"},
    }
    second = steps[1]["expected"]["stamps"][0]["params"]
    assert second["edges"] == {"value": "wwbb", "source": "user-set"}
    assert second["batter_ratio"] == {"value": 2.5, "source": "user-set"}
    assert second["level_m"] == first["level_m"]
    brush = steps[4]["expected"]["brushes"][0]
    assert brush["params"]["strength_m"] == {"value": 0.5, "source": "user-set"}
    copied = steps[5]["expected"]
    assert [b["option"] for b in copied["brushes"]] == ["A", "B"]
    assert [s["option"] for s in copied["stamps"]] == ["A", "B"]
    assert (
        len(steps[6]["expected"]["stamps"][-1]["params"]["edges"]["value"]) == 80
    )  # 80 is allowed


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


def test_object_params_match_the_table_the_typescript_side_keeps() -> None:
    from slopepack import objects

    table = json.loads((OPS / "object_params.json").read_text())
    kinds = {
        kind: {
            name: "bool"
            if isinstance(v["value"], bool)
            else "text"
            if isinstance(v["value"], str)
            else "number"
            for name, v in objects.default_params(kind).items()
        }
        for kind in objects.KINDS
    }
    assert table == kinds


def test_stamp_params_match_the_table_the_typescript_side_keeps() -> None:
    from slopepack import stamps

    assert json.loads((OPS / "stamp_params.json").read_text()) == stamps.PARAMS


def test_a_plant_stored_without_a_bed_id_key_does_not_break_removing_an_object() -> None:
    doc = {**REFUSALS["docs"]["with_bed"]}
    doc["plants"] = [{k: v for k, v in doc["plants"][0].items() if k != "bed_id"}]
    after = apply(doc, {**BASIC["steps"][2]["op"], "id": doc["objects"][0]["id"]})
    assert after["objects"] == [] and doc["objects"][0]["id"] in after["tombstones"]


def test_moving_an_item_clears_its_ground_sigma() -> None:
    doc = BASIC["steps"][-1]["expected"]
    stamp = doc["stamps"][0]
    doc = {
        **doc,
        "stamps": [{**stamp, "provenance": {**stamp["provenance"], "sigma_v_m": 0.2}}],
    }
    op = {
        "op": "update", "op_id": "00000000000000000000000000000072", "origin": "hand",
        "at": "2026-12-03", "id": stamp["id"], "geometry_projected": stamp["geometry_projected"],
    }  # fmt: skip
    assert apply(doc, op)["stamps"][0]["provenance"]["sigma_v_m"] is None


def _legacy_doc(edges: int = 81) -> dict:
    """A document with a patio drawn before M3-11a: more edges than a new terrace may have."""
    import copy
    import math

    base = copy.deepcopy(STAMPS["steps"][2]["expected"])
    pts = [
        [round(705010 + 5 * math.cos(2 * math.pi * k / edges), 3), 5659030.0] for k in range(edges)
    ]
    for k, p in enumerate(pts):
        p[1] = round(5659030 + 5 * math.sin(2 * math.pi * k / edges), 3)
    stamp = base["stamps"][0]
    stamp["geometry_projected"]["coordinates"] = [[*pts, pts[0]]]
    stamp["params"]["edges"] = {"value": "w" * edges, "source": "default"}
    return base


def _meta(n: int) -> dict:
    return {"op_id": f"{n:032x}", "origin": "hand", "at": "2026-12-03"}


def test_an_old_long_outline_keeps_working_until_its_shape_is_edited() -> None:
    doc = _legacy_doc()
    sid = doc["stamps"][0]["id"]
    level = {
        "op": "update",
        **_meta(1),
        "id": sid,
        "values": {"level_m": {"v": 1090, "src": "user"}},
    }
    assert apply(doc, level)["stamps"][0]["params"]["level_m"]["value"] == 1090
    for values in ({"edges": {"v": "w" * 81, "src": "user"}}, None):
        op = {"op": "update", **_meta(2), "id": sid}
        if values:
            op["values"] = values
        else:
            op["geometry_projected"] = doc["stamps"][0]["geometry_projected"]
        with pytest.raises(OpRefused) as refused:
            apply(doc, op)
        assert refused.value.code == "invalid"


def test_copying_an_option_past_the_brush_or_stamp_limit_is_refused() -> None:
    import copy

    doc = copy.deepcopy(STAMPS["base"])
    line = {"type": "LineString", "coordinates": [[705003, 5659026], [705009, 5659026]]}
    params = STAMPS["steps"][3]["expected"]["brushes"][0]["params"]
    prov = STAMPS["steps"][3]["expected"]["brushes"][0]["provenance"]
    doc["brushes"] = [
        {"id": f"{0x1000 + n:032x}", "kind": "concept_brush", "option": "A",
         "geometry_projected": line, "params": params, "status": "designed", "provenance": prov}
        for n in range(160)
    ]  # fmt: skip
    id_map = {b["id"]: f"{0x2000 + n:032x}" for n, b in enumerate(doc["brushes"])}
    copy_op = {"op": "set_option", **_meta(3), "action": "copy", "slot": "B", "from_slot": "A",
               "id_map": id_map}  # fmt: skip
    with pytest.raises(OpRefused) as refused:
        apply(doc, copy_op)
    assert refused.value.code == "invalid" and "brush" in str(refused.value)
