"""Offline budget, consent, integrity, cache and control tests."""

import json
import struct
import zlib
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from threading import Event

import pytest

from slopepack.image_experiments import (
    Budget,
    Capabilities,
    Consent,
    Control,
    DeterministicBaseline,
    ImageExperiment,
    MockProvider,
    ProviderError,
    ProviderImage,
    make_request,
)
from slopepack.render_controls import json_bytes, prepare_render
from slopepack.scene_contract import AssetRef
from tests.test_scene_contract import FIXTURE


def png(red: int, width: int = 800, height: int = 400) -> bytes:
    def chunk(name: bytes, content: bytes) -> bytes:
        return (
            struct.pack(">I", len(content))
            + name
            + content
            + struct.pack(">I", zlib.crc32(name + content))
        )

    row = b"\0" + bytes((red, 120, 100)) * width
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        (
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)),
            chunk(b"IDAT", zlib.compress(row * height)),
            chunk(b"IEND", b""),
        )
    )


RGB = png(90)
GENERATED = png(100)
SECRET = "fictional-authorization-secret"


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    _, metadata = prepare_render(FIXTURE, "camera:plan")
    (tmp_path / "rgb.png").write_bytes(RGB)
    metadata["passes"] = {
        "rgb": AssetRef(path="rgb.png", sha256=sha256(RGB).hexdigest()).model_dump()
        | {"file": "rgb.png"}
    }
    index = tmp_path / "render.json"
    index.write_bytes(json_bytes(metadata))
    return index


def request(bundle: Path):
    return make_request(FIXTURE, "camera:plan", bundle, [Control.rgb], "A calm garden")


def remote(*results):
    caps = Capabilities(
        "testing", "mock-v1", True, frozenset({Control.rgb}), 1, (), "fake", True, 10
    )
    return MockProvider(caps, results)


def test_baseline_and_cache_integrity(bundle: Path, tmp_path: Path) -> None:
    case = request(bundle)
    experiment = ImageExperiment(tmp_path / "run", Budget(0))
    first = experiment.run(case, DeterministicBaseline())
    assert first.status == "success" and first.content == RGB
    second = experiment.run(case, DeterministicBaseline())
    assert second.status == "cached" and second.content == RGB
    assert first.image_sha256 == second.image_sha256
    with next((tmp_path / "run" / "images").iterdir()).open("ab") as corrupt:
        corrupt.write(b"bad")
    with pytest.raises(ValueError, match="cache digest"):
        experiment.run(case, DeterministicBaseline())


def test_remote_consent_dry_run_and_budget(bundle: Path, tmp_path: Path) -> None:
    case = request(bundle)
    provider = remote(ProviderError("transient"), ProviderImage(GENERATED, 3))
    limited = ImageExperiment(tmp_path / "run", Budget(19))
    assert limited.run(case, provider, dry_run=True).status == "dry_run"
    assert provider.calls == 0 and limited.budget.spent == 0
    with pytest.raises(PermissionError, match="upload consent"):
        limited.run(case, provider)
    consent = Consent.for_request(case, provider.capabilities)
    assert limited.run(case, provider, consent=consent, max_attempts=2).status == "budget"
    assert provider.calls == 1 and limited.budget.spent == 10
    other = remote(ProviderError("transient"), ProviderImage(GENERATED, 3))
    funded = ImageExperiment(tmp_path / "funded", Budget(20))
    assert funded.run(case, other, consent=consent, max_attempts=2).status == "success"
    assert other.calls == 2 and funded.budget.spent == 13


def test_cancellation_and_secret_redaction(bundle: Path, tmp_path: Path) -> None:
    case = request(bundle)
    provider = remote(RuntimeError(f"error using {SECRET}"))
    experiment = ImageExperiment(tmp_path / "run", Budget(20))
    cancelled = Event()
    cancelled.set()
    consent = Consent.for_request(case, provider.capabilities)
    assert (
        experiment.run(case, provider, cancelled=cancelled, consent=consent).status == "cancelled"
    )
    assert provider.calls == 0
    assert experiment.run(case, provider, consent=consent).status == "failed"
    log = (tmp_path / "run" / "attempts.jsonl").read_text()
    assert SECRET not in log and "A calm garden" not in log
    assert json.loads(log)["error_code"] == "provider_error"
    assert experiment.budget.spent == 10


def test_rejects_stale_or_tampered_and_names_unsupported_controls(
    bundle: Path, tmp_path: Path
) -> None:
    case = request(bundle)
    provider = MockProvider(
        Capabilities("mock", "v1", False, frozenset({Control.clay}), 1, (), "none", False, 0), ()
    )
    with pytest.raises(ValueError, match="unsupported controls: rgb"):
        ImageExperiment(tmp_path / "run", Budget(0)).run(case, provider)
    original = bundle.read_bytes()
    changed = json.loads(original)
    changed["revision_sha256"] = "0" * 64
    bundle.write_bytes(json_bytes(changed))
    with pytest.raises(ValueError, match="revision_sha256"):
        request(bundle)
    bundle.write_bytes(original)
    (tmp_path / "rgb.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        request(bundle)


def test_restarted_runs_retain_reservations_and_validate_images(
    bundle: Path, tmp_path: Path
) -> None:
    case = request(bundle)
    provider = remote(ProviderImage(png(1, 4, 4), 10), ProviderImage(GENERATED, 9))
    consent = Consent.for_request(case, provider.capabilities)
    folder = tmp_path / "run"
    first = ImageExperiment(folder, Budget(10))
    assert first.run(case, provider, consent=consent).status == "failed"
    assert json.loads((folder / "attempts.jsonl").read_bytes())["error_code"] == "invalid_image"
    assert not (folder / "images").exists()
    assert (
        ImageExperiment(folder, Budget(10)).run(case, provider, consent=consent).status == "budget"
    )
    assert provider.calls == 1
    with pytest.raises(ValueError, match="integer"):
        Budget(float("nan"))


def test_distinct_trials_and_inflight_cancellation(bundle: Path, tmp_path: Path) -> None:
    first = replace(request(bundle), sample_id="trial-1")
    second = replace(first, sample_id="trial-2")

    class CancellingMock(MockProvider):
        def generate(self, request, cancelled):
            image = super().generate(request, cancelled)
            cancelled.set()
            return image

    provider = CancellingMock(remote().capabilities, [ProviderImage(GENERATED, 3)])
    experiment = ImageExperiment(tmp_path / "trials", Budget(25))
    consent = Consent.for_request(first, provider.capabilities)
    with pytest.raises(PermissionError):
        experiment.run(second, provider, consent=consent)
    assert experiment.run(first, provider, consent=consent).status == "cancelled"
    assert provider.calls == 1 and experiment.budget.spent == 3
    assert not (tmp_path / "trials" / "images").exists()
