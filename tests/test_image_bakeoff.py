"""Regression tests for the zero-spend matrix and protected pixel compositing."""

import base64
import json
import shutil
import zlib
from hashlib import sha256
from pathlib import Path

import httpx
import numpy as np
import pytest

from slopepack.fal_images import NANO, PNG_URI
from slopepack.render_controls import json_bytes, prepare_render
from tests.fal_bakeoff_live import run_nano
from tests.image_bakeoff import CaseInput, _edit_mask, build_matrix, composite_protected
from tests.test_image_experiments import png
from tests.test_scene_contract import FIXTURE


@pytest.mark.parametrize("fal", [False, True])
def test_complete_plan_runs_actual_adapter_preflight_without_spend(
    tmp_path: Path, fal: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    mask = _edit_mask(render, fal=fal)
    assert mask.sum() == 1 and mask[0, 0]
    if fal:
        image = (tmp_path / "edit-mask.png").read_bytes()
        assert image[25] == 0
        length = int.from_bytes(image[33:37], "big")
        pixels = zlib.decompress(image[41 : 41 + length])
        assert pixels[:3] == b"\0\0\xff"
    passes = json.loads(render.read_bytes())["passes"]
    cases = []
    for i in range(6):
        name = f"case-{i + 1}"
        distinct_scene = tmp_path / name / "scene.json"
        distinct_scene.parent.mkdir()
        for asset in tmp_path.glob("*.geometry.json"):
            shutil.copyfile(asset, distinct_scene.parent / asset.name)
        distinct_render = tmp_path / f"{name}-baseline" / "render.json"
        distinct_render.parent.mkdir()
        for item in passes.values():
            file = item["file"]
            shutil.copyfile(tmp_path / file, distinct_render.parent / file)
        scene["accepted_surface_sha256"] = f"{i + 1:064x}"
        distinct_scene.write_bytes(json_bytes(scene))
        _, binding = prepare_render(distinct_scene, "camera:plan")
        distinct_render.write_bytes(json_bytes(binding | {"passes": passes}))
        cases.append(
            CaseInput(
                name,
                "development" if i < 3 else "held-out",
                distinct_scene,
                "camera:plan",
                distinct_render,
            )
        )
    matrix = build_matrix(cases, tmp_path, fal=fal)
    rows = matrix["attempts"]
    assert len(rows) == len({(row["model"], row["request_sha256"]) for row in rows}) == 72
    assert len({row["blind_id"] for row in rows}) == 72
    assert sum(row["trial"] == 1 for row in rows) == 24
    assert sum(row["split"] == "held-out" for row in rows) == 36
    assert {row["status"] for row in rows} == {"dry_run"}
    assert matrix["total_reservation_microusd"] == (13_680_000 if fal else 21_600_000)
    assert matrix["provider_calls"] == matrix["spend_microusd"] == 0
    assert all(row["actual_cost_microusd"] is None for row in rows)
    assert sum("native_mask" in row["control_sha256"] for row in rows) == 18
    if fal:
        _assert_nano_stops_on_overcharge(tmp_path, matrix, monkeypatch, artifacts["rgb"][1])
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


def _assert_nano_stops_on_overcharge(
    tmp_path: Path, matrix: dict, monkeypatch: pytest.MonkeyPatch, png: bytes
) -> None:
    (tmp_path / "matrix.json").write_bytes(json_bytes(matrix))
    encoded = PNG_URI + base64.b64encode(png).decode()
    calls = []

    def transport(request):
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "prices": [
                        {
                            "endpoint_id": NANO,
                            "unit_price": 0.08,
                            "unit": "images",
                            "currency": "USD",
                        }
                    ]
                },
            )
        calls.append(request.method)
        return httpx.Response(
            200 if len(calls) == 1 else 422,
            headers={"x-fal-billable-units": str(len(calls))},
            json={"images": [{"url": encoded}]},
        )

    mock_client = httpx.Client
    http = mock_client(transport=httpx.MockTransport(transport))
    monkeypatch.setattr(httpx, "Client", lambda **_: http)
    output = tmp_path / "live"
    assert run_nano(tmp_path, output, "fake-secret") == 1
    assert calls == ["POST", "POST"]
    attempts = [json.loads(row) for row in (output / "attempts.jsonl").read_text().splitlines()]
    assert [row["error_code"] for row in attempts] == [None, "over_cap"]
    assert [row["cost_microusd"] for row in attempts] == [80_000, 160_000]
    with pytest.raises(ValueError, match="requires billing review"):
        run_nano(tmp_path, output, "fake-secret", resume=True)
    assert calls == ["POST", "POST"]

    calls.clear()

    def rejected_then_success(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return transport(request)
        calls.append(request.method)
        if len(calls) == 2:
            return httpx.Response(422)
        return httpx.Response(
            200, headers={"x-fal-billable-units": "1"}, json={"images": [{"url": encoded}]}
        )

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **_: mock_client(transport=httpx.MockTransport(rejected_then_success)),
    )
    output = tmp_path / "resumable"
    assert run_nano(tmp_path, output, "fake-secret") == 1
    assert len(calls) == 2
    score = output / "review" / "score.csv"
    score.write_text(score.read_text().replace(",,,,", ",4,no,yes,before resume"))
    assert run_nano(tmp_path, output, "fake-secret", resume=True) == 35
    assert len(calls) == 36
    assert "before resume" in score.read_text()
    assert run_nano(tmp_path, output, "fake-secret", resume=True) == 35
    assert len(calls) == 36
    attempts = [json.loads(row) for row in (output / "attempts.jsonl").read_text().splitlines()]
    assert len({row["request_sha256"] for row in attempts}) == 36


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
