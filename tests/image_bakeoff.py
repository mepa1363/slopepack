"""Prepare the offline C3 matrix, control artifacts and blinded review inputs."""

import argparse
import csv
import json
import random
import shutil
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import numpy as np

from slopepack.fal_images import FLARE, NANO, NANO_ORIGINAL, FalImageProvider
from slopepack.image_experiments import Budget, Control, ImageExperiment, make_request
from slopepack.image_providers import SIZE, GeminiImageProvider, OpenAIImageProvider
from slopepack.qa_calibration import content_sha256
from slopepack.render_controls import json_bytes, prepare_render, read_asset
from slopepack.render_three import render_three
from slopepack.scene_contract import AssetRef, SceneManifest, project_to_local, project_to_pixel
from tests.spatial_benchmark import build_benchmark

PROMPT = (
    "Re-light this synthetic outdoor design as a natural daylight architectural photograph. "
    "Keep the exact camera and framing, terrain grade, terrace breaks, walls, trees to retain, "
    "roof and site boundaries. Preserve occluded surfaces and the footprint of every feature. "
    "Change only light and surface appearance. Add no objects."
)
THRESHOLDS = {
    "critical_geometry_changes_per_accepted_image": 0,
    "landmark_error_median_fraction": 0.02,
    "landmark_error_p95_fraction": 0.05,
    "visual_median_out_of_5": 4,
    "first_attempt_usable_fraction": 0.80,
    "median_latency_seconds": 60,
    "usd_per_accepted_still": 1,
}


@dataclass(frozen=True)
class CaseInput:
    name: str
    split: str
    scene: Path
    camera: str
    render: Path


def composite_protected(
    baseline: np.ndarray,
    candidate: np.ndarray,
    protected: np.ndarray,
) -> np.ndarray:
    """Restore the explicit protected pixels without changing the candidate elsewhere."""
    if (
        baseline.shape != candidate.shape
        or baseline.ndim != 3
        or baseline.shape[2] != 3
        or protected.shape != baseline.shape[:2]
        or baseline.dtype != np.uint8
        or candidate.dtype != np.uint8
        or protected.dtype != bool
    ):
        raise ValueError("compositing requires matched RGB byte grids and a boolean mask")
    return np.where(protected[..., None], baseline, candidate)


def _edit_mask(
    path: Path, probe: tuple[float, float, str] | None = None, *, fal: bool = False
) -> np.ndarray:
    bundle = json.loads(path.read_bytes())
    asset = bundle["passes"]["object_id"]
    image = read_asset(path.parent.resolve(), AssetRef(path=asset["file"], sha256=asset["sha256"]))
    size = bundle["height_px"], bundle["width_px"]
    ids = np.frombuffer(image, dtype="<u4").reshape(size)
    if probe is not None:
        x, y, expected_id = probe
        by_code = {item["code"]: item["id"] for item in bundle["objects"]}
        if by_code.get(int(ids[int(y), int(x)])) != expected_id:
            raise ValueError("square baseline does not reproduce the expected landmark visibility")
    protected_codes = [item["code"] for item in bundle["objects"] if item["protected"]]
    protected = np.isin(ids, protected_codes)
    if not protected.any() or protected.all():
        raise ValueError("edit mask requires both protected and editable pixels")
    rgba = np.full((*size, 4), 255, dtype=np.uint8)
    rgba[..., 3] = np.where(protected, 255, 0)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    pixels = np.where(protected, 0, 255).astype("u1") if fal else rgba
    raw = b"".join(b"\0" + row.tobytes() for row in pixels)
    png = b"\x89PNG\r\n\x1a\n" + b"".join(
        (
            chunk(b"IHDR", struct.pack(">IIBBBBB", *size[::-1], 8, 0 if fal else 6, 0, 0, 0)),
            chunk(b"IDAT", zlib.compress(raw)),
            chunk(b"IEND", b""),
        )
    )
    (path.parent / "edit-mask.png").write_bytes(png)
    bundle["passes"]["edit_mask"] = {
        "file": "edit-mask.png",
        "sha256": content_sha256(path.parent / "edit-mask.png"),
        "encoding": (
            "black protected, white editable" if fal else "opaque protected, transparent editable"
        ),
    }
    path.write_bytes(json_bytes(bundle))
    return protected


def build_matrix(
    cases: list[CaseInput], output: Path, *, fal: bool = False, fal_comparison: str = FLARE
) -> dict:
    """Ask both real adapters to validate the requests without sending any."""
    if len(cases) != 6 or len({case.name for case in cases}) != len(cases):
        raise ValueError("C3 needs six distinct cases")
    if sum(case.split == "held-out" for case in cases) != 3:
        raise ValueError("C3 expects three independent held-out cases")
    bindings = [json.loads(case.render.read_bytes()) for case in cases]
    if len({(item["revision_sha256"], item["camera_sha256"]) for item in bindings}) != 6:
        raise ValueError("C3 needs six distinct design and camera bindings")

    def reject(_: httpx.Request) -> httpx.Response:
        raise AssertionError("offline C3 preparation tried to dispatch a provider call")

    experiment = ImageExperiment(output / "dry-run", Budget(0))
    rows = []
    with httpx.Client(transport=httpx.MockTransport(reject)) as http:
        adapters = (
            (
                FalImageProvider(http, "offline", fal_comparison),
                FalImageProvider(http, "offline", NANO),
            )
            if fal
            else (OpenAIImageProvider(http, "offline"), GeminiImageProvider(http, "offline"))
        )
        for provider in adapters:
            caps = provider.capabilities
            enhanced = (
                (Control.rgb, Control.clay, Control.native_mask)
                if Control.native_mask in caps.controls
                else (Control.rgb, Control.clay)
            )
            for case in cases:
                for condition, controls in (("rgb-only", (Control.rgb,)), ("supported", enhanced)):
                    for trial in range(1, 4):
                        image = make_request(
                            case.scene,
                            case.camera,
                            case.render,
                            controls,
                            PROMPT,
                            output_size=SIZE,
                            sample_id=f"{case.name}/{condition}/{trial}",
                        )
                        if image.input_size != SIZE:
                            raise ValueError(
                                "C3 requires controls on the fixed 1024 px square grid"
                            )
                        quote = experiment.run(image, provider, dry_run=True)
                        rows.append(
                            {
                                "case": case.name,
                                "split": case.split,
                                "condition": condition,
                                "trial": trial,
                                "provider": caps.provider,
                                "model": caps.model,
                                "request_sha256": image.fingerprint(),
                                "camera_sha256": image.camera_sha256,
                                "revision_sha256": image.revision_sha256,
                                "control_sha256": {
                                    item.control: item.sha256 for item in image.controls
                                },
                                "reservation_microusd": quote.maximum_charge_microusd,
                                "status": quote.status,
                                "actual_cost_microusd": None,
                            }
                        )
    # The public offline plan has no images or contact. Keep any future identity mapping
    # in the operator's local record, separate from the human review sheet.
    sequence = list(range(len(rows)))
    random.SystemRandom().shuffle(sequence)
    for blind_id, index in enumerate(sequence, 1):
        rows[index]["blind_id"] = f"R{blind_id:03d}"
    return {
        "version": 1,
        "mode": "offline-dry-run",
        "threshold_status": "proposed",
        "thresholds": THRESHOLDS,
        "prompt": PROMPT,
        "provider_calls": 0,
        "spend_microusd": experiment.budget.spent,
        "total_reservation_microusd": sum(row["reservation_microusd"] for row in rows),
        "attempts": rows,
    }


def prepare(
    output: Path, selection: Path, *, fal: bool = False, fal_comparison: str = FLARE
) -> Path:
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(prefix=".image-bakeoff-", dir=output.parent) as temp:
        staged = Path(temp) / "plan"
        _prepare(staged, selection, fal=fal, fal_comparison=fal_comparison)
        if output.exists():
            raise FileExistsError(output)
        staged.rename(output)
    return output / "matrix.json"


def _prepare(output: Path, selection: Path, *, fal: bool, fal_comparison: str) -> None:
    output.mkdir()
    cases = json.loads(selection.read_bytes())["cases"]
    if len(cases) != 6 or len({(c["site"], c["option"], c["camera"]) for c in cases}) != 6:
        raise ValueError("B3 scorecard requires six distinct site, option and camera cases")
    corpus = output / "corpus"
    index = build_benchmark(corpus, site_ids={case["site"] for case in cases})
    artifacts = []
    landmarks = {}
    for ordinal, case in enumerate(cases, 1):
        name = f"case-{ordinal}"
        site = index["sites"][case["site"]]
        if site["split"] != case["split"]:
            raise ValueError("B3 scorecard split differs from the synthetic corpus")
        option, camera_id = case["option"], case["camera"]
        base = corpus / site["alternatives"][option]["manifest"]["path"]
        _, actual = prepare_render(base, camera_id)
        binding = case["binding"]
        if any(
            actual[key] != binding[key]
            for key in (
                "source_manifest_sha256",
                "revision_sha256",
                "camera_sha256",
                "width_px",
                "height_px",
            )
        ):
            raise ValueError("reproduce B3 on this toolchain before using its scene selection")
        new = output / name
        shutil.copytree(base.parent, new)
        source = new / "scene.json"
        scene = SceneManifest.model_validate_json(source.read_bytes())
        camera = next(item for item in scene.cameras if item.id == camera_id)
        square = camera.model_copy(update={"width_px": SIZE[0], "height_px": SIZE[1]})
        source.write_bytes(
            json_bytes(scene.model_copy(update={"cameras": [square]}).model_dump(mode="json"))
        )
        render = render_three(source, camera_id, output / f"{name}-baseline")
        annotation = next(
            row
            for row in site["annotations"]
            if row["camera_id"] == camera_id and row["option"] == option
        )
        local = project_to_local(tuple(annotation["landmark"]["world"]), scene.origin)
        pixel = project_to_pixel(local, square)
        if pixel is None or not (0 <= pixel[0] < SIZE[0] and 0 <= pixel[1] < SIZE[1]):
            raise ValueError(f"{name}: benchmark landmark is outside the square grid")
        protected = _edit_mask(
            render, (*pixel[:2], annotation["landmark"]["first_visible_id"]), fal=fal
        )
        landmarks[name] = {
            "landmark": annotation["landmark"]["id"],
            "pixel_depth": pixel,
            "protected_pixels": int(protected.sum()),
            "visibility": annotation["landmark"]["visibility"],
        }
        artifacts.append(CaseInput(name, case["split"], source, camera_id, render))
    manifest = build_matrix(artifacts, output, fal=fal, fal_comparison=fal_comparison)
    manifest["landmarks"] = landmarks
    manifest["b3_scorecard_sha256"] = content_sha256(selection)
    path = output / "matrix.json"
    path.write_bytes(json_bytes(manifest))
    with (output / "blinded-review.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["review_id", "case", "visual_score_1_to_5", "critical_geometry_change", "notes"]
        )
        for row in sorted(manifest["attempts"], key=lambda item: item["blind_id"]):
            writer.writerow([row["blind_id"], row["case"], "", "", ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--selection", required=True, type=Path, help="B3 scorecard.json")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--fal", action="store_true")
    profile.add_argument("--fal-gemini", action="store_true")
    args = parser.parse_args()
    print(
        prepare(
            args.output,
            args.selection,
            fal=args.fal or args.fal_gemini,
            fal_comparison=NANO_ORIGINAL if args.fal_gemini else FLARE,
        )
    )


if __name__ == "__main__":
    main()
