"""Run fixed-price fal Nano Banana trials on a freshly generated synthetic matrix."""

import argparse
import csv
import json
from pathlib import Path

import httpx

from slopepack.env import get_secret
from slopepack.fal_images import NANO, FalImageProvider
from slopepack.image_experiments import Budget, Consent, Control, ImageExperiment, make_request
from slopepack.qa_calibration import content_sha256
from slopepack.render_controls import json_bytes
from tests.image_bakeoff import PROMPT, SIZE, prepare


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


def run_nano(plan: Path, output: Path, key: str) -> None:
    output.mkdir(mode=0o700, exist_ok=False)
    matrix = json.loads((plan / "matrix.json").read_bytes())
    rows = [row for row in matrix["attempts"] if row["provider"] == "fal" and row["model"] == NANO]
    if len(rows) != 36 or matrix["prompt"] != PROMPT:
        raise ValueError("expected the registered synthetic fal matrix")
    experiment = ImageExperiment(output, Budget(80_000 * len(rows)))
    review = output / "review"
    review.mkdir()
    with httpx.Client(trust_env=False, follow_redirects=False) as http:
        price = http.get(
            "https://api.fal.ai/v1/models/pricing",
            params={"endpoint_id": NANO},
            headers={"Authorization": "Key " + key},
            timeout=15,
        )
        price.raise_for_status()
        terms = price.json().get("prices", [])
        if len(terms) != 1 or any(
            terms[0].get(k) != v
            for k, v in {
                "endpoint_id": NANO,
                "unit_price": 0.08,
                "unit": "images",
                "currency": "USD",
            }.items()
        ):
            raise ValueError("fal 1K billing profile differs from the verified price")
        provider = FalImageProvider(http, key, NANO, allow_live_nano=True)
        ids = set()
        requests = []
        for row in rows:
            case = row["case"]
            if case not in {f"case-{i}" for i in range(1, 7)}:
                raise ValueError("unknown synthetic case")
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
        records = []
        for row, request in requests:
            tag = row["blind_id"]
            if not (len(tag) == 4 and tag[0] == "R" and tag[1:].isdigit()):
                raise ValueError("invalid blind review identifier")
            # An interrupted run leaves this directory and its ledger intact. Use
            # a fresh, separately authorized run for any repeated trial.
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
            }
            if result.content is not None:
                path = review / f"{tag}.png"
                path.write_bytes(review_png(result.content))
                digest = content_sha256(path)
                private["review_sha256"] = digest
                records.append((tag, row["case"], digest))
                reference = review / f"{row['case']}-baseline.png"
                if not reference.exists():
                    reference.write_bytes((plan / f"{row['case']}-baseline/rgb.png").read_bytes())
            (output / f"{tag}.json").write_bytes(json_bytes(private))
            if result.status != "success":
                break
    with (review / "score.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "review_id",
                "case",
                "image_sha256",
                "visual_1_to_5",
                "critical_geometry_change",
                "usable",
                "notes",
            ]
        )
        for row in sorted(records):
            writer.writerow([*row, "", "", "", ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--credential-file", type=Path)
    parser.add_argument("--approve-synthetic-nano-live", action="store_true", required=True)
    args = parser.parse_args()
    key = get_secret("FAL_KEY", dotenv=args.credential_file)
    if not key:
        parser.error("FAL_KEY is unavailable")
    if args.output.exists():
        parser.error("use a fresh output folder to avoid replaying billed attempts")
    args.output.mkdir(mode=0o700)
    plan = args.output / "plan"
    prepare(plan, args.selection, fal=True)
    run_nano(plan, args.output / "live", key)


if __name__ == "__main__":
    main()
