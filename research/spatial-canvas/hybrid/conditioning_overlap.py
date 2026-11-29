"""Quantify appearance spill within deterministic proposal mask on the matched camera."""

import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent / "evidence"


def rgb(name):
    return np.asarray(Image.open(ROOT / f"conditioning-{name}.png").convert("RGB")).astype(float)


base = rgb("mesh")
mask = rgb("mask")[:, :, 0] > 127
out = {
    "proposal_pixels": int(mask.sum()),
    "criterion": "any RGB channel absolute difference >10 of 255",
    "shape": base.shape,
}
for name in ["hybrid", "clipped"]:
    d = abs(rgb(name) - base).max(axis=2)
    out[name] = {
        "altered_proposal_pixels": int((mask & (d > 10)).sum()),
        "fraction": float((d[mask] > 10).mean()),
    }
(ROOT / "conditioning-overlap.json").write_text(json.dumps(out, indent=2) + "\n")
