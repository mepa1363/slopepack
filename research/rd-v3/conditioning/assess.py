"""Summarize an executed local enhancement subset and publish its reproducible input passes."""

import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[3]
controls = Path(sys.argv[1])
out = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "docs/rd-v3/evidence/local-enhancement"
ledger = json.loads((out / "results.json").read_text())
case = controls / "moderate/eye-se"
assert len(ledger["rows"]) == 6
for fname in (
    "rgb.png",
    "clay.png",
    "controls.npz",
    "edit-mask.png",
    "conditioning.json",
    "edges.u8",
):
    shutil.copy2(case / fname, out / fname)
index = []
for site in ("flat", "moderate", "steep"):
    for cam in ("eye-se", "eye-sw", "eye-nw", "eye-ne"):
        folder = controls / site / cam
        info = json.loads((folder / "conditioning.json").read_text())
        with np.load(folder / "controls.npz") as passes:
            assert (passes["object_id"] > 0).any()
            assert np.isfinite(passes["depth_m"]).all()
            assert (passes["depth_m"][passes["object_id"] > 0] > 0).all()
        index.append({"site": site, "camera": cam, **info})
(out / "inputs.json").write_text(json.dumps(index, indent=2) + "\n")
src = np.array(Image.open(out / "rgb.png").convert("RGB"))
mask = np.array(Image.open(out / "edit-mask.png")) > 0
geometry = np.load(out / "controls.npz")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


edge = np.fromfile(out / "edges.u8", dtype=np.uint8).reshape(mask.shape) * 255
expected_inputs = {
    "source_rgb_sha256": sha(src.tobytes()),
    "control_rgb_sha256": sha(Image.fromarray(edge).convert("RGB").tobytes()),
    "locked_u8_sha256": sha((~mask).astype("uint8").tobytes()),
}
for row in ledger["rows"]:
    assert all(row["inputs"][key] == value for key, value in expected_inputs.items())
image = Image.new("RGB", (3 * 384, 3 * 248), (244, 243, 237))
draw = ImageDraw.Draw(image)


def tile(x, y, im, label):
    image.paste(im.convert("RGB"), (x * 384, y * 248))
    draw.text((x * 384 + 7, y * 248 + 218), label, fill=(37, 45, 40))


tile(0, 0, Image.fromarray(src), "Deterministic reference")
tile(1, 0, Image.fromarray(geometry["object_id"] * 30), "Canonical object IDs")
tile(
    2,
    0,
    Image.fromarray(mask.astype("uint8") * 255),
    "Proposed surfaces eligible for local compositing",
)
checks = []
for k, row in enumerate(ledger["rows"]):
    path = out / row["image"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
    im = Image.open(path).convert("RGB")
    tile(
        k % 3,
        1 + k // 3,
        im,
        f"Seed {row['seed']}  |  edge control {row['explicit_edge_scale']:.0f}  |  "
        + ("filtered" if any(row["filtered"]) else "raw"),
    )
    local = out / ("localized-" + row["image"])
    checks.append(
        {
            "image": path.name,
            "filtered": any(row["filtered"]),
            "lockedPixels": int((~mask).sum()),
            "lockedPixelsChanged": int(np.any(src != np.array(im), axis=-1)[~mask].sum()),
            "localizedLockedPixelsChanged": int(
                np.any(src != np.array(Image.open(local)), axis=-1)[~mask].sum()
            )
            if local.exists()
            else None,
        }
    )
image.save(out / "paired.jpg", quality=91)
# Coarse visual interpretation of the visible seed-23 edge-on facade, in source image pixels.
# Corner and silhouette scores apply to this specific output only.
poly = [(136, 54), (181, 50), (231, 54), (231, 101), (206, 106), (139, 111)]
outline = Image.new("1", (384, 216))
ImageDraw.Draw(outline).polygon(poly, fill=1)
seen = np.array(outline, dtype=bool)
truth = geometry["object_id"] == 2
reference = [(136, 52), (182, 49), (231, 52)]
observed = poly[:3]
errors = [math.dist(a, b) for a, b in zip(reference, observed, strict=True)]
report = dict(
    sampleScope=(
        "one common moderate/eye-se case; 3 seeds paired at control scales 0 and "
        "1; n=0 human raters"
    ),
    sourceSizes=[384, 216],
    thresholdDiagonalFraction=0.02,
    rows=checks,
    seed23Scale1=dict(
        method=(
            "agent visual outline and three roof-line correspondences; approximate "
            "pixel annotations"
        ),
        polygon=poly,
        reference=reference,
        observed=observed,
        landmarkPixelErrors=errors,
        maxDiagonalFraction=max(errors) / math.hypot(384, 216),
        visibleHouseMaskIoU=int((truth & seen).sum()) / int((truth | seen).sum()),
        unresolved=(
            "Six repeated window groups in the reference become two prominent "
            "openings. Large rectangular artifacts appear in the sky. Bench, deck "
            "and path fidelity cannot be certified."
        ),
    ),
    decision=(
        "withhold image enhancement; measured pixel protection from compositing "
        "does not validate proposed objects"
    ),
)
annotated = next(r for r in ledger["rows"] if r["seed"] == 23 and r["explicit_edge_scale"] == 1)
source_ids = {
    "rgb": "ba3cb932cce36c899f06653bdd2a4617c14cfef65b35064fc6cef7d0dcd13a78",
    "ids": "47faad7891ccf9ca7f269e1e5e61af1697614c90501d9d02ca1cc2bc11156002",
    "output": "a651948d7974c014741481581eb491227940b64257063a8ed32909db5e90e935",
}
if (
    not any(annotated["filtered"])
    and annotated["sha256"] == source_ids["output"]
    and expected_inputs["source_rgb_sha256"] == source_ids["rgb"]
    and sha((out / "controls.npz").read_bytes()) == source_ids["ids"]
):
    report["seed23Scale1"]["annotatedInputs"] = source_ids
else:
    report["seed23Scale1"] = {"status": "pending visual annotation of this image and its controls"}
    report["decision"] = "Withhold enhancement pending visual adjudication."
(out / "assessment.json").write_text(json.dumps(report, indent=2) + "\n")
