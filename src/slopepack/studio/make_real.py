"""Make it real (spec 7.5): a picture for ideas, never a plan.

The browser renders the passes (picture, clay, depth, object ids) from the current camera. The
server turns them into one depth control image and a prompt written from the design, asks the
price first, then makes at most one provider call per request. The result is watermarked inside the
pixels and stored with the hashes of everything it came from, with the role `illustrative`. It
never feeds a number, a check or an export.
"""

import hashlib
import json
import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from typing import Any, get_args

import httpx
import numpy as np
from pydantic import ValidationError

from slopepack import paint, png, watermark
from slopepack.fal_images import FLUX_DEPTH, LIMITS, FalImageProvider
from slopepack.image_experiments import (
    Artifact,
    Budget,
    Consent,
    Control,
    ImageExperiment,
    ImageProvider,
    ImageRequest,
    png_dimensions,
)
from slopepack.project import LotPaths
from slopepack.render_controls import json_bytes, save_controls
from slopepack.scene_contract import Camera
from slopepack.studio import oplog
from slopepack.studio.core import Job, StudioError, studio_dir, trusted, write_json
from slopepack.studio.design import Draft, PaintClass, Slot, imported_options, read_draft
from slopepack.studio.engine import require_revision

KEY_VARIABLE = "FAL_KEY"
PROJECT_BUDGET_MICROUSD = 500_000  # the owner sets the real figure; this many pictures at most
SIZE = (1024, 768)
ATTEMPT_CAP_MICROUSD = LIMITS[FLUX_DEPTH][0]

SENT = [
    "A grey depth picture of your yard from the camera you see, with no colours or labels.",
    "A short description of the kinds of object, plants and ground cover in the option.",
]
NOT_SENT = [
    "Your address, parcel number or project name.",
    "Coordinates, numbers from the checks, scans or photos.",
    "Other options or your chat messages.",
]

PHRASES = {
    "deck": "a timber deck with a plain railing",
    "pergola": "a timber pergola with open slats",
    "fire_pit": "a round stone fire pit",
    "planting": "a planting bed with mulch",
    "fence": "a wooden privacy fence",
    "planter": "a raised timber planter box",
    "bench": "a wooden garden bench",
    "shed_pad": "a small gravel pad for a shed",
    "play_area": "a play area with soft surfacing",
}
GROUND = {name: name for name in get_args(PaintClass)}
TERRACE = "a levelled terrace with a low retaining edge"


def prompt_for(*, kinds: list[str], species: list[str], terrace: bool, paint: list[str]) -> str:
    """One line per region: object kinds in alphabetical order, then plants, terrace, ground."""
    parts = [f"{kind}: {PHRASES[kind]}" for kind in sorted(set(kinds))]
    if species:
        parts.append("plants: " + ", ".join(dict.fromkeys(species)))
    if terrace:
        parts.append(f"terrace: {TERRACE}")
    classes = sorted(set(paint), key=paint_order)
    if classes:
        parts.append("ground: " + ", ".join(GROUND[name] for name in classes))
    return (
        "A photograph of a Calgary backyard in summer, taken from the viewpoint of the depth "
        "image. Keep every shape, edge and position exactly as in the depth image. "
        "Regions: " + "; ".join(parts) + ". Natural light, no people, no text."
    )


def paint_order(name: str) -> int:
    return paint.CLASSES.index(name)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _folder(lot: LotPaths):
    return studio_dir(lot) / "make_real"


def _experiment(lot: LotPaths) -> ImageExperiment:
    ledger = _folder(lot) / "experiment" / "budget.sqlite"
    if ledger.is_file():  # the owner can change the project figure: move the stored cap to it
        with closing(sqlite3.connect(ledger)) as db, db:
            db.execute("UPDATE budget SET cap = ? WHERE id = 1", (PROJECT_BUDGET_MICROUSD,))
    return ImageExperiment(_folder(lot) / "experiment", Budget(PROJECT_BUDGET_MICROUSD))


def depth_control_png(depth: np.ndarray, valid: np.ndarray) -> bytes:
    """Grey control picture: near is bright (inverse depth over 1..255), no object is 0."""
    out = np.zeros(depth.shape, dtype=np.uint8)
    inverse = 1.0 / depth[valid].astype(np.float64)
    low, high = float(inverse.min()), float(inverse.max())
    span = high - low
    scaled = np.full(inverse.shape, 255.0) if span == 0 else 1 + (inverse - low) / span * 254
    out[valid] = np.rint(scaled).astype(np.uint8)
    return png.encode(out)


def status(lot: LotPaths) -> dict:
    budget = _experiment(lot).budget
    available = bool(os.environ.get(KEY_VARIABLE))
    records = sorted((_folder(lot) / "records").glob("*.json"))
    return {
        "available": available,
        "reason": None if available else f"Make it real is off: set {KEY_VARIABLE}.",
        "model": FLUX_DEPTH,
        "price_microusd": ATTEMPT_CAP_MICROUSD,
        "spent_microusd": budget.spent,
        "pictures_left": max(0, budget.remaining) // ATTEMPT_CAP_MICROUSD,
        "sends": SENT,
        "not_sent": NOT_SENT,
        "records": [path.stem for path in records[-20:]],
    }


def default_provider() -> ImageProvider:
    key = os.environ.get(KEY_VARIABLE)
    if not key:
        raise StudioError("image_unavailable", f"Make it real is off: set {KEY_VARIABLE}.")
    return FalImageProvider(httpx.Client(), key, FLUX_DEPTH, allow_live_nano=True)


def _bad(message: str) -> StudioError:
    return StudioError("make_real_input", message)


def _draft(lot: LotPaths, current: dict) -> Draft:
    raw = (
        current["draft"] if "draft" in current else imported_options(lot)[0].model_dump(mode="json")
    )
    return read_draft(raw)


def _regions(draft: Draft, option: Slot, ids: set[str]) -> dict[str, Any]:
    return {
        "kinds": [o.kind for o in draft.objects if o.option == option and o.id in ids],
        "species": [p.species for p in draft.plants if p.option == option],
        "terrace": any(s.option == option and s.kind == "terrace" for s in draft.stamps),
        "paint": list(draft.paint.classes) if draft.paint else [],
    }


def prepare(
    lot: LotPaths,
    expected: int,
    *,
    option: Slot,
    camera: dict,
    passes: dict[str, bytes],
    objects: list[dict],
    sample: int = 0,
) -> dict:
    """Store the passes and the request; send nothing. Returns what the confirm panel shows."""
    trusted(lot)
    current = require_revision(lot, expected)
    draft = _draft(lot, current)
    if option not in draft.options:
        raise _bad("That option does not exist.")
    try:
        cam = Camera.model_validate(camera)
    except (ValidationError, ValueError):
        raise _bad("The camera is not a valid perspective camera.") from None
    if (cam.width_px, cam.height_px) != SIZE or cam.projection.type != "perspective":
        raise _bad(f"Use a perspective camera at {SIZE[0]} by {SIZE[1]} pixels.")
    listed = sorted(objects, key=lambda item: item["code"])
    if [item["code"] for item in listed] != list(range(1, len(listed) + 1)):
        raise _bad("Object codes must be 1, 2, 3 and so on, each used once.")
    known = {o.id: o.kind for o in draft.objects if o.option == option}
    if any(known.get(item["id"]) != item["kind"] for item in listed):
        raise _bad("An object in the picture is not in this option.")
    cells = SIZE[0] * SIZE[1]
    if len(passes["ids"]) != cells * 4 or len(passes["depth"]) != cells * 4:
        raise _bad("The depth and object passes must be 32-bit and the size of the picture.")
    for name in ("rgb", "clay"):
        try:
            if png_dimensions(passes[name]) != SIZE:
                raise ValueError
        except ValueError:
            raise _bad(f"The {name} pass must be a PNG at {SIZE[0]} by {SIZE[1]}.") from None
    ids = np.frombuffer(passes["ids"], dtype="<u4").reshape(SIZE[1], SIZE[0])
    depth = np.frombuffer(passes["depth"], dtype="<f4").reshape(SIZE[1], SIZE[0])
    valid = ids != 0
    if not valid.any() or ids.max() > len(listed):
        raise _bad("The object pass shows no object, or a code that is not listed.")
    camera_json = cam.model_dump(mode="json")
    camera_sha = _sha(json_bytes(camera_json))
    revision_sha = oplog.digest(
        current["draft"] if "draft" in current else draft.model_dump(mode="json")
    )
    kinds = sorted({item["kind"] for item in listed})
    metadata = {
        "version": 1,
        "camera_id": cam.id,
        "camera_sha256": camera_sha,
        "revision_sha256": revision_sha,
        "width_px": SIZE[0],
        "height_px": SIZE[1],
        "objects": [
            {
                "code": item["code"],
                "id": item["id"],
                "kind": item["kind"],
                "role": "design",
                "protected": False,
                "semantic_code": kinds.index(item["kind"]) + 1,
            }
            for item in listed
        ],
    }
    bundle = _sha(json_bytes([metadata, [_sha(passes[k]) for k in sorted(passes)]]))[:32]
    folder = _folder(lot) / "bundles" / bundle
    folder.mkdir(parents=True, exist_ok=True)
    try:
        render = save_controls(folder, metadata, passes["rgb"], passes["clay"], ids, depth)
    except ValueError as err:
        raise _bad(str(err)) from None
    control = depth_control_png(np.where(valid, depth, np.float32(np.nan)), valid)
    (folder / "depth-control.png").write_bytes(control)
    prompt = prompt_for(**_regions(draft, option, {item["id"] for item in listed}))
    seed = int(_sha(render.read_bytes())[:8], 16) % 2**31
    request = ImageRequest(
        revision_sha,
        _sha(render.read_bytes()),
        camera_sha,
        SIZE,
        SIZE,
        (Artifact(Control.reference_depth, _sha(control), control),),
        prompt,
        seed,
        f"{option}:{sample}",
    )
    fingerprint = request.fingerprint()
    (_folder(lot) / "requests").mkdir(parents=True, exist_ok=True)
    write_json(
        _folder(lot) / "requests" / f"{fingerprint}.json",
        {
            "bundle": bundle,
            "option": option,
            "expected": expected,
            "revision_sha256": revision_sha,
            "camera": camera_json,
            "prompt": prompt,
            "seed": seed,
            "sample_id": f"{option}:{sample}",
        },
    )
    info = status(lot)
    return {
        "request_sha256": fingerprint,
        "price_microusd": ATTEMPT_CAP_MICROUSD,
        "pictures_left": info["pictures_left"],
        "prompt": prompt,
        "sends": SENT,
        "not_sent": NOT_SENT,
        "available": info["available"],
        "reason": info["reason"],
    }


def _load_request(lot: LotPaths, fingerprint: str) -> tuple[ImageRequest, dict]:
    path = _folder(lot) / "requests" / f"{fingerprint}.json"
    if len(fingerprint) != 64 or not all(c in "0123456789abcdef" for c in fingerprint):
        raise StudioError("make_real_input", "Prepare the picture again.")
    if not path.is_file():
        raise StudioError("make_real_input", "Prepare the picture again.")
    saved = json.loads(path.read_text())
    folder = _folder(lot) / "bundles" / saved["bundle"]
    render = (folder / "render.json").read_bytes()
    control = (folder / "depth-control.png").read_bytes()
    request = ImageRequest(
        saved["revision_sha256"],
        _sha(render),
        _sha(json_bytes(saved["camera"])),
        SIZE,
        SIZE,
        (Artifact(Control.reference_depth, _sha(control), control),),
        saved["prompt"],
        saved["seed"],
        saved["sample_id"],
    )
    if request.fingerprint() != fingerprint:
        raise StudioError("make_real_input", "Prepare the picture again.")
    return request, saved | {"render": json.loads(render)}


def run(
    lot: LotPaths,
    job: Job,
    expected: int,
    *,
    request_sha256: str,
    acknowledged: bool,
    provider: Callable[[], ImageProvider],
) -> dict:
    """At most one provider call. Refused with no network use when the budget cannot pay."""
    if not acknowledged:
        raise StudioError(
            "image_consent", "Say that you agree to send the picture before making it."
        )
    trusted(lot)
    current = require_revision(lot, expected)
    request, saved = _load_request(lot, request_sha256)
    draft = current["draft"] if "draft" in current else _draft(lot, current).model_dump(mode="json")
    if oplog.digest(draft) != request.revision_sha256:
        raise StudioError("stale", "The design changed. Prepare the picture again.", status=409)
    experiment = _experiment(lot)
    if experiment.budget.remaining < ATTEMPT_CAP_MICROUSD:
        raise StudioError(
            "image_budget",
            "This project has no pictures left. Nothing was sent and nothing was charged.",
        )
    spent_before = experiment.budget.spent
    adapter = provider()
    consent = Consent.for_request(request, adapter.capabilities)
    result = job.step(
        "Painting the picture",
        lambda: experiment.run(request, adapter, consent=consent),
    )
    charged = experiment.budget.spent - spent_before
    if result.status == "budget":
        raise StudioError("image_budget", "This project has no pictures left. Nothing was sent.")
    if result.status != "success" and result.status != "cached" or result.content is None:
        note = "Nothing was charged." if charged == 0 else "The attempt was charged."
        raise StudioError(
            "image_failed", f"The picture service did not give a picture. {note} Try again.",
            retryable=True,
        )  # fmt: skip
    try:
        marked = watermark.apply(result.content)
    except ValueError:
        raise StudioError(
            "image_failed",
            "The picture came back in a form that cannot be marked, so it was not kept. "
            "The attempt was charged. Make another picture.",
        ) from None
    sha = _sha(marked)
    folder = _folder(lot)
    (folder / "images").mkdir(parents=True, exist_ok=True)
    (folder / "images" / f"{sha}.png").write_bytes(marked)
    caps = adapter.capabilities
    record = {
        "role": watermark.ROLE,
        "label": watermark.TEXT,
        "option": saved["option"],
        "revision": expected,
        "revision_sha256": request.revision_sha256,
        "camera": saved["camera"],
        "camera_sha256": request.camera_sha256,
        "bundle": saved["bundle"],
        "passes": {name: item["sha256"] for name, item in saved["render"]["passes"].items()},
        "depth_control_sha256": request.controls[0].sha256,
        "prompt": request.prompt,
        "prompt_sha256": _sha(request.prompt.encode()),
        "request_sha256": request_sha256,
        "provider": caps.provider,
        "model": caps.model,
        "cost_microusd": charged,
        "raw_image_sha256": _sha(result.content),
        "image_sha256": sha,
        "from_cache": result.status == "cached",
    }
    (folder / "records").mkdir(parents=True, exist_ok=True)
    if not (folder / "records" / f"{sha}.json").exists():  # a replay keeps the paid record
        write_json(folder / "records" / f"{sha}.json", record)
    return {
        "image_sha256": sha,
        "image": f"images/{sha}.png",
        "label": watermark.TEXT,
        "role": watermark.ROLE,
        "cost_microusd": charged,
        "pictures_left": status(lot)["pictures_left"],
    }
