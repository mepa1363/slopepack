"""Verify every delivered model image, compare protected pixels, and publish visual comparisons."""

import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_erosion

RD = Path(__file__).resolve().parents[1]
EVIDENCE = RD / "evidence"
parser = argparse.ArgumentParser()
parser.add_argument("render_root", type=Path)
parser.add_argument(
    "ledgers", nargs="*", default=["local-ai", "local-ai-fp32", "local-ai-grid", "local-ai-park"]
)
parser.add_argument("--ledger-root", type=Path, default=EVIDENCE)
parser.add_argument("--report-dir", type=Path, default=EVIDENCE)
args = parser.parse_args()
args.report_dir.mkdir(exist_ok=True, parents=True)
summary = {}
inputs = {}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def conditioned(site, camera, size):
    if site.startswith("registered-"):
        folder = RD / "hybrid/evidence"
        native = Image.open(
            folder / ("conditioning-" + site.removeprefix("registered-") + ".png")
        ).convert("RGB")
        initial = (384, max(8, round(native.height / native.width * 384 / 8) * 8))
        ref = native.resize(initial, Image.Resampling.LANCZOS)
        mask = (
            Image.open(folder / "conditioning-mask.png")
            .convert("L")
            .resize(initial, Image.Resampling.NEAREST)
        )
        eligible = np.asarray(mask) >= 128
        edge = Image.fromarray(
            ((eligible ^ binary_erosion(eligible)) * 255).astype("uint8")
        ).convert("RGB")
        if size != initial:
            ref = ref.resize(size, Image.Resampling.LANCZOS)
            edge = edge.resize(size, Image.Resampling.NEAREST)
            mask = mask.resize(size, Image.Resampling.NEAREST)
    else:
        folder = args.render_root / site / camera
        ref = Image.open(folder / "rgb.png").convert("RGB")
        mask = Image.open(folder / "edit-mask.png").convert("L")
        edge = np.fromfile(folder / "edges.u8", np.uint8).reshape(ref.height, ref.width) * 255
        edge = Image.fromarray(edge).convert("RGB").resize(size, Image.Resampling.NEAREST)
        mask = mask.resize(size, Image.Resampling.NEAREST)
        ref = ref.resize(size, Image.Resampling.LANCZOS)
    return ref, np.asarray(mask) < 128, edge


for name in args.ledgers:
    folder = args.ledger_root / name
    ledger = json.loads((folder / "results.json").read_bytes())
    results = []
    for r in ledger["rows"]:
        file = folder / r["image"]
        assert sha(file.read_bytes()) == r["sha256"]
        raw = Image.open(file).convert("RGB")
        ref, locked, edge = conditioned(r["site"], r["camera"], raw.size)
        identity = dict(
            size=list(raw.size),
            source_rgb_sha256=sha(ref.tobytes()),
            locked_u8_sha256=sha(locked.astype("uint8").tobytes()),
            control_rgb_sha256=sha(edge.tobytes()),
        )
        assert all(r.get("inputs", {}).get(k, v) == v for k, v in identity.items())
        inputs["/".join([name, r["site"], r["camera"]])] = identity
        a, b = np.asarray(ref), np.asarray(raw)
        changed = int(np.any(a != b, axis=2)[locked].sum())
        assert changed == r["raw_locked_pixels_changed"] and int(locked.sum()) == r["locked_pixels"]
        filtered = any(r["filtered"] or [])
        if not filtered:
            localized = np.asarray(Image.open(folder / ("localized-" + r["image"])).convert("RGB"))
            assert np.array_equal(localized[locked], a[locked])
            assert np.array_equal(localized[~locked], b[~locked])
        results.append(
            dict(
                site=r["site"],
                scale=r["explicit_edge_scale"],
                s=r["seconds"],
                filtered=filtered,
                raw_locked_fraction=changed / locked.sum(),
            )
        )
    groups = {}
    for site in sorted({r["site"] for r in results}):
        for scale in sorted({r["scale"] for r in results}):
            matching = [r for r in results if (r["site"], r["scale"]) == (site, scale)]
            visible = [r["raw_locked_fraction"] for r in matching if not r["filtered"]]
            groups[f"{site}/scale={scale:g}"] = dict(
                calls=len(matching),
                returned=len(visible),
                median_raw_protected_fraction_changed=float(statistics.median(visible))
                if visible
                else None,
            )
    times = [r["s"] for r in results]
    summary[name] = dict(
        calls=len(results),
        filtered=sum(r["filtered"] for r in results),
        wall_s_sum=sum(times),
        median_s=statistics.median(times),
        range_s=[min(times), max(times)],
        strata=groups,
    )


# Seed 23 was the first shared unfiltered 384 px pair. Retain filtered tiles on the grid.
def sheet(rows, size, path, footer):
    w, h = size
    canvas = Image.new("RGB", (w * len(rows[0]), (h + 22) * len(rows) + 25), "white")
    for i, row in enumerate(rows):
        for j, (img, label) in enumerate(row):
            img = img.copy()
            img.thumbnail((w, h), Image.Resampling.LANCZOS)
            canvas.paste(img, (j * w, i * (h + 22)))
            ImageDraw.Draw(canvas).text((j * w + 3, i * (h + 22) + h + 2), label, fill="black")
    ImageDraw.Draw(canvas).text((3, canvas.height - 21), footer, fill="black")
    canvas.save(path, quality=90)


if "local-ai-fp32" in summary:
    folder = args.ledger_root / "local-ai-fp32"
    lines = []
    for site in ["moderate", "registered-mesh", "registered-hybrid"]:
        case = f"{site}-oblique-23"
        raw = Image.open(folder / (case + "-1.png"))
        ref, _, _ = conditioned(site, "oblique", raw.size)
        lines.append(
            [
                (ref, site + " / source"),
                (Image.open(folder / (case + "-0.png")), "Seed 23 / no explicit edge"),
                (raw, "Seed 23 / edge conditioned"),
                (
                    Image.open(folder / ("localized-" + case + "-1.png")),
                    "Identical locked pixels / composite",
                ),
            ]
        )
    sheet(
        lines,
        (384, 256),
        args.report_dir / "ai-comparison.jpg",
        "Houseplant by Marcel Padilla, CC BY 4.0. Rotated and scaled in the hybrid view.",
    )
if "local-ai-grid" in summary:
    folder = args.ledger_root / "local-ai-grid"
    lines = []
    for site in ["flat", "moderate", "steep"]:
        for kind in ["source", "edge"]:
            row = []
            for camera in ["top", "oblique", "reverse", "eye"]:
                raw = Image.open(folder / f"{site}-{camera}-23-1.png")
                img = conditioned(site, camera, raw.size)[0] if kind == "source" else raw
                row.append((img, f"{site} / {camera} / {kind}"))
            lines.append(row)
    sheet(
        lines,
        (192, 128),
        args.report_dir / "ai-four-views.jpg",
        "Seed 23, all four cameras. Black tiles are recorded filtered results.",
    )
if "local-ai-park" in summary:
    folder = args.ledger_root / "local-ai-park"
    lines = []
    for site in ["park-photo", "park-sparse", "park-splat"]:
        samples = [Image.open(folder / f"{site}-DSC00229-{seed}-0.png") for seed in [11, 23, 37]]
        ref, _, _ = conditioned(site, "DSC00229", samples[0].size)
        lines.append(
            [(ref, site + " / input")]
            + [
                (im, f"Seed {seed} / no explicit edge")
                for seed, im in zip([11, 23, 37], samples, strict=True)
            ]
        )
    sheet(
        lines,
        (192, 144),
        args.report_dir / "ai-park.jpg",
        "Aukerman park CC0. One camera, matched prompt. Gray indicates withheld triangles.",
    )

# Approximate image-space annotations of the visible roof on the fixed seed-23 case.
# The broad change in roof shape makes semantic vertex correspondence uncertain.
source = [(159, 56), (181, 49), (206, 54), (185, 64)]
generated = [(169, 60), (194, 46), (233, 61), (229, 79)]


def roof(points):
    mask = Image.new("1", (384, 200))
    ImageDraw.Draw(mask).polygon(points, fill=1)
    return np.asarray(mask)


left, right = roof(source), roof(generated)
drift = [
    100 * math.dist(a, b) / math.hypot(384, 200) for a, b in zip(source, generated, strict=True)
]
visual = dict(
    case="local-ai-fp32/registered-mesh-oblique-23-1.png",
    annotator="agent visual estimate, not independent human review",
    source_roof_vertices=source,
    generated_roof_vertices=generated,
    coordinate_unit="pixels, origin top-left, 384 x 200",
    approximate_roof_iou=float((left & right).sum() / (left | right).sum()),
    candidate_vertex_drift_percent_diagonal=drift,
    landmark_uncertainty="Several pixels. Roof deformation makes vertex correspondence uncertain.",
    structures="One house-like form. New perimeter rail and doorway visible.",
    proposed="Two source seats. Neither identifiable with confidence in the raw image.",
    occlusion="Generated building occupies part of the source seating/deck region.",
    realism="Toy-scale garden surrounded by nonphotographic background.",
    outcome="withhold, deterministic view retained",
)
(args.report_dir / "image-assessment.json").write_text(
    json.dumps(dict(runs=summary, inputs=inputs, visual=visual), indent=2) + "\n"
)
