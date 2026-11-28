"""Offline regressions for the C3 review denominators and geometry veto."""

import math

import pytest

from tests.c3_review import _review_scores, summarize


def test_review_requires_every_candidate_and_never_accepts_critical_geometry():
    records = [
        {
            "id": "V001",
            "sha256": "image-1",
            "point": [40, 30],
            "visibility": "visible",
            "visual": 5,
            "critical": True,
            "mask": "intact",
            "usable": True,
        },
        {
            "id": "V002",
            "sha256": "image-2",
            "point": [40, 40],
            "visibility": "visible",
            "visual": 4,
            "critical": False,
            "mask": "intact",
            "usable": True,
        },
        {
            "id": "V003",
            "sha256": "image-3",
            "point": None,
            "visibility": "missing",
            "visual": 5,
            "critical": False,
            "mask": "uncertain",
            "usable": True,
        },
    ]
    expected = {record["id"]: record["sha256"] for record in records}
    with pytest.raises(ValueError, match="all returned images"):
        _review_scores(records[:-1], expected)
    scores = _review_scores(records, expected)
    common = {
        "model": "example",
        "case": "case-1",
        "latency_ms": 1000,
        "cost_microusd": 80_000,
        "cost_basis": "estimate",
    }
    rows = [
        common
        | {
            "request_sha256": str(i),
            "trial": trial,
            "review_id": score["id"],
            "raw_protected_pixel_agreement": 0.25,
        }
        for i, (trial, score) in enumerate(zip((1, 2, 3), records, strict=True))
    ]
    rows.append(common | {"request_sha256": "3", "trial": 1, "cost_basis": "reserved"})
    references = {"case-1": {"point": [40, 30], "visibility": "visible"}}
    partial = summarize(rows, references, scores, None)
    assert partial["attempts"] == 4
    assert partial["returned"] == 3
    assert partial["rejected"] == 1
    assert partial["accepted"] == 1
    assert partial["first_attempts"] == 2
    assert partial["first_attempt_accepted"] == 0
    assert partial["landmark_missing"] == 1
    assert partial["critical_geometry_changes"] == 1
    assert partial["landmark_median_p95"][0] == pytest.approx(5 / math.hypot(1024, 1024))
    assert partial["cost_per_accepted_still_usd"] is None
    assert partial["inter_reviewer_disagreement"] is None
    reconciled = summarize(rows, references, scores, {f"example/{i}": 0.08 for i in range(4)})
    assert reconciled["cost_per_accepted_still_usd"] == pytest.approx(0.32)


def test_correct_occlusion_is_eligible_with_no_landmark_error():
    common = {
        "model": "example",
        "case": "wall",
        "latency_ms": 800,
        "cost_microusd": 80_000,
        "cost_basis": "estimate",
        "raw_protected_pixel_agreement": 0.0,
    }
    candidates = [
        common | {"review_id": "kept", "trial": 1},
        common | {"review_id": "revealed", "trial": 2},
    ]
    review = {"visual": 4, "critical": False, "usable": True, "mask": "intact"}
    scores = {
        "kept": review | {"point": None, "visibility": "occluded"},
        "revealed": review | {"point": [20, 40], "visibility": "visible"},
    }
    refs = {"wall": {"point": [20, 40], "visibility": "occluded"}}
    result = summarize(candidates, refs, scores, None)
    assert result["accepted"] == 1
    assert result["critical_geometry_changes"] == 1
    assert result["landmark_expected_occluded"] == 2
    assert result["landmark_visibility_changes"] == 1
    assert result["landmark_median_p95"] is None
