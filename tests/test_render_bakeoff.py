"""Checks for the frozen benchmark results and its artifact bindings."""

import json
from pathlib import Path

import pytest

from slopepack.qa_calibration import content_sha256
from tests.render_bakeoff import CASES, MODES, compare
from tests.spatial_benchmark import CORPUS_PATH


def test_frozen_bakeoff_has_complete_control_evidence() -> None:
    folder = CORPUS_PATH.parents[1] / "render-bakeoff"
    report = json.loads((folder / "scorecard.json").read_bytes())
    assert content_sha256(folder / "contact.png") == report["contact_sha256"]
    assert len(report["cases"]) == len(CASES)
    assert {case["split"] for case in report["cases"]} == {"development", "held-out"}
    for case in report["cases"]:
        assert [record["mode"] for record in case["rows"]] == list(MODES)
        assert len(case["binding"]["camera_sha256"]) == 64
        for record in case["rows"]:
            assert record["metrics"]["probe_match"]
            assert record["metrics"]["fiducial_error_px"] <= 2
            assert record["metrics"]["geometry_error_m"] <= 0.01
            assert record["metrics"]["max_interior_depth_disagreement_m"] <= 0.01


def test_bakeoff_rejects_mismatched_camera_before_scoring(tmp_path: Path) -> None:
    index = {
        "source_manifest_sha256": "a",
        "revision_sha256": "b",
        "camera_sha256": "c",
        "width_px": 1,
        "height_px": 1,
        "passes": {},
    }
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    baseline.write_text(json.dumps(index))
    candidate.write_text(json.dumps(index | {"camera_sha256": "different"}))
    with pytest.raises(ValueError, match="camera mismatch"):
        compare(baseline, candidate, {}, index)
