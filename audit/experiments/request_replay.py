"""Reconstruct registered synthetic payloads by digest, without a network-capable transport."""

import base64
import hashlib
import json
import sys
from pathlib import Path

import httpx
from slopepack.fal_images import NANO, NANO_ORIGINAL, FalImageProvider
from slopepack.image_experiments import Control, make_request
from tests.c3_review import _load
from tests.image_bakeoff import SIZE


def run(root):
    rows = []

    def refuse(request):
        raise AssertionError("unexpected HTTP call")

    with httpx.Client(transport=httpx.MockTransport(refuse)) as client:
        for dirname, model in [
            ("spatial-c3-fal-nano", NANO),
            ("spatial-c3-fal-gemini", NANO_ORIGINAL),
        ]:
            run_dir = root / dirname
            matrix, receipts = _load(run_dir, model)
            adapter = FalImageProvider(client, "offline", model)
            for rec in receipts:
                receipt = json.loads((run_dir / "live" / (rec["blind_id"] + ".json")).read_text())
                case = rec["case"]
                base = run_dir / "plan"
                render = base / (case + "-baseline") / "render.json"
                camera = json.loads(render.read_text())["camera_id"]
                sample = f"{case}/{rec['condition']}/{rec['trial']}"
                req = make_request(
                    base / case / "scene.json",
                    camera,
                    render,
                    [Control(k) for k in rec["controls"]],
                    matrix["prompt"],
                    output_size=SIZE,
                    sample_id=sample,
                )
                assert req.fingerprint() == rec["request_sha256"]
                payload = adapter._payload(req)
                pictures = payload.pop("image_urls")
                picture_hashes = [
                    hashlib.sha256(base64.b64decode(x.split(",", 1)[1])).hexdigest()
                    for x in pictures
                ]
                assert picture_hashes == [rec["control_sha256"][k] for k in rec["controls"]]
                rows.append(
                    {
                        "sample": sample,
                        "model": model,
                        "camera_id": camera,
                        "request_sha256": req.fingerprint(),
                        "sent_image_digests": picture_hashes,
                        "fields_except_images": payload,
                        "returned_image_sha256": rec["image_sha256"],
                        "receipt_status": receipt["status"],
                        "recorded_http_status": receipt.get("fal_http_status"),
                    }
                )
    return {
        "scope": "reconstructed wire fields against archived receipts; "
        "no fresh dispatch or complete original HTTP transcript",
        "attempts": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
