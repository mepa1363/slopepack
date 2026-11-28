"""Run fixed-price fal Nano Banana trials on a registered synthetic matrix."""

import argparse
import csv
import fcntl
import hashlib
import json
from io import StringIO
from pathlib import Path

import httpx

from slopepack.env import get_secret
from slopepack.fal_images import FIXED_PRICE_MICROUSD, NANO, NANO_ORIGINAL, FalImageProvider
from slopepack.image_experiments import Budget, Consent, Control, ImageExperiment, make_request
from slopepack.project import atomic_write
from slopepack.qa_calibration import content_sha256
from slopepack.render_controls import json_bytes
from tests.image_bakeoff import PROMPT, SIZE, prepare

SCORE_FIELDS = (
    "review_id",
    "case",
    "image_sha256",
    "visual_1_to_5",
    "critical_geometry_change",
    "usable",
    "notes",
)


def review_png(content: bytes) -> bytes:
    """Keep the pixel data and rendering chunks while removing identity metadata."""
    chunks = [content[:8]]
    offset = 8
    visual = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"sRGB"}
    while offset < len(content):
        size = int.from_bytes(content[offset : offset + 4], "big")
        kind = content[offset + 4 : offset + 8]
        end = offset + size + 12
        if end > len(content):
            break
        if kind in visual:
            chunks.append(content[offset:end])
        if kind == b"IEND":
            return b"".join(chunks)
        offset = end
    raise ValueError("missing PNG end marker")


def run_nano(
    plan: Path,
    output: Path,
    key: str,
    *,
    resume: bool = False,
    model: str = NANO,
    reference: Path | None = None,
) -> int:
    if not resume:
        output.mkdir(mode=0o700, exist_ok=False)
    with (output / ".run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _run_nano(plan, output, key, resume=resume, model=model, reference=reference)


def _matrix_rows(matrix: dict, model: str) -> list[dict]:
    return [row for row in matrix["attempts"] if row["provider"] == "fal" and row["model"] == model]


def _match_registered_leg(matrix: dict, reference: Path) -> None:
    reference_bytes = (reference / "plan" / "matrix.json").read_bytes()
    original = json.loads(reference_bytes)
    if hashlib.sha256(reference_bytes).hexdigest() != (
        reference / "live" / "matrix.sha256"
    ).read_text().strip() or any(
        matrix[k] != original[k]
        for k in ("prompt", "thresholds", "landmarks", "b3_scorecard_sha256")
    ):
        raise ValueError("second leg requires the original registered synthetic comparison")
    keys = ("case", "split", "condition", "trial", "request_sha256")
    first = {tuple(row[k] for k in keys) for row in _matrix_rows(original, NANO)}
    second = {tuple(row[k] for k in keys) for row in _matrix_rows(matrix, NANO_ORIGINAL)}
    if len(first) != 36 or first != second:
        raise ValueError("the fixed-price models must use identical cases and controls")


def _run_nano(
    plan: Path, output: Path, key: str, *, resume: bool, model: str, reference: Path | None
) -> int:
    manifest = (plan / "matrix.json").read_bytes()
    binding = output / "matrix.sha256"
    digest = hashlib.sha256(manifest).hexdigest()
    if resume:
        if digest != binding.read_text().strip():
            raise ValueError("resume requires the original registered matrix")
    else:
        atomic_write(binding, digest + "\n")
    matrix = json.loads(manifest)
    if model == NANO_ORIGINAL:
        if reference is None:
            raise ValueError("the second model requires the original run for input verification")
        _match_registered_leg(matrix, reference)
    unit_price = FIXED_PRICE_MICROUSD[model]
    rows = _matrix_rows(matrix, model)
    expected_slots = {
        (f"case-{i}", condition, trial)
        for i in range(1, 7)
        for condition in ("rgb-only", "supported")
        for trial in (1, 2, 3)
    }
    if (
        len(rows) != 36
        or {(row["case"], row["condition"], row["trial"]) for row in rows} != expected_slots
        or matrix["prompt"] != PROMPT
    ):
        raise ValueError("expected the registered synthetic fal matrix")
    by_tag = {row["blind_id"]: row for row in rows}
    if len(by_tag) != len(rows) or not all(
        len(tag) == 4 and tag[0] == "R" and tag[1:].isdigit() for tag in by_tag
    ):
        raise ValueError("invalid blind review identifiers")
    started = {path.stem for path in output.glob("*.started")}
    receipts = {path.stem: json.loads(path.read_bytes()) for path in output.glob("R*.json")}
    ledger = output / "attempts.jsonl"
    if resume and not (output / "budget.sqlite").is_file():
        raise ValueError("cannot resume without the original budget ledger")
    attempts = (
        [json.loads(row) for row in ledger.read_text().splitlines()] if ledger.is_file() else []
    )
    by_fingerprint = {row["request_sha256"]: row for row in attempts}
    if (
        not started <= by_tag.keys()
        or not receipts.keys() <= started
        or len(by_fingerprint) != len(attempts)
        or not by_fingerprint.keys() <= {by_tag[tag]["request_sha256"] for tag in started}
        or any(row["error_code"] in {"over_cap", "provider_error"} for row in attempts)
    ):
        raise ValueError("existing attempt evidence is inconsistent or requires billing review")
    unmatched = started - receipts.keys()
    if unmatched:
        print(f"{len(unmatched)} claimed trials lack receipts and will remain unreconciled")
    experiment = ImageExperiment(output, Budget(unit_price * len(rows)))
    review = output / "review"
    review.mkdir(exist_ok=resume)
    records = {}
    for tag, receipt in receipts.items():
        row = by_tag[tag]
        attempt = by_fingerprint.get(row["request_sha256"])
        if (
            attempt is None
            or any(receipt.get(k) != v for k, v in row.items() if k != "status")
            or receipt["image_sha256"] != attempt["image_sha256"]
            or (receipt["status"] == "success") != (attempt["error_code"] is None)
        ):
            raise ValueError("receipt does not match the original attempt")
        if receipt["status"] == "success":
            digest = receipt["review_sha256"]
            if content_sha256(review / f"{tag}.png") != digest:
                raise ValueError("review artifact digest mismatch")
            records[tag] = dict(zip(SCORE_FIELDS, (tag, row["case"], digest), strict=False))
    score = review / "score.csv"
    if score.is_file():
        with score.open(newline="") as stream:
            for old in csv.DictReader(stream):
                record = records.get(old["review_id"])
                if not record or any(old[k] != v for k, v in record.items()):
                    raise ValueError("review score does not match the original artifact")
                record.update(old)
    with httpx.Client(trust_env=False, follow_redirects=False) as http:
        price = http.get(
            "https://api.fal.ai/v1/models/pricing",
            params={"endpoint_id": model},
            headers={"Authorization": "Key " + key},
            timeout=15,
        )
        price.raise_for_status()
        terms = price.json().get("prices", [])
        if len(terms) != 1 or any(
            terms[0].get(k) != v
            for k, v in {
                "endpoint_id": model,
                "unit_price": unit_price / 1_000_000,
                "unit": "images",
                "currency": "USD",
            }.items()
        ):
            raise ValueError("fal 1K billing profile differs from the verified price")
        provider = FalImageProvider(http, key, model, allow_live_nano=True)
        ids = set()
        requests = []
        for row in rows:
            case = row["case"]
            source = plan / case / "scene.json"
            render = plan / f"{case}-baseline" / "render.json"
            actual = json.loads(render.read_bytes())
            args = (case, row["condition"], row["trial"])
            controls = {"rgb-only": [Control.rgb], "supported": [Control.rgb, Control.clay]}
            image = make_request(
                source,
                actual["camera_id"],
                render,
                controls[row["condition"]],
                PROMPT,
                output_size=SIZE,
                sample_id=f"{args[0]}/{args[1]}/{args[2]}",
            )
            identity = image.fingerprint()
            if identity != row["request_sha256"] or identity in ids or image.input_size != SIZE:
                raise ValueError("unexpected request binding or duplicate attempt")
            ids.add(identity)
            requests.append((row, image))
        for row, request in requests:
            tag = row["blind_id"]
            if tag in started:
                continue
            # Preserve the claim even if the process stops before writing a receipt.
            (output / f"{tag}.started").touch(exist_ok=False)
            result = experiment.run(
                request,
                provider,
                consent=Consent.for_request(
                    request,
                    provider.capabilities,
                ),
            )
            private = row | {
                "status": result.status,
                "image_sha256": result.image_sha256,
                "fal_request_id": provider.last_request_id,
                "fal_http_status": provider.last_http_status,
            }
            if result.content is not None:
                path = review / f"{tag}.png"
                path.write_bytes(review_png(result.content))
                digest = content_sha256(path)
                private["review_sha256"] = digest
                records[tag] = dict(zip(SCORE_FIELDS, (tag, row["case"], digest), strict=False))
                reference = review / f"{row['case']}-baseline.png"
                if not reference.exists():
                    reference.write_bytes((plan / f"{row['case']}-baseline/rgb.png").read_bytes())
            (output / f"{tag}.json").write_bytes(json_bytes(private))
            if result.status != "success":
                break
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, SCORE_FIELDS)
    writer.writeheader()
    writer.writerows(records[tag] for tag in sorted(records))
    atomic_write(score, stream.getvalue())
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    start = parser.add_mutually_exclusive_group(required=True)
    start.add_argument("--selection", type=Path)
    start.add_argument("--resume", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--credential-file", type=Path)
    parser.add_argument("--compare-with", type=Path, help="original Nano Banana 2 run directory")
    parser.add_argument("--approve-synthetic-nano-live", action="store_true", required=True)
    args = parser.parse_args()
    key = get_secret("FAL_KEY", dotenv=args.credential_file)
    if not key:
        parser.error("FAL_KEY is unavailable")
    plan = args.output / "plan"
    model = NANO_ORIGINAL if args.compare_with else NANO
    if not args.resume:
        if args.output.exists():
            parser.error("use a fresh output folder or resume the original run")
        args.output.mkdir(mode=0o700)
        options = {"fal_comparison": NANO_ORIGINAL} if args.compare_with else {}
        prepare(plan, args.selection, fal=True, **options)
    images = run_nano(
        plan,
        args.output / "live",
        key,
        resume=args.resume,
        model=model,
        reference=args.compare_with,
    )
    print(f"{images}/36 Nano Banana images generated")
    if images != 36:
        parser.exit(1, "Partial experiment. Retain the attempt ledger for reconciliation.\n")


if __name__ == "__main__":
    main()
