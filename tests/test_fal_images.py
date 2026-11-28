"""Verify fal requests using an in-process HTTP transport."""

import base64
import json
import struct
import zlib
from dataclasses import replace
from threading import Event

import httpx
import pytest

from slopepack.fal_images import FLARE, NANO, NANO_ORIGINAL, PNG_URI, FalImageProvider
from slopepack.image_experiments import Budget, Consent, ImageExperiment, ProviderError
from tests import test_image_experiments as fixtures
from tests.fal_bakeoff_live import review_png

bundle = fixtures.bundle


@pytest.mark.parametrize(("model", "price"), [(NANO, 80_000), (NANO_ORIGINAL, 39_800)])
def test_fal_uses_one_private_inline_request(tmp_path, bundle, model, price):
    case = replace(fixtures.request(bundle), output_size=(1024, 1024))
    output = fixtures.png(110, 1024, 1024)
    calls = []

    def transport(req):
        calls.append(req.url.host)
        assert str(req.url) == "https://fal.run/" + model
        assert req.headers["authorization"] == "Key fake-secret"
        assert req.headers["x-fal-store-io"] == "0"
        assert req.headers["x-fal-no-retry"] == "1"
        body = json.loads(req.content)
        assert body["sync_mode"] is True and body["num_images"] == 1
        assert body["aspect_ratio"] == "1:1"
        if model == NANO:
            assert body["enable_web_search"] is body["enable_image_search"] is False
        else:
            assert not {"resolution", "enable_web_search", "limit_generations"} & body.keys()
        assert (
            base64.b64decode(body["image_urls"][0].removeprefix(PNG_URI))
            == case.controls[0].content
        )
        return httpx.Response(
            200,
            headers={"x-fal-billable-units": "1"},
            json={
                "images": [{"url": PNG_URI + base64.b64encode(output).decode()}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        provider = FalImageProvider(http, "fake-secret", model, allow_live_nano=True)
        experiment = ImageExperiment(tmp_path / "fal", Budget(300_000))
        assert experiment.run(case, provider, dry_run=True).status == "dry_run"
        assert not calls
        consent = Consent.for_request(case, provider.capabilities)
        assert experiment.run(case, provider, consent=consent).content == output
        assert calls == ["fal.run"] and experiment.budget.spent == price
        assert "fake-secret" not in (tmp_path / "fal/attempts.jsonl").read_text()


@pytest.mark.parametrize("endpoint", [FLARE, NANO])
def test_fal_default_never_dispatches(tmp_path, bundle, endpoint):
    case = replace(fixtures.request(bundle), output_size=(1024, 1024))

    def transport(_):
        pytest.fail("unexpected fal HTTP request")

    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        provider = FalImageProvider(
            http, "fake-secret", endpoint, allow_live_nano=endpoint == FLARE
        )
        experiment = ImageExperiment(tmp_path / "fal", Budget(0))
        assert experiment.run(case, provider, dry_run=True).status == "dry_run"
        with pytest.raises(ProviderError, match="rejected"):
            provider.generate(case, Event())


def test_review_copy_removes_provider_metadata():
    original = fixtures.png(110)
    data = b"Software\0provider-name"
    chunk = b"tEXt" + data
    metadata = struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk))
    assert review_png(original[:-12] + metadata + original[-12:]) == original


@pytest.mark.parametrize(
    ("header", "code"), [("1001", "over_cap"), ("NaN", "provider_error"), ("bad", "provider_error")]
)
def test_invalid_or_excessive_billing_header_fails_closed(bundle, header, code):
    case = replace(fixtures.request(bundle), output_size=(1024, 1024))

    def transport(_):
        return httpx.Response(200, headers={"x-fal-billable-units": header})

    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        provider = FalImageProvider(http, "fake-secret", NANO, allow_live_nano=True)
        with pytest.raises(ProviderError, match=code):
            provider.generate(case, Event())
