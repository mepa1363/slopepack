"""Paint raster and the `paint` design op (M5-03), Python side. The same fixture runs in
viewer/tests/yard/paint.test.ts and both compare to the same canonical bytes."""

import json
from pathlib import Path

import pytest

from slopepack import paint
from slopepack.canonical import canonical_json
from slopepack.design_ops import OpRefused, apply

OPS = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "ops"
FIXTURE = json.loads((OPS / "paint.json").read_text())
EMPTY = FIXTURE["base"]


def _stroke(points, radius, paint_class="lawn", n=1):
    return {
        "op": "paint", "op_id": f"{n:032x}", "origin": "hand", "at": "2026-12-02",
        "stroke": {"points": points, "radius_m": radius, "paint_class": paint_class},
    }  # fmt: skip


def _cells_of(doc) -> dict[tuple[int, int], int]:
    return paint.decode(doc["paint"]["runs"])


def test_a_one_metre_disk_at_the_origin_marks_exactly_the_cells_whose_centres_are_within_1_m() -> (
    None
):
    # Independent count in integers: a cell centre is ((2i+1)/20, (2j+1)/20) m, so it is within
    # 1.0 m when (2i+1)^2 + (2j+1)^2 <= 400. That sum is 2 mod 8 and 400 is 0 mod 8: no ties.
    expected = {
        (i, j)
        for i in range(-30, 30)
        for j in range(-30, 30)
        if (2 * i + 1) ** 2 + (2 * j + 1) ** 2 <= 400
    }
    assert len(expected) == 316 == FIXTURE["disk_cell_count"]
    doc = apply(EMPTY, _stroke([[0, 0]], 1.0))
    assert set(_cells_of(doc)) == expected
    assert doc["paint"]["classes"] == ["lawn"] and doc["paint"]["cell_m"] == 0.1


def test_the_fixture_steps_give_the_expected_document_and_bytes() -> None:
    doc = EMPTY
    for number, step in enumerate(FIXTURE["steps"], 1):
        doc = apply(doc, step["op"])
        assert canonical_json(doc) == step["canonical"], f"step {number}"
        assert canonical_json(doc) == canonical_json(step["expected"]), f"step {number}"


def test_the_hash_is_the_sha256_of_the_canonical_runs_and_changes_with_the_paint() -> None:
    import hashlib

    a = apply(EMPTY, _stroke([[0, 0]], 1.0))
    b = apply(a, _stroke([[5, 5]], 0.5, "pavers", 2))
    for doc in (a, b):
        digest = hashlib.sha256(canonical_json(doc["paint"]["runs"]).encode()).hexdigest()
        assert doc["paint"]["raster_sha256"] == digest
    assert a["paint"]["raster_sha256"] != b["paint"]["raster_sha256"]
    assert b["paint"]["classes"] == ["lawn", "pavers"]


def test_a_later_stroke_overwrites_and_a_class_with_no_cells_left_is_dropped() -> None:
    a = apply(EMPTY, _stroke([[0, 0]], 1.0))
    b = apply(a, _stroke([[0, 0]], 2.0, "gravel", 2))
    assert b["paint"]["classes"] == ["gravel"]
    assert set(_cells_of(b).values()) == {paint.CLASSES.index("gravel")}


def test_a_segment_marks_a_capsule_of_cells() -> None:
    doc = apply(EMPTY, _stroke([[0, 0], [3, 0]], 0.5))
    cells = _cells_of(doc)
    assert (15, 0) in cells and (15, -5) in cells and (15, 4) in cells  # inside the band
    assert (15, 5) not in cells  # centre 0.55 m from the axis
    assert (-5, 0) in cells and (-6, 0) not in cells  # round cap: centre -0.55 m is outside


def test_painting_is_a_pure_function_and_leaves_its_input_alone() -> None:
    before = canonical_json(EMPTY)
    a = apply(EMPTY, _stroke([[0.3, 0.7], [2.2, 1.1]], 0.8))
    assert canonical_json(EMPTY) == before
    assert canonical_json(apply(EMPTY, _stroke([[0.3, 0.7], [2.2, 1.1]], 0.8))) == canonical_json(a)


def test_a_stroke_that_marks_no_cell_leaves_paint_null() -> None:
    assert apply(EMPTY, _stroke([[0.0, 0.0]], 0.01))["paint"] is None


def test_a_class_outside_the_six_and_an_oversize_stroke_are_refused() -> None:
    for op, code in (
        (_stroke([[0, 0]], 1.0, "lava"), "invalid"),
        (_stroke([[0, 0], [400, 400]], 20.0), "invalid"),
    ):
        with pytest.raises(OpRefused) as refused:
            apply(EMPTY, op)
        assert refused.value.code == code


def test_paint_inside_a_batch_is_atomic_with_the_other_ops() -> None:
    bad = {
        "op": "batch", "op_id": f"{9:032x}", "origin": "hand", "at": "2026-12-02",
        "ops": [_stroke([[0, 0]], 1.0), _stroke([[0, 0]], 1.0, "lava", 3)],
    }  # fmt: skip
    with pytest.raises(OpRefused):
        apply(EMPTY, bad)


def test_the_draft_checks_the_hash_and_the_class_list_against_the_runs() -> None:
    from pydantic import ValidationError

    from slopepack.studio.design import Paint

    doc = apply(EMPTY, _stroke([[0, 0]], 1.0))
    Paint.model_validate(doc["paint"])
    for tweak in ({"raster_sha256": "0" * 64}, {"classes": ["mulch"]}):
        with pytest.raises(ValidationError):
            Paint.model_validate({**doc["paint"], **tweak})


def test_many_short_segments_over_the_total_budget_are_refused() -> None:
    points = [[i * 0.5, 0.0] for i in range(600)]
    with pytest.raises(OpRefused) as refused:
        apply(EMPTY, _stroke(points, 20.0))
    assert refused.value.code == "invalid"


def test_far_points_chat_origin_and_too_many_runs_are_refused() -> None:
    chat = {**_stroke([[0, 0]], 1.0), "origin": "chat"}
    for op, code in (
        (_stroke([[1e17, 0]], 1.0), "invalid"),
        (_stroke([[-1.0, 0]], 1.0), "invalid"),
        (chat, "ungrounded_number"),
    ):
        with pytest.raises(OpRefused) as refused:
            apply(EMPTY, op)
        assert refused.value.code == code


def test_a_fill_marks_the_cells_inside_a_ring_exactly() -> None:
    # A 4 m x 6 m rectangle on the lattice: 40 x 60 cell centres inside.
    ring = [[1.0, 2.0], [5.0, 2.0], [5.0, 8.0], [1.0, 8.0]]
    op = _stroke(ring, 0.01, "pavers")
    op["stroke"]["mode"] = "fill"
    cells = _cells_of(apply(EMPTY, op))
    assert set(cells) == {(i, j) for i in range(10, 50) for j in range(20, 80)}
    assert len(cells) == 2400


def test_a_fill_needs_three_points() -> None:
    op = _stroke([[1.0, 2.0], [5.0, 2.0]], 0.01, "pavers")
    op["stroke"]["mode"] = "fill"
    with pytest.raises(OpRefused) as refused:
        apply(EMPTY, op)
    assert refused.value.code == "invalid"


def test_a_ring_with_a_huge_row_by_edge_cost_and_an_unknown_mode_are_refused() -> None:
    tall = [[1.0 + (k % 2) * 0.05, k * 1000.0 / 300] for k in range(300)]
    op = _stroke(tall, 0.01, "pavers")
    op["stroke"]["mode"] = "fill"
    with pytest.raises(OpRefused):
        apply(EMPTY, op)
    from slopepack import paint as p

    with pytest.raises(p.PaintRefused):
        p.paint_stroke(None, [[1.0, 1.0]], 0.5, "lawn", "spray")
