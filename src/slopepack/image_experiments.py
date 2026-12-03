"""Offline-first, revision-bound experiment harness for image providers."""

import hashlib
import json
import sqlite3
import struct
import zlib
from collections import deque
from collections.abc import Iterable
from contextlib import closing
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event, Lock
from time import perf_counter
from typing import Literal, Protocol

from slopepack.render_controls import json_bytes, prepare_render, read_asset
from slopepack.scene_contract import AssetRef


class Control(StrEnum):
    rgb = "rgb"
    clay = "clay"
    reference_depth = "reference_depth"
    reference_edges = "reference_edges"
    native_mask = "native_mask"
    native_depth = "native_depth"
    native_edges = "native_edges"


_NAMED_PASSES = {
    Control.rgb: "rgb",
    Control.clay: "clay",
    Control.reference_depth: "depth",
    Control.reference_edges: "edges",
    Control.native_mask: "edit_mask",
    Control.native_depth: "depth",
    Control.native_edges: "edges",
}
ErrorCode = Literal[
    "transient", "rejected", "provider_error", "cancelled", "over_cap", "invalid_image"
]
_CODES = frozenset(
    {"transient", "rejected", "provider_error", "cancelled", "over_cap", "invalid_image"}
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _amount(value: object) -> bool:
    return type(value) is int and 0 <= value <= 10**12


@dataclass(frozen=True)
class Capabilities:
    provider: str
    model: str
    external: bool
    controls: frozenset[Control]
    max_reference_images: int
    output_sizes: tuple[tuple[int, int], ...]
    retention: str
    seed: bool
    attempt_cap_microusd: int

    def __post_init__(self) -> None:
        if not _amount(self.attempt_cap_microusd) or not _amount(self.max_reference_images):
            raise ValueError("provider limits must be nonnegative")
        if self.external and not self.attempt_cap_microusd:
            raise ValueError("external provider requires a positive per-attempt cost cap")


@dataclass(frozen=True)
class Artifact:
    control: Control
    sha256: str
    content: bytes


@dataclass(frozen=True)
class ImageRequest:
    revision_sha256: str
    source_manifest_sha256: str
    camera_sha256: str
    input_size: tuple[int, int]
    output_size: tuple[int, int]
    controls: tuple[Artifact, ...]
    prompt: str
    seed: int | None = None
    sample_id: str | None = None

    def fingerprint(self) -> str:
        return _sha(
            json_bytes(
                {
                    "revision": self.revision_sha256,
                    "scene": self.source_manifest_sha256,
                    "camera": self.camera_sha256,
                    "input_size": self.input_size,
                    "output_size": self.output_size,
                    "controls": [(item.control.value, item.sha256) for item in self.controls],
                    "prompt_sha256": _sha(self.prompt.encode()),
                    "seed": self.seed,
                    "sample_id": self.sample_id,
                }
            )
        )


def make_request(
    scene: Path,
    camera: str,
    bundle: Path,
    controls: Iterable[Control],
    prompt: str,
    *,
    output_size: tuple[int, int] | None = None,
    seed: int | None = None,
    sample_id: str | None = None,
) -> ImageRequest:
    _, expected = prepare_render(scene, camera)
    actual = json.loads(bundle.read_bytes())
    for key in (
        "source_manifest_sha256",
        "accepted_surface_sha256",
        "revision_sha256",
        "camera_sha256",
        "camera_id",
        "width_px",
        "height_px",
    ):
        if actual.get(key) != expected[key]:
            raise ValueError(f"render bundle mismatch: {key}")
    root = bundle.parent.resolve()
    requested = tuple(controls)
    if not requested or len(set(requested)) != len(requested):
        raise ValueError("select at least one distinct control")
    artifacts = []
    for control in requested:
        record = actual.get("passes", {}).get(_NAMED_PASSES[control])
        if record is None:
            raise ValueError(f"render bundle has no {control.value} control")
        asset = AssetRef(path=record["file"], sha256=record["sha256"])
        artifacts.append(Artifact(control, asset.sha256, read_asset(root, asset)))
    size = expected["width_px"], expected["height_px"]
    return ImageRequest(
        expected["revision_sha256"],
        expected["source_manifest_sha256"],
        expected["camera_sha256"],
        size,
        output_size if output_size is not None else size,
        tuple(artifacts),
        prompt,
        seed,
        sample_id,
    )


@dataclass(frozen=True)
class Consent:
    """Explicit approval of one full external request, including all upload bytes."""

    provider: str
    model: str
    request_sha256: str

    @classmethod
    def for_request(cls, request: ImageRequest, caps: Capabilities) -> "Consent":
        return cls(caps.provider, caps.model, request.fingerprint())


@dataclass(frozen=True)
class ProviderImage:
    content: bytes
    cost_microusd: int
    effective_model: str | None = None
    cost_basis: Literal["confirmed", "estimate", "reserved"] = "confirmed"


class ProviderError(Exception):
    def __init__(self, code: ErrorCode) -> None:
        if code not in _CODES:
            raise ValueError("unknown adapter error code")
        self.code = code
        super().__init__(code)


class ImageProvider(Protocol):
    @property
    def capabilities(self) -> Capabilities: ...

    def generate(self, request: ImageRequest, cancelled: Event) -> ProviderImage: ...


class DeterministicBaseline:
    capabilities = Capabilities(
        "slopepack",
        "deterministic-v1",
        False,
        frozenset({Control.rgb}),
        1,
        (),
        "local only",
        False,
        0,
    )

    def generate(self, request: ImageRequest, cancelled: Event) -> ProviderImage:
        if cancelled.is_set():
            raise ProviderError("cancelled")
        return ProviderImage(request.controls[0].content, 0)


class MockProvider:
    def __init__(
        self,
        capabilities: Capabilities,
        scripted: Iterable[ProviderImage | Exception],
    ) -> None:
        self.capabilities = capabilities
        self._script = deque(scripted)
        self.calls = 0

    def generate(self, request: ImageRequest, cancelled: Event) -> ProviderImage:
        self.calls += 1
        if cancelled.is_set():
            raise ProviderError("cancelled")
        result = self._script.popleft()
        if isinstance(result, Exception):
            raise result
        return result


def png_dimensions(image: bytes) -> tuple[int, int]:
    """Validate PNG framing, chunk integrity and the declared pixel grid."""
    if len(image) < 45 or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG")
    pos = 8
    size = None
    has_pixels = False
    while pos + 12 <= len(image):
        length, kind = struct.unpack_from(">I4s", image, pos)
        end = pos + 12 + length
        if end > len(image):
            break
        checksum = struct.unpack_from(">I", image, end - 4)[0]
        if zlib.crc32(image[pos + 4 : end - 4]) != checksum:
            break
        if pos == 8 and kind == b"IHDR" and length == 13:
            size = struct.unpack_from(">II", image, pos + 8)
        if kind == b"IDAT" and length > 0:
            has_pixels = True
        if kind == b"IEND" and size and min(size) > 0 and length == 0:
            if has_pixels and end == len(image):
                return size
            break
        pos = end
    raise ValueError("invalid PNG")


class Budget:
    """Durable aggregate reservation. An unsettled dispatch retains its reservation."""

    def __init__(self, limit_microusd: int) -> None:
        if not _amount(limit_microusd):
            raise ValueError("budget limit must be a nonnegative integer in microdollars")
        self.limit_microusd = limit_microusd
        self._path: Path | None = None

    def attach(self, path: Path) -> None:
        path = path.resolve()
        if self._path is not None and self._path != path:
            raise ValueError("budget is already attached to another experiment")
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS budget (id INTEGER PRIMARY KEY, cap INTEGER, "
                "spent INTEGER, pending INTEGER)"
            )
            db.execute("INSERT OR IGNORE INTO budget VALUES (1, ?, 0, 0)", (self.limit_microusd,))
            (cap,) = db.execute("SELECT cap FROM budget WHERE id = 1").fetchone()
            if cap != self.limit_microusd:
                raise ValueError("existing experiment has a different approved cap")
        self._path = path

    def _connect(self) -> sqlite3.Connection:
        if self._path is None or not self._path.is_file():
            raise ValueError("budget ledger is unavailable")
        return sqlite3.connect(self._path.as_uri() + "?mode=rw", uri=True)

    @property
    def spent(self) -> int:
        with closing(self._connect()) as db:
            return db.execute("SELECT spent FROM budget WHERE id = 1").fetchone()[0]

    @property
    def remaining(self) -> int:
        """What can still be reserved: the cap minus what is spent and what is pending."""
        with closing(self._connect()) as db:
            cap, spent, pending = db.execute(
                "SELECT cap, spent, pending FROM budget WHERE id = 1"
            ).fetchone()
        return cap - spent - pending

    def reserve(self, maximum: int) -> bool:
        with closing(self._connect()) as db, db:
            return (
                db.execute(
                    "UPDATE budget SET pending = pending + ? WHERE id = 1 "
                    "AND spent + pending + ? <= cap",
                    (maximum, maximum),
                ).rowcount
                == 1
            )

    def settle(self, reserved: int, charged: int) -> None:
        with closing(self._connect()) as db, db:
            changed = db.execute(
                "UPDATE budget SET pending = pending - ?, spent = spent + ? "
                "WHERE id = 1 AND pending >= ?",
                (reserved, charged, reserved),
            ).rowcount
            if changed != 1:
                raise ValueError("provider attempt has no budget reservation")


@dataclass(frozen=True)
class Result:
    status: Literal["success", "cached", "dry_run", "budget", "cancelled", "failed"]
    image_sha256: str | None = None
    content: bytes | None = None
    maximum_charge_microusd: int = 0


def _atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def _check_request(request: ImageRequest, capabilities: Capabilities) -> None:
    requested = {item.control for item in request.controls}
    if any(_sha(item.content) != item.sha256 for item in request.controls):
        raise ValueError("control digest mismatch")
    unsupported = requested - capabilities.controls
    if unsupported:
        raise ValueError("unsupported controls: " + ", ".join(sorted(unsupported)))
    references = {Control.rgb, Control.clay, Control.reference_depth, Control.reference_edges}
    if len(requested & references) > capabilities.max_reference_images:
        raise ValueError("provider reference image limit exceeded")
    if min(request.output_size) <= 0 or (
        capabilities.output_sizes and request.output_size not in capabilities.output_sizes
    ):
        raise ValueError("unsupported output resolution")
    if request.seed is not None and not capabilities.seed:
        raise ValueError("provider does not support seed")
    if capabilities.provider == "slopepack" and request.input_size != request.output_size:
        raise ValueError("deterministic baseline retains the input resolution")


class ImageExperiment:
    def __init__(self, root: Path, budget: Budget) -> None:
        self.root = root
        self.budget = budget
        self.budget.attach(root / "budget.sqlite")
        self._log_lock = Lock()

    def _record(self, data: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self._log_lock, (self.root / "attempts.jsonl").open("ab") as stream:
            stream.write(json_bytes(data))

    def run(
        self,
        request: ImageRequest,
        provider: ImageProvider,
        *,
        consent: Consent | None = None,
        cancelled: Event | None = None,
        max_attempts: int = 1,
        dry_run: bool = False,
    ) -> Result:
        if not 1 <= max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        caps = provider.capabilities
        _check_request(request, caps)
        validate = getattr(provider, "validate_request", None)
        if validate is not None:
            validate(request)
        cap = caps.attempt_cap_microusd
        if dry_run:
            return Result("dry_run", maximum_charge_microusd=cap * max_attempts)
        token = cancelled if cancelled is not None else Event()
        if token.is_set():
            return Result("cancelled")
        fingerprint = request.fingerprint()
        identity = Consent(caps.provider, caps.model, fingerprint)
        key = _sha(json_bytes(asdict(identity)))
        cached = self.root / "cache" / f"{key}.json"
        if cached.is_file():
            entry = json.loads(cached.read_bytes())
            if entry.get("request_key") != key:
                raise ValueError("cache request binding mismatch")
            ref = AssetRef(path=f"images/{entry['sha256']}.png", sha256=entry["sha256"])
            try:
                image = read_asset(self.root.resolve(), ref)
            except (OSError, ValueError) as error:
                raise ValueError("cache digest or artifact mismatch") from error
            return Result("cached", ref.sha256, image)
        if caps.external and consent != identity:
            raise PermissionError(
                "explicit upload consent for this exact provider request is required"
            )

        for attempt in range(1, max_attempts + 1):
            if token.is_set():
                return Result("cancelled")
            if not self.budget.reserve(cap):
                return Result("budget")
            if token.is_set():
                self.budget.settle(cap, 0)
                return Result("cancelled")
            started = perf_counter()
            image, code, charged = self._attempt(request, provider, token, cap)
            self.budget.settle(cap, charged)
            digest = _sha(image.content) if image is not None else None
            self._record(
                {
                    "request_sha256": fingerprint,
                    "provider": caps.provider,
                    "model": caps.model,
                    "effective_model": image.effective_model if image is not None else None,
                    "revision_sha256": request.revision_sha256,
                    "camera_sha256": request.camera_sha256,
                    "controls": [item.control.value for item in request.controls],
                    "attempt": attempt,
                    "error_code": code,
                    "cost_microusd": charged,
                    "cost_basis": image.cost_basis if image is not None else "reserved",
                    "latency_ms": round((perf_counter() - started) * 1000),
                    "image_sha256": digest,
                }
            )
            if token.is_set() or code == "cancelled":
                return Result("cancelled")
            if image is not None and digest is not None:
                _atomic(self.root / "images" / f"{digest}.png", image.content)
                _atomic(cached, json_bytes({"sha256": digest, "request_key": key}))
                return Result("success", digest, image.content)
            if code != "transient":
                break
        return Result("failed")

    @staticmethod
    def _attempt(
        request: ImageRequest,
        provider: ImageProvider,
        token: Event,
        cap: int,
    ) -> tuple[ProviderImage | None, ErrorCode | None, int]:
        try:
            image = provider.generate(request, token)
            if not _amount(image.cost_microusd):
                return None, "provider_error", cap
            if image.cost_microusd > cap:
                return None, "over_cap", image.cost_microusd
            try:
                if png_dimensions(image.content) != request.output_size:
                    return None, "invalid_image", image.cost_microusd
            except ValueError:
                return None, "invalid_image", image.cost_microusd
            return image, None, image.cost_microusd
        except ProviderError as error:
            return None, error.code, cap
        except Exception:  # noqa: BLE001 - external exception text may contain credentials or data
            return None, "provider_error", cap
