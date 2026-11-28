"""Pool the registered C3 runs for blinded review and calculate the scorecard."""

import argparse
import json
import math
import random
import secrets
import shutil
import warnings
from pathlib import Path

import numpy as np
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile

from slopepack.fal_images import NANO, NANO_ORIGINAL
from slopepack.qa_calibration import content_sha256
from slopepack.render_controls import json_bytes
from tests.fal_bakeoff_live import _match_registered_leg, _matrix_rows
from tests.image_bakeoff import SIZE, THRESHOLDS, composite_protected

TEMPLATE = Path(__file__).parent / "fixtures/spatial/image-bakeoff/review.html"


def _pixels(path: Path) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with MemoryFile(path.read_bytes()) as source, source.open() as image:
            if (image.width, image.height) != SIZE or image.count not in {3, 4}:
                raise ValueError("review requires an RGB PNG on the registered grid")
            return image.read([1, 2, 3]).transpose(1, 2, 0)


def _load(run: Path, model: str) -> tuple[dict, list[dict]]:
    live = run / "live"
    plan = run / "plan" / "matrix.json"
    if content_sha256(plan) != (live / "matrix.sha256").read_text().strip():
        raise ValueError("live run differs from the registered plan")
    matrix = json.loads(plan.read_bytes())
    planned = _matrix_rows(matrix, model)
    ledger = [json.loads(row) for row in (live / "attempts.jsonl").read_text().splitlines()]
    by_request = {row["request_sha256"]: row for row in ledger}
    if len(planned) != 36 or len(ledger) != 36 or len(by_request) != 36:
        raise ValueError("expected a complete leg of 36 distinct attempts")
    rows = []
    for row in planned:
        identity = row["request_sha256"]
        tag = row["blind_id"]
        attempt = by_request[identity]
        receipt = json.loads((live / f"{tag}.json").read_bytes())
        if (
            not (live / f"{tag}.started").is_file()
            or any(receipt.get(k) != row[k] for k in row if k != "status")
            or attempt["model"] != model
            or attempt["image_sha256"] != receipt["image_sha256"]
        ):
            raise ValueError("attempt or receipt does not match the registered input")
        candidate = None
        if attempt["image_sha256"] is not None:
            raw = live / "images" / f"{attempt['image_sha256']}.png"
            candidate = live / "review" / f"{tag}.png"
            if (
                content_sha256(candidate) != receipt["review_sha256"]
                or content_sha256(raw) != attempt["image_sha256"]
            ):
                raise ValueError("candidate artifact digest mismatch")
        rows.append(row | attempt | {"candidate": candidate})
    return matrix, rows


def _reference(plan: Path, case: str, matrix: dict, output: Path) -> tuple[dict, np.ndarray]:
    folder = plan / f"{case}-baseline"
    manifest = json.loads((folder / "render.json").read_bytes())
    for asset in ("rgb", "edit_mask", "object_id"):
        ref = manifest["passes"][asset]
        if content_sha256(folder / ref["file"]) != ref["sha256"]:
            raise ValueError("baseline reference digest mismatch")
    baseline = folder / manifest["passes"]["rgb"]["file"]
    mask = folder / manifest["passes"]["edit_mask"]["file"]
    controls = [row["control_sha256"] for row in matrix["attempts"] if row["case"] == case]
    if {item["rgb"] for item in controls} != {content_sha256(baseline)} or {
        item["native_mask"] for item in controls if "native_mask" in item
    } != {content_sha256(mask)}:
        raise ValueError("review references differ from the registered control images")
    map_path = folder / manifest["passes"]["object_id"]["file"]
    ids = np.fromfile(map_path, dtype="<u4").reshape(SIZE[1], SIZE[0])
    protected = np.isin(ids, [item["code"] for item in manifest["objects"] if item["protected"]])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with MemoryFile(mask.read_bytes()) as source, source.open() as image:
            if not np.array_equal(image.read(1), np.where(protected, 0, 255)):
                raise ValueError("displayed mask differs from the protected region")
    landmark = matrix["landmarks"][case]
    if int(protected.sum()) != landmark["protected_pixels"]:
        raise ValueError("protected region differs from the registered reference")
    shutil.copyfile(baseline, output / f"{case}.png")
    shutil.copyfile(mask, output / f"{case}-mask.png")
    return {
        "landmark": landmark["landmark"],
        "point": landmark["pixel_depth"][:2],
        "visibility": landmark["visibility"],
    }, protected


def prepare_review(first: Path, second: Path, output: Path) -> None:
    original, first_rows = _load(first, NANO)
    matrix, second_rows = _load(second, NANO_ORIGINAL)
    _match_registered_leg(matrix, first)
    output.mkdir(mode=0o700)
    packet = output / "review"
    packet.mkdir()
    references = {}
    masks = {}
    for case in original["landmarks"]:
        references[case], masks[case] = _reference(first / "plan", case, original, packet)
    rows = first_rows + second_rows
    random.SystemRandom().shuffle(rows)
    candidates = []
    nonce = secrets.token_hex(4)
    for index, row in enumerate(rows, 1):
        candidate = row.pop("candidate")
        if candidate is None:
            continue
        tag = f"V{index:03d}-{nonce}"
        case = row["case"]
        pixels = _pixels(candidate)
        baseline = _pixels(packet / f"{case}.png")
        mask = masks[case]
        restored = composite_protected(baseline, pixels, mask)
        if np.any(restored[mask] != baseline[mask]) or np.any(restored[~mask] != pixels[~mask]):
            raise ValueError("protected composite changed pixels outside its contract")
        row["raw_protected_pixel_agreement"] = float(
            np.mean(np.all(baseline[mask] == pixels[mask], axis=1))
        )
        row["composited_protected_pixel_agreement"] = 1.0
        row["review_id"] = tag
        row["review_sha256"] = content_sha256(candidate)
        shutil.copyfile(candidate, packet / f"{tag}.png")
        candidates.append({"id": tag, "case": case, "sha256": row["review_sha256"]})
    payload = {"references": references, "candidates": candidates}
    public = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    (packet / "Review.html").write_text(TEMPLATE.read_text().replace("__REVIEW_DATA__", public))
    (output / "private-index.json").write_bytes(
        json_bytes({"thresholds": THRESHOLDS, "references": references, "attempts": rows})
    )


def _review_scores(records: list[dict], expected_ids: dict[str, str]) -> dict[str, dict]:
    by_id = {}
    for record in records:
        tag = record["id"]
        if tag not in expected_ids or tag in by_id:
            raise ValueError("unexpected or repeated review ID")
        if record["sha256"] != expected_ids[tag]:
            raise ValueError("score belongs to a different image")
        if (
            type(record["visual"]) is not int
            or record["visual"] not in range(1, 6)
            or type(record["critical"]) is not bool
            or type(record["usable"]) is not bool
            or record["mask"] not in {"intact", "changed", "uncertain"}
            or record["visibility"] not in {"visible", "occluded", "missing"}
            or (record["point"] is not None) != (record["visibility"] == "visible")
        ):
            raise ValueError("incomplete review ratings")
        point = record["point"]
        if point is not None and (
            not isinstance(point, list)
            or len(point) != 2
            or any(
                type(value) not in {int, float} or not 0 <= value < SIZE[i]
                for i, value in enumerate(point)
            )
        ):
            raise ValueError("landmark coordinates lie outside the registered grid")
        by_id[tag] = record
    if by_id.keys() != expected_ids.keys():
        raise ValueError("all returned images need independent review")
    return by_id


def summarize(rows: list[dict], references: dict, scores: dict, billed: dict | None) -> dict:
    rated = [row for row in rows if row.get("review_id")]
    accepted = []
    errors = []
    missing_landmarks = 0
    expected_occluded = 0
    visibility_changes = 0
    critical_count = 0
    for row in rated:
        rating = scores[row["review_id"]]
        reference = references[row["case"]]
        point = rating["point"]
        expected = reference["visibility"]
        visibility = rating["visibility"]
        expected_occluded += expected == "occluded"
        aligned_visibility = expected == visibility
        visibility_changes += not aligned_visibility
        critical = rating["critical"] or (expected == "occluded" and visibility == "visible")
        critical_count += critical
        if visibility == "missing" or (expected == "visible" and point is None):
            missing_landmarks += 1
        elif expected == "visible" and visibility == "visible":
            normal = math.hypot(*SIZE)
            errors.append(math.dist(reference["point"], point) / normal)
        if rating["usable"] and not critical and aligned_visibility and rating["mask"] == "intact":
            accepted.append(row)
    first = [row for row in rows if row["trial"] == 1]
    accepted_first = sum(row["trial"] == 1 for row in accepted)
    latency = np.percentile([row["latency_ms"] / 1000 for row in rows], [50, 95]).tolist()
    costs = (
        None
        if billed is None
        else sum(billed[f"{row['model']}/{row['request_sha256']}"] for row in rows)
    )
    result = {
        "attempts": len(rows),
        "returned": len(rated),
        "rejected": len(rows) - len(rated),
        "accepted": len(accepted),
        "review_rejected": len(rated) - len(accepted),
        "provider_rejection_rate": (len(rows) - len(rated)) / len(rows),
        "critical_geometry_changes": critical_count,
        "first_attempts": len(first),
        "first_attempt_accepted": accepted_first,
        "first_attempt_usable_fraction": accepted_first / len(first),
        "visual_median": float(np.median([scores[row["review_id"]]["visual"] for row in rated]))
        if rated
        else None,
        "landmark_missing": missing_landmarks,
        "landmark_expected_occluded": expected_occluded,
        "landmark_visibility_changes": visibility_changes,
        "landmark_measured": len(errors),
        "landmark_median_p95": np.percentile(errors, [50, 95]).tolist() if errors else None,
        "protected_outline": {
            status: sum(scores[row["review_id"]]["mask"] == status for row in rated)
            for status in ("intact", "changed", "uncertain")
        },
        "raw_protected_agreement_median": float(
            np.median([row["raw_protected_pixel_agreement"] for row in rated])
        )
        if rated
        else None,
        "median_p95_latency_seconds": latency,
        "header_estimate_usd": sum(
            row["cost_microusd"] for row in rows if row["cost_basis"] == "estimate"
        )
        / 1_000_000,
        "reservation_usd": sum(
            row["cost_microusd"] for row in rows if row["cost_basis"] == "reserved"
        )
        / 1_000_000,
        "reconciled_cost_usd": costs,
        "cost_per_accepted_still_usd": costs / len(accepted)
        if costs is not None and accepted
        else None,
        "inter_reviewer_disagreement": None,
    }
    landmark = result["landmark_median_p95"]
    maximum_cost = result["cost_per_accepted_still_usd"]
    quality = result["visual_median"]
    gates = {
        "zero_accepted_critical_changes": True,
        "landmark_error": landmark is not None
        and landmark[0] <= THRESHOLDS["landmark_error_median_fraction"]
        and landmark[1] <= THRESHOLDS["landmark_error_p95_fraction"],
        "visual_quality": quality is not None and quality >= THRESHOLDS["visual_median_out_of_5"],
        "first_attempt_usable": (
            result["first_attempt_usable_fraction"] >= THRESHOLDS["first_attempt_usable_fraction"]
        ),
        "median_latency": latency[0] <= THRESHOLDS["median_latency_seconds"],
        "reconciled_cost_per_accepted_still": (
            None if maximum_cost is None else maximum_cost <= THRESHOLDS["usd_per_accepted_still"]
        ),
    }
    result["gates"] = gates
    return result


def score_review(index: Path, ratings: Path, output: Path, billing: Path | None) -> None:
    data = json.loads(index.read_bytes())
    rows = data["attempts"]
    expected = {row["review_id"]: row["review_sha256"] for row in rows if "review_id" in row}
    scores = _review_scores(json.loads(ratings.read_bytes()), expected)
    billed = json.loads(billing.read_bytes()) if billing else None
    if billed is not None and (
        set(billed) != {f"{row['model']}/{row['request_sha256']}" for row in rows}
        or any(
            type(value) not in {int, float} or not math.isfinite(value) or value < 0
            for value in billed.values()
        )
    ):
        raise ValueError("billing must reconcile every registered attempt")
    metrics = {}
    for model in (NANO, NANO_ORIGINAL):
        metrics[model] = {}
        for condition in ("rgb-only", "supported"):
            metrics[model][condition] = {
                split: summarize(
                    [
                        row
                        for row in rows
                        if row["model"] == model
                        and row["condition"] == condition
                        and row["split"] == split
                    ],
                    data["references"],
                    scores,
                    billed,
                )
                for split in ("development", "held-out")
            }
    with output.open("xb") as stream:
        stream.write(
            json_bytes(
                {
                    "thresholds": THRESHOLDS,
                    "aggregate": summarize(rows, data["references"], scores, billed),
                    "results": metrics,
                }
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    pack = sub.add_parser("pack")
    for name in ("first", "second", "output"):
        pack.add_argument(f"--{name}", type=Path, required=True)
    pack.set_defaults(action=lambda args: prepare_review(args.first, args.second, args.output))
    score = sub.add_parser("score")
    for name in ("index", "ratings", "output", "billing"):
        score.add_argument(f"--{name}", type=Path, required=name != "billing")
    score.set_defaults(
        action=lambda args: score_review(args.index, args.ratings, args.output, args.billing)
    )
    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
