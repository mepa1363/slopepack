"""Summarize repeated trials and photograph comparisons without perceptual ratings."""

# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "pillow==13.0.0"]
# ///
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs/rd-v3/ws3-rendering/evidence"
data = json.loads((OUT / "raster.json").read_text())
records = json.loads((OUT / "renders.json").read_text())
groups = defaultdict(list)
for sample in data["samples"]:
    groups[(sample["site"], sample["tag"])].append(sample)
rows = []
for (site, tag), samples in groups.items():
    assert len(samples) == 3
    p95 = [s["p95"] for s in samples]
    rows.append(
        {
            "site": site,
            "tag": tag,
            "p50Ms": round(float(np.median([s["p50"] for s in samples])), 2),
            "p95RangeMs": [round(min(p95), 2), round(max(p95), 2)],
            "cpuMedianSubmissionMs": round(
                float(np.median([np.median(s["cpuSubmissionMs"]) for s in samples])), 3
            ),
            "targetPassCount": sum(v <= 33.3 for v in p95),
            "drawCalls": samples[0]["render"]["calls"],
            "triangles": samples[0]["render"]["triangles"],
            "triangleRange": [
                min(s["render"]["triangles"] for s in samples),
                max(s["render"]["triangles"] for s in samples),
            ],
            "jsHeapRangeMiB": [
                round(min(s["jsHeapBytes"] for s in samples) / 2**20, 1),
                round(max(s["jsHeapBytes"] for s in samples) / 2**20, 1),
            ],
        }
    )
geometry, poses = defaultdict(set), defaultdict(list)
for r in records:
    geometry[r["site"]].add(r["renderedGeometryHash"])
    b = r["request"]["camera"]
    actual = r["actualCamera"]
    assert np.max(np.abs(np.array(b["eye"]) - actual["eye"])) < 1e-6
    assert np.max(np.abs(np.array(b["target"]) - actual["target"])) < 1e-6
    assert np.isclose(actual["fov"], b["fovY"])
    assert np.isclose(actual["aspect"], 1920 / 1080)
    poses[(r["site"], b["id"])].append(actual["viewMatrix"] + actual["projection"])
assert all(len(g) == 1 for g in geometry.values())
max_diff = max(float(np.max(np.ptp(p, axis=0))) for p in poses.values())
metrics = []


def pixels(p):
    with Image.open(p) as im:
        return np.array(im.convert("RGB")).astype(float) / 255


for r in records:
    if r["site"] == "moderate" and r["request"]["camera"]["id"] == "eye-se" and r["tag"] != "L3":
        a = pixels(OUT / "images/moderate-eye-se-L3.jpg")
        b = pixels(ROOT / r["passes"][0]["path"])
        delta = np.abs(a - b)
        metrics.append(
            {
                "tag": r["tag"],
                "meanAbsoluteSRGBDifference": float(delta.mean()),
                "fractionPixelsDifferenceAbove8Of255": float(
                    (np.max(delta, axis=2) > 8 / 255).mean()
                ),
            }
        )
summary = {
    "methods": (
        "Three repeat-level percentiles per site/configuration. "
        "JPEG raster comparisons quantify appearance change only."
    ),
    "renders": len(records),
    "projectionMatrixMaxDifference": max_diff,
    "meshGeometryHashes": {k: list(v)[0] for k, v in geometry.items()},
    "loopbackUsableMs": [round(load["usableMs"], 2) for load in data["coldLoads"]],
    "timing": sorted(rows, key=lambda r: (r["site"], r["tag"])),
    "imageDifferences": metrics,
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
