"""Regression tests for the zero-spend matrix and protected pixel compositing."""

import json
import shutil
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from slopepack.render_controls import json_bytes, prepare_render
from tests.image_bakeoff import CaseInput, _edit_mask, build_matrix, composite_protected
from tests.test_image_experiments import png
from tests.test_scene_contract import FIXTURE


def test_complete_plan_runs_actual_adapter_preflight_without_spend(tmp_path: Path) -> None:
    scene = json.loads(FIXTURE.read_bytes())
    camera = next(cam for cam in scene["cameras"] if cam["id"] == "camera:plan")
    camera["width_px"] = camera["height_px"] = 1024
    scene["cameras"] = [camera]
    source = tmp_path / "source.json"
    source.write_bytes(json_bytes(scene))
    for asset in FIXTURE.parent.glob("*.geometry.json"):
        shutil.copyfile(asset, tmp_path / asset.name)
    _, metadata = prepare_render(source, "camera:plan")
    protected_code = next(item["code"] for item in metadata["objects"] if item["protected"])
    ids = np.zeros((1024, 1024), dtype="<u4")
    ids[0, 0] = protected_code
    artifacts = {
        "rgb": ("rgb.png", png(100, 1024, 1024)),
        "clay": ("clay.png", png(90, 1024, 1024)),
        "object_id": ("ids.u32", ids.tobytes()),
    }
    metadata["passes"] = {}
    for name, (file, data) in artifacts.items():
        (tmp_path / file).write_bytes(data)
        metadata["passes"][name] = {"file": file, "sha256": sha256(data).hexdigest()}
    render = tmp_path / "render.json"
    render.write_bytes(json_bytes(metadata))
    mask = _edit_mask(render)
    assert mask.sum() == 1 and mask[0, 0]
    passes = json.loads(render.read_bytes())["passes"]
    cases = []
    for i in range(6):
        distinct_scene = tmp_path / f"scene-{i}.json"
        distinct_render = tmp_path / f"render-{i}.json"
        scene["accepted_surface_sha256"] = f"{i + 1:064x}"
        distinct_scene.write_bytes(json_bytes(scene))
        _, binding = prepare_render(distinct_scene, "camera:plan")
        distinct_render.write_bytes(json_bytes(binding | {"passes": passes}))
        cases.append(
            CaseInput(
                f"scene-{i}",
                "development" if i < 3 else "held-out",
                distinct_scene,
                "camera:plan",
                distinct_render,
            )
        )
    matrix = build_matrix(cases, tmp_path)
    rows = matrix["attempts"]
    assert len(rows) == len({(row["provider"], row["request_sha256"]) for row in rows}) == 72
    assert len({row["blind_id"] for row in rows}) == 72
    assert sum(row["trial"] == 1 for row in rows) == 24
    assert sum(row["split"] == "held-out" for row in rows) == 36
    assert {row["status"] for row in rows} == {"dry_run"}
    assert matrix["total_reservation_microusd"] == 21_600_000
    assert matrix["provider_calls"] == matrix["spend_microusd"] == 0
    assert all(row["actual_cost_microusd"] is None for row in rows)
    assert sum("native_mask" in row["control_sha256"] for row in rows) == 18
    duplicated = cases[:-1] + [
        CaseInput(
            "new-label",
            "held-out",
            cases[0].scene,
            cases[0].camera,
            cases[0].render,
        )
    ]
    with pytest.raises(ValueError, match="distinct design and camera"):
        build_matrix(duplicated, tmp_path)
    ids.fill(0)
    (tmp_path / "ids.u32").write_bytes(ids.tobytes())
    metadata["passes"]["object_id"]["sha256"] = sha256(ids.tobytes()).hexdigest()
    render.write_bytes(json_bytes(metadata))
    with pytest.raises(ValueError, match="protected and editable"):
        _edit_mask(render)


def test_protected_compositing_applies_only_the_explicit_mask() -> None:
    baseline = np.full((2, 2, 3), 70, dtype=np.uint8)
    candidate = np.full_like(baseline, 170)
    protected = np.array([[False, True], [False, False]])
    combined = composite_protected(baseline, candidate, protected)
    np.testing.assert_array_equal(combined[protected], baseline[protected])
    np.testing.assert_array_equal(combined[~protected], candidate[~protected])
    with pytest.raises(ValueError, match="matched RGB"):
        composite_protected(baseline, candidate[:, :1], protected)


def test_published_dry_run_summary_binds_the_renderer_decision() -> None:
    directory = FIXTURE.parent
    data = json.loads((directory / "image-bakeoff" / "dry-run-summary.json").read_bytes())
    scorecard = directory / "render-bakeoff" / "scorecard.json"
    assert sha256(scorecard.read_bytes()).hexdigest() == data["scorecard_sha256"]
    assert data["attempts"] == 72 and data["held_out_attempts"] == 36
    assert len(data["protected_pixels"]) == 6 and all(data["protected_pixels"].values())
    assert data["provider_calls"] == data["spend_microusd"] == 0
