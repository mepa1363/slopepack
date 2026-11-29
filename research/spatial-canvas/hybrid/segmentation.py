"""Local prompt and automatic masks scored against pre-drawn image annotations."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw
from rasterio.features import shapes
from rasterio.transform import Affine
from samgeo.samgeo import SamGeo
from scipy.ndimage import binary_erosion, distance_transform_edt
from segment_anything import SamAutomaticMaskGenerator
from shapely.geometry import mapping, shape

ROOT = Path(__file__).resolve().parent
# Pixel-space visual annotations, made before inference. One instance per prompt.
# The public conservatory stands in for the building class. No visible validated deck.
LABELS = {
    "building": [
        (92, 123),
        (141, 117),
        (148, 111),
        (193, 110),
        (204, 106),
        (215, 111),
        (218, 140),
        (214, 147),
        (205, 147),
        (200, 126),
        (193, 132),
        (164, 136),
        (162, 152),
        (151, 156),
        (146, 138),
        (115, 141),
        (112, 155),
        (99, 160),
        (94, 156),
    ],
    "lawn": [
        (73, 170),
        (92, 178),
        (114, 175),
        (119, 191),
        (116, 205),
        (141, 204),
        (147, 209),
        (137, 213),
        (39, 216),
        (33, 214),
        (53, 199),
        (62, 190),
    ],
    "path": [
        (5, 217),
        (41, 196),
        (55, 186),
        (64, 169),
        (72, 168),
        (67, 185),
        (61, 195),
        (53, 201),
        (21, 219),
        (0, 233),
        (0, 223),
    ],
    "canopy": [
        (168, 46),
        (176, 40),
        (190, 38),
        (201, 46),
        (207, 59),
        (203, 74),
        (193, 81),
        (177, 77),
        (168, 72),
        (163, 61),
    ],
}
POINTS = {"building": [151, 129], "lawn": [88, 195], "path": [45, 198], "canopy": [188, 58]}


def measure(pred, truth, gsd):
    boundary_a, boundary_b = pred ^ binary_erosion(pred), truth ^ binary_erosion(truth)
    errors = (
        np.r_[
            distance_transform_edt(~boundary_b)[boundary_a],
            distance_transform_edt(~boundary_a)[boundary_b],
        ]
        * gsd
    )
    intersection = (pred & truth).sum()
    return dict(
        iou=float(intersection / (pred | truth).sum()),
        false_positive_pixels=int((pred & ~truth).sum()),
        symmetric_boundary_mean_m=float(errors.mean()) if pred.any() else None,
        symmetric_boundary_p95_m=float(np.percentile(errors, 95)) if pred.any() else None,
    )


def main(checkpoint):
    source = json.loads((ROOT / "public/aerial-source.json").read_text())
    img = Image.open(ROOT / "public/aerial.png").convert("RGB")
    rgb = np.array(img)
    torch.set_num_threads(3)
    tick = time.perf_counter()
    model = SamGeo(model_type="vit_b", automatic=False, checkpoint=str(checkpoint), device="cpu")
    load_s = time.perf_counter() - tick
    tick = time.perf_counter()
    model.set_image(rgb)
    encoder_s = time.perf_counter() - tick
    candidates, reports, truth_by_class = [], [], {}
    draw = ImageDraw.Draw(img)
    for name, coords in LABELS.items():
        label = Image.new("L", img.size)
        ImageDraw.Draw(label).polygon(coords, fill=1)
        truth = np.asarray(label).astype(bool)
        truth_by_class[name] = truth
        draw.line(coords + [coords[0]], fill="#fcca4d", width=1)
        box = [float(v) for v in label.getbbox()]
        for mode in ["point", "box"]:
            tick = time.perf_counter()
            args = (
                dict(point_coords=[POINTS[name]], point_labels=[1])
                if mode == "point"
                else dict(boxes=box)
            )
            masks, scores, _ = model.predict(**args, return_results=True)
            index = int(np.argmax(scores))
            pred = np.asarray(masks[index]).astype(bool)
            reports.append(
                dict(
                    candidate_class=name,
                    prompt=mode,
                    latency_s=time.perf_counter() - tick,
                    predicted_iou=float(scores[index]),
                    **measure(pred, truth, source["pixel_size_m"]),
                )
            )
            if mode == "box":
                Image.fromarray(pred.astype("uint8") * 255).save(ROOT / f"evidence/mask-{name}.png")
                for geom, _ in shapes(
                    pred.astype("uint8"), mask=pred, transform=Affine(*source["transform"])
                ):
                    footprint = shape(geom).simplify(0.6, preserve_topology=True)
                    if footprint.is_valid and footprint.area >= 0.36:
                        candidates.append(
                            dict(
                                type="Feature",
                                geometry=mapping(footprint),
                                properties=dict(
                                    suggestion=name,
                                    source=source["item"],
                                    date=source["date"],
                                    review="unreviewed",
                                    provenance="SamGeo box prompt, human-specified class",
                                    predicted_iou=float(scores[index]),
                                ),
                            )
                        )
                boundary = pred ^ binary_erosion(pred)
                image_array = np.array(img)
                image_array[boundary] = [33, 255, 213]
                img = Image.fromarray(image_array)
                draw = ImageDraw.Draw(img)
    img.resize((512, 512), Image.Resampling.NEAREST).save(ROOT / "evidence/segmentation.png")
    tick = time.perf_counter()
    # Same SAM model as SamGeo automatic mode, retaining all returned instances for scoring.
    auto = SamAutomaticMaskGenerator(model.sam, points_per_side=8, points_per_batch=8).generate(rgb)
    auto_stats = {
        k: max((measure(a["segmentation"], v, 0.6)["iou"] for a in auto), default=0)
        for k, v in truth_by_class.items()
    }
    stats = dict(
        weights_sha256=hashlib.file_digest(checkpoint.open("rb"), "sha256").hexdigest(),
        labels=LABELS,
        points=POINTS,
        weights_load_s=load_s,
        encoder_s=encoder_s,
        results=reports,
        automatic=dict(
            grid=8,
            instances=len(auto),
            elapsed_s=time.perf_counter() - tick,
            oracle_best_iou=auto_stats,
        ),
        deck="absent / unverifiable in selected crop",
        manual_correction_s=None,
        reviewer="agent visual annotation, independent human review pending",
    )
    (ROOT / "evidence/segmentation.json").write_text(json.dumps(stats, indent=2) + "\n")
    (ROOT / "evidence/candidates.json").write_text(
        json.dumps(dict(crs=source["crs"], features=candidates), indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    main(parser.parse_args().checkpoint)
