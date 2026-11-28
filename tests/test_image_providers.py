"""Exercise both managed adapter protocols with HTTP recorded entirely in-process."""

import base64
import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from slopepack.image_experiments import Budget, Consent, ImageExperiment
from slopepack.image_providers import CAP_MICROUSD, GeminiImageProvider, OpenAIImageProvider
from tests import test_image_experiments
from tests.test_image_experiments import png, request

bundle = test_image_experiments.bundle


@pytest.mark.parametrize(
    ("provider_type", "cost"), [(OpenAIImageProvider, 945), (GeminiImageProvider, 67213)]
)
def test_same_request_uses_documented_image_wire_format(
    tmp_path: Path, bundle: Path, provider_type, cost: int
) -> None:
    case = replace(request(bundle), output_size=(1024, 1024))
    output = png(130, 1024, 1024)
    encoded = base64.b64encode(output).decode()
    calls = 0

    def receive(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if provider_type is OpenAIImageProvider:
            assert req.url == "https://api.openai.com/v1/images/edits"
            assert req.headers["authorization"] == "Bearer fixture-key"
            body = req.read()
            assert b'name="image[]"; filename="rgb.png"' in body
            assert case.controls[0].content in body
            assert b"gpt-image-2.6-flare" in body and b"1024x1024" in body
            return httpx.Response(
                200,
                json={
                    "data": [{"b64_json": encoded}],
                    "usage": {
                        "input_tokens_details": {"text_tokens": 9, "image_tokens": 75},
                        "output_tokens": 10,
                    },
                },
            )
        assert req.url == "https://generativelanguage.googleapis.com/v1beta/interactions"
        assert req.headers["x-goog-api-key"] == "fixture-key"
        body = json.loads(req.read())
        assert body["store"] is False and body["model"] == "gemini-3.1-flash-image"
        assert body["generation_config"]["max_output_tokens"] == 4096
        assert body["response_format"] == {
            "type": "image",
            "mime_type": "image/png",
            "aspect_ratio": "1:1",
            "image_size": "1K",
        }
        assert base64.b64decode(body["input"][1]["data"]) == case.controls[0].content
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "model": body["model"] + "-2026-11-28",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "image",
                                "mime_type": "image/png",
                                "data": encoded,
                            }
                        ],
                    }
                ],
                "usage": {
                    "total_input_tokens": 25,
                    "total_output_tokens": 1120,
                    "output_tokens_by_modality": [{"modality": "image", "tokens": 1120}],
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(receive)) as client:
        provider = provider_type(client, "fixture-key")
        folder = tmp_path / "provider-run"
        experiment = ImageExperiment(folder, Budget(CAP_MICROUSD))
        assert experiment.run(case, provider, dry_run=True).status == "dry_run"
        assert calls == 0
        consent = Consent.for_request(case, provider.capabilities)
        result = experiment.run(case, provider, consent=consent)
        assert result.status == "success" and result.content == output
        assert calls == 1 and experiment.budget.spent == cost
        log = (folder / "attempts.jsonl").read_text()
        assert "fixture-key" not in log and encoded[:40] not in log
        manifest = json.loads(log)
        assert manifest["model"] == provider.capabilities.model
        assert manifest["effective_model"] == (
            provider.capabilities.model + "-2026-11-28"
            if provider_type is GeminiImageProvider
            else None
        )
        assert manifest["cost_basis"] == "estimate"


def test_provider_failure_is_safe_and_consumes_reservation(tmp_path: Path, bundle: Path) -> None:
    case = replace(request(bundle), output_size=(1024, 1024))
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(503, text="body may contain fixture-key")
        )
    ) as client:
        folder = tmp_path / "error"
        provider = GeminiImageProvider(client, "fixture-key")
        experiment = ImageExperiment(folder, Budget(CAP_MICROUSD))
        consent = Consent.for_request(case, provider.capabilities)
        assert experiment.run(case, provider, consent=consent, max_attempts=2).status == "budget"
        assert experiment.budget.spent == CAP_MICROUSD
        assert "fixture-key" not in (folder / "attempts.jsonl").read_text()


def test_dry_run_rejects_invalid_payload_without_cost(tmp_path: Path, bundle: Path) -> None:
    bad = replace(request(bundle), output_size=(1024, 1024), prompt="x" * 4001)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("network used"))
    ) as client:
        provider = GeminiImageProvider(client, "fixture-key")
        experiment = ImageExperiment(tmp_path / "invalid", Budget(CAP_MICROUSD))
        with pytest.raises(ValueError, match="bounded 1K"):
            experiment.run(bad, provider, dry_run=True)
        with pytest.raises(ValueError, match="bounded 1K"):
            experiment.run(bad, provider, consent=Consent.for_request(bad, provider.capabilities))
        assert experiment.budget.spent == 0


def test_multiple_images_over_cap_preserve_usage_without_publishing(
    tmp_path: Path, bundle: Path
) -> None:
    case = replace(request(bundle), output_size=(1024, 1024))
    response = {
        "status": "completed",
        "steps": [
            {
                "type": "model_output",
                "content": [{"type": "image", "mime_type": "image/png", "data": "placeholder"}] * 5,
            }
        ],
        "usage": {
            "total_input_tokens": 10,
            "total_output_tokens": 5600,
            "output_tokens_by_modality": [{"modality": "image", "tokens": 5600}],
        },
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as client:
        provider = GeminiImageProvider(client, "fixture-key")
        folder = tmp_path / "over-cap"
        run = ImageExperiment(folder, Budget(CAP_MICROUSD))
        consent = Consent.for_request(case, provider.capabilities)
        assert run.run(case, provider, consent=consent).status == "failed"
        assert run.run(case, provider, consent=consent).status == "budget"
        assert run.budget.spent == 336005
        assert json.loads((folder / "attempts.jsonl").read_bytes())["error_code"] == "over_cap"
        assert not (folder / "images").exists()
