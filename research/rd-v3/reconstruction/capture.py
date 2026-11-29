"""Estimate an explicitly unverified SfM-to-metric similarity using public camera geotags."""

import argparse
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
from controls import HERE, apply, save, sha, stats
from PIL import Image
from pyproj import Transformer

HYBRID = HERE.parents[1] / "spatial-canvas/hybrid"
INPUT = HERE / "capture-controls.json"


def dms(value, hemisphere):
    degrees, minutes, seconds = map(float, value)
    return (degrees + minutes / 60 + seconds / 3600) * (-1 if hemisphere in ("S", "W") else 1)


def extract(sparse):
    import pycolmap

    receipt = json.loads((HYBRID / "evidence/photo-reconstruction.json").read_bytes())
    projection = pycolmap.Reconstruction(sparse)

    def camera(record):
        name = record["name"]
        url = f"https://raw.githubusercontent.com/{receipt['repository']}/{receipt['revision']}/images/{name}"
        with urlopen(Request(url, headers={"Range": "bytes=0-131071"}), timeout=30) as res:
            prefix = res.read(131072)
        gps = Image.open(io.BytesIO(prefix)).getexif().get_ifd(34853)
        center = projection.find_image_with_name(name).projection_center()
        return dict(
            name=name,
            headerSha256=hashlib.sha256(prefix).hexdigest(),
            sourceSha256=record["sha256"],
            center=center.tolist(),
            lon=dms(gps[4], gps[3]),
            lat=dms(gps[2], gps[1]),
            altitude=float(gps[6]) * (-1 if gps.get(5) in (1, b"\x01") else 1),
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(camera, receipt["inputs"]))
    save(
        INPUT,
        dict(
            revision=receipt["revision"],
            repo=receipt["repository"],
            license="CC0-1.0",
            source=(
                "EXIF GPS of 30 public Aukerman images; camera centres from "
                "stripped-image v2 reconstruction"
            ),
            rows=rows,
        ),
    )


def score():
    inputs = json.loads(INPUT.read_bytes())
    rows = inputs["rows"]
    src = np.asarray([r["center"] for r in rows])
    projected = Transformer.from_crs(4326, 32617, always_xy=True)
    x, y = projected.transform([r["lon"] for r in rows], [r["lat"] for r in rows])
    cam = np.column_stack([x, y, [r["altitude"] for r in rows]])
    origin = cam[0]
    dst = cam - origin
    hold = np.arange(len(rows)) % 3 == 2
    a, b = src[~hold], dst[~hold]
    ac, bc = a - a.mean(0), b - b.mean(0)
    u, s, vt = np.linalg.svd(bc.T @ ac)
    sign = np.sign(np.linalg.det(u @ vt))
    rotation = u @ np.diag([1, 1, sign]) @ vt
    scale = float((s @ [1, 1, sign]) / np.sum(ac**2))
    transform = np.eye(4)
    transform[:3, :3] = scale * rotation
    transform[:3, 3] = b.mean(0) - transform[:3, :3] @ a.mean(0)
    diff = apply(src, transform) - dst
    errors = np.linalg.norm(diff, axis=1)
    assert np.linalg.det(transform[:3, :3]) > 0
    return dict(
        frame=(
            "EPSG:32617 easting/northing offset from first tag; relative EXIF altitudes "
            "of unknown vertical datum"
        ),
        origin=origin.tolist(),
        imageCount=len(rows),
        heldOutEveryThird=int(hold.sum()),
        fitCount=int((~hold).sum()),
        fitErrorsM=stats(errors[~hold]),
        heldOutErrorsM=stats(errors[hold]),
        heldOutHorizontalRmseM=float(np.sqrt(np.mean(np.sum(diff[hold, :2] ** 2, axis=1)))),
        heldOutVerticalRmseM=float(np.sqrt(np.mean(diff[hold, 2] ** 2))),
        candidateTransform=transform.ravel().tolist(),
        scale=scale,
        controlFileSha256=sha(INPUT),
        splatSha256=sha(HYBRID / "assets/aukerman.splat"),
        mode="mesh-only for metric site overlay",
        reason=(
            "Camera tags have unknown accuracy and vertical datum. "
            "Independent ground checkpoints unavailable."
        ),
        rows=[
            dict(name=r["name"], role="check" if h else "fit", deltaENU=d.tolist())
            for r, h, d in zip(rows, hold, diff, strict=True)
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--extract",
        type=Path,
        help="undistorted/sparse directory from the v2 Aukerman pycolmap run",
    )
    args = p.parse_args()
    if args.extract:
        extract(args.extract)
    save(HERE / "evidence/park-capture-registration.json", score())
