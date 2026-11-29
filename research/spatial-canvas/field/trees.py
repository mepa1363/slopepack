"""Run OpenGeos GeoAI's text detector and SAM mask predictor on the same local NAIP crop."""

import hashlib
import json
import os
import resource
from pathlib import Path
from time import perf_counter

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
import numpy as np
import torch
from geoai.segment import GroundedSAM
from huggingface_hub import snapshot_download
from PIL import Image, ImageDraw

RD = Path(__file__).resolve().parents[1]
PINS = {
    "IDEA-Research/grounding-dino-tiny": "a2bb814dd30d776dcf7e30523b00659f4f141c71",
    "facebook/sam-vit-base": "70c1a07f894ebb5b307fd9eaaee97b9dfc16068f",
}
paths = [
    snapshot_download(m, revision=s, allow_patterns=["*.json", "*.txt", "model.safetensors"])
    for m, s in PINS.items()
]
image_path = RD / "hybrid/public/aerial.png"
img = Image.open(image_path).convert("RGB")
manual = json.loads((RD / "hybrid/evidence/segmentation.json").read_bytes())["labels"]["canopy"]
truth = Image.new("1", img.size)
ImageDraw.Draw(truth).polygon([tuple(p) for p in manual], fill=1)
truth = np.asarray(truth)
torch.set_num_threads(3)
start = perf_counter()
model = GroundedSAM(*paths, device="cpu", threshold=0.30)
load = perf_counter() - start
start = perf_counter()
boxes = model._apply_nms(model._detect(img, ["tree"]), 0.5)
result = model._segment(img, boxes)
masks = []
for det in result:
    pred = np.asarray(det.mask, dtype=bool)
    masks.append(
        dict(
            score=float(det.score),
            box=det.box.xyxy,
            iou_with_named_crown=float((pred & truth).sum() / (pred | truth).sum()),
        )
    )
report = dict(
    models=PINS,
    code="opengeos/geoai@74732c18f3c252e5512f306d3420f07f648b726b",
    local_inference=True,
    device="cpu",
    load_s=load,
    detect_and_segment_s=perf_counter() - start,
    max_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    image_sha256=hashlib.sha256(image_path.read_bytes()).hexdigest(),
    threshold=0.30,
    review_status="candidate",
    named_crown_count=1,
    detections=masks,
)
(RD / "evidence/geoai-trees.json").write_text(json.dumps(report, indent=2) + "\n")
