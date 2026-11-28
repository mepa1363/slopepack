"""Read-only evaluation of registered synthetic attempts. Preserve the existing reviewer blind."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from slopepack.fal_images import NANO, NANO_ORIGINAL
from tests.c3_review import _load
from tests.fal_bakeoff_live import _match_registered_leg


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image(path):
    return np.asarray(Image.open(path).convert("RGB"))


def edge_distance(pixels):
    # A visible RGB transition within a 2 pixel radius. Shadows/textures also count.
    signal = np.zeros(pixels.shape[:2], dtype=bool)
    rgb = pixels.astype(np.int16)
    for axis in [0, 1]:
        delta = np.abs(np.diff(rgb, axis=axis)).max(axis=2) >= 30
        if axis == 0:
            signal[1:] |= delta
        else:
            signal[:, 1:] |= delta
    return (
        ndimage.distance_transform_edt(~signal) if signal.any() else np.full(signal.shape, 2048.0)
    )


def summarize(rows):
    valid = [r for r in rows if r["returned"]]
    return {
        "attempts": len(rows),
        "returned": len(valid),
        "first_returned": sum(r["trial"] == 1 for r in valid),
        "latency_median_s": float(np.median([r["latency_ms"] / 1000 for r in rows])),
        "latency_p95_s": float(np.percentile([r["latency_ms"] / 1000 for r in rows], 95)),
        **{
            k + "_median": float(np.median([r[k] for r in valid]))
            for k in ["reference_edge_support", "raw_equal_protected"]
        },
        "estimated_usd": sum(r["cost_microusd"] for r in rows if r["cost_basis"] == "estimate")
        / 1e6,
        "reserved_usd": sum(r["cost_microusd"] for r in rows if r["cost_basis"] == "reserved")
        / 1e6,
    }


def run(archive, out):
    out.mkdir(parents=True)
    first = archive / "spatial-c3-fal-nano"
    second = archive / "spatial-c3-fal-gemini"
    matrix, first_rows = _load(first, NANO)
    comparison, second_rows = _load(second, NANO_ORIGINAL)
    _match_registered_leg(comparison, first)
    rows, backgrounds, controls = [], {}, {}
    cases = list(sorted(matrix["landmarks"]))
    cell, header = 194, 45
    sheet = Image.new("RGB", (cell * 7, header + (cell + 35) * 6), "white")
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (12, 12),
        "Registered relighting trials | synthetic only | "
        "fixed camera within each row | first attempt per condition",
        fill="black",
    )
    sample_images = {}
    for case in cases:
        base = first / "plan" / (case + "-baseline")
        m = json.loads((base / "render.json").read_text())
        p = m["passes"]
        for ref in p.values():
            assert digest(base / ref["file"]) == ref["sha256"]
        rgb = image(base / p["rgb"]["file"])
        ids = np.fromfile(base / p["object_id"]["file"], dtype="<u4").reshape(rgb.shape[:2])
        protect = np.isin(ids, [o["code"] for o in m["objects"] if o["protected"]])
        assert np.array_equal(protect, np.asarray(Image.open(base / p["edit_mask"]["file"])) == 0)
        edges = np.zeros(ids.shape, bool)
        edges[1:] |= ids[1:] != ids[:-1]
        edges[:, 1:] |= ids[:, 1:] != ids[:, :-1]
        backgrounds[case] = rgb, protect, edges

        def support(values, boundary=edges):
            return float((edge_distance(values)[boundary] <= 2).mean())

        rng = np.random.default_rng(20261128)
        controls[case] = {
            "protected_px": int(protect.sum()),
            "boundary_px": int(edges.sum()),
            "self": support(rgb),
            "shift_16px": support(np.roll(rgb, 16, axis=1)),
            "uniform": support(np.full_like(rgb, 127)),
            "random_texture": support(rng.integers(0, 256, size=rgb.shape, dtype=np.uint8)),
        }
        depth = np.fromfile(base / p["depth"]["file"], "<f4").reshape(ids.shape)
        valid = np.isfinite(depth)
        lo, hi = np.percentile(depth[valid], [1, 99])
        displayed = np.zeros_like(ids, dtype="uint8")
        displayed[valid] = (
            30 + 220 * np.clip((depth[valid] - lo) / max(hi - lo, 1e-5), 0, 1)
        ).astype("u1")
        sample_images[case] = [
            ("Design RGB", Image.fromarray(rgb)),
            ("Axial depth, relative display", Image.fromarray(displayed)),
            (
                "Protected lines (enlarged)",
                Image.fromarray(ndimage.maximum_filter(protect, size=5).astype("u1") * 255),
            ),
        ]
    for record in first_rows + second_rows:
        case = record["case"]
        rgb, protect, edges = backgrounds[case]
        row = {
            k: record[k]
            for k in [
                "case",
                "trial",
                "model",
                "condition",
                "split",
                "controls",
                "control_sha256",
                "request_sha256",
                "revision_sha256",
                "camera_sha256",
                "effective_model",
                "image_sha256",
                "cost_basis",
                "cost_microusd",
                "error_code",
                "latency_ms",
            ]
        }
        candidate = record["candidate"]
        row["returned"] = candidate is not None
        if candidate:
            pixels = image(candidate)
            distance = edge_distance(pixels)
            row["reference_edge_support"] = float((distance[edges] <= 2).mean())
            row["raw_equal_protected"] = float(
                np.all(pixels[protect] == rgb[protect], axis=1).mean()
            )
            restored = np.where(protect[:, :, None], rgb, pixels)
            row["composited_equal_protected"] = float(
                np.all(restored[protect] == rgb[protect], axis=1).mean()
            )
            assert np.array_equal(restored[~protect], pixels[~protect])
        if row["trial"] == 1:
            label = ("2.5" if row["model"] == NANO_ORIGINAL else "NB2") + " / " + row["condition"]
            sample_images[case].append(
                (
                    label,
                    Image.open(candidate).convert("RGB")
                    if candidate
                    else Image.new("RGB", (128, 128), "#777"),
                )
            )
        rows.append(row)
    for i, case in enumerate(cases):
        for j, (label, img) in enumerate(sample_images[case]):
            y = header + i * (cell + 35)
            sheet.paste(
                img.convert("RGB").resize((cell - 4, cell - 4), Image.Resampling.LANCZOS),
                (j * cell, y),
            )
            draw.text((j * cell + 2, y + cell), case + " " + label, fill="black")
    sheet.save(out / "trial-board.jpg", quality=90)
    groups = defaultdict(list)
    for r in rows:
        for identifier in [
            r["model"],
            r["model"] + " / " + r["condition"],
            r["model"] + " / " + r["split"],
            r["case"] + " / " + r["model"] + " / " + r["condition"],
        ]:
            groups[identifier].append(r)
    result = {
        "method": "raw RGB change and canonical edge support are 2D proxies",
        "prompt": matrix["prompt"],
        "calibration": controls,
        "groups": {k: summarize(v) for k, v in groups.items()},
        "rows": rows,
        "actual_charge_usd": None,
        "human_scores": None,
        "new_dispatches": 0,
    }
    (out / "trials.json").write_text(json.dumps(result, indent=2) + "\n")
    # Failed attempts remain visible even though there is no returned image to display.
    failure_sheet = Image.new(
        "RGB", (850, 110 + 75 * sum(not r["returned"] for r in rows)), "white"
    )
    pen = ImageDraw.Draw(failure_sheet)
    pen.text(
        (16, 20),
        "Archived inference failures | all missing outputs retained in denominators",
        fill="black",
    )
    for i, r in enumerate(r for r in rows if not r["returned"]):
        pen.text(
            (16, 70 + 75 * i),
            f"{r['case']}    {r['condition']}    attempt {r['trial']}    "
            f"{r['error_code']}    {r['latency_ms'] / 1000:.2f} s    No returned image",
            fill="black",
        )
    failure_sheet.save(out / "failures.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.archive, args.output)
