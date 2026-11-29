"""Reconstruct the CC0 Aukerman aerial photo subset locally using pycolmap + Brush."""

import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pycolmap as colmap
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
REV = "4e8031630f4193494c79b1c1d3524108826d1ba9"
API = f"https://api.github.com/repos/OpenDroneMap/odm_data_aukerman/contents/images?ref={REV}"


def run(temp, brush):
    folder = temp / "images"
    folder.mkdir(exist_ok=True, parents=True)
    info = json.load(urlopen(API))
    files = sorted(info, key=lambda f: f["name"])[:30]

    def get(f):
        out = folder / f["name"]
        body = urlopen(f["download_url"], timeout=90).read()
        im = Image.open(io.BytesIO(body))
        im.thumbnail((800, 800), Image.Resampling.LANCZOS)
        im.save(out, quality=94)
        return {
            "name": f["name"],
            "upstream_blob": f["sha"],
            "sha256": hashlib.sha256(body).hexdigest(),
        }

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        manifest = list(pool.map(get, files))
    db = temp / "features.db"
    if db.exists():
        raise ValueError("Use a fresh output directory for each run")
    tick = time.perf_counter()
    colmap.extract_features(
        db,
        folder,
        camera_mode=colmap.CameraMode.SINGLE,
        extraction_options=colmap.FeatureExtractionOptions(dict(num_threads=3)),
        device=colmap.Device.cpu,
    )
    colmap.match_exhaustive(
        db,
        matching_options=colmap.FeatureMatchingOptions(dict(num_threads=3)),
        device=colmap.Device.cpu,
    )
    sparse = temp / "sparse"
    sparse.mkdir()
    solutions = colmap.incremental_mapping(
        db,
        folder,
        sparse,
        options=colmap.IncrementalPipelineOptions(
            dict(num_threads=3, min_model_size=4, random_seed=421)
        ),
    )
    key, model = max(solutions.items(), key=lambda pair: pair[1].num_reg_images())
    sfm_s = time.perf_counter() - tick
    images = temp / "undistorted"
    colmap.undistort_images(images, sparse / str(key), folder, num_threads=3)
    results = temp / "trained"
    results.mkdir()
    tick = time.perf_counter()
    args = [
        str(brush),
        str(images),
        "--total-steps",
        "1000",
        "--eval-split-every",
        "6",
        "--eval-every",
        "1000",
        "--eval-save-to-disk",
        "--export-every",
        "1000",
        "--export-path",
        str(results.resolve()),
        "--max-splats",
        "65000",
        "--sh-degree",
        "0",
        "--refine-every",
        "80",
        "--max-resolution",
        "320",
    ]
    subprocess.run(args, cwd=temp, check=True)
    wall = time.perf_counter() - tick
    evals = sorted((results / "eval_1000").glob("*"))
    report = {}
    canvas = Image.new("RGB", (320 * len(evals), 508), "#163226")
    for i, item in enumerate(evals):
        measured = Image.open(item).convert("RGB")
        expected = (
            Image.open(images / "images" / (item.stem + ".JPG"))
            .convert("RGB")
            .resize(measured.size, Image.Resampling.LANCZOS)
        )
        err = np.square(np.asarray(expected).astype(float) - np.asarray(measured)).mean()
        report[item.name] = dict(size=measured.size, psnr_db=float(10 * np.log10(255**2 / err)))
        for row, img in enumerate([expected, measured]):
            img.thumbnail((320, 240))
            canvas.paste(img, (i * 320, row * 240))
        ImageDraw.Draw(canvas).text(
            (i * 320 + 5, 486),
            item.stem + "   " + str(round(report[item.name]["psnr_db"], 1)) + " dB",
            fill="white",
        )
    canvas.save(ROOT / "evidence/photo-heldout.jpg", quality=86)
    ply = (results / "export_1000.ply").read_bytes()
    count = int(re.search(rb"element vertex (\d+)", ply[:1000])[1])
    manifest = dict(
        repository="OpenDroneMap/odm_data_aukerman",
        revision=REV,
        rights="CC0 1.0",
        inputs=manifest,
        poses=model.num_reg_images(),
        sparse_points=model.num_points3D(),
        reprojection_error_px=model.compute_mean_reprojection_error(),
        sfm_s=sfm_s,
        brush_s=wall,
        gaussians=count,
        heldout=report,
        cloud_sha256=hashlib.sha256(ply).hexdigest(),
    )
    (ROOT / "evidence/photo-reconstruction.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch", type=Path)
    parser.add_argument("brush", type=Path)
    args = parser.parse_args()
    run(args.scratch.resolve(), args.brush.resolve())
