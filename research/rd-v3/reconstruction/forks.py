"""Read pinned upstream sources in a temporary cache. Check Git blob identities before execution."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import rasterio
from controls import HERE, save, sha, stats
from pyproj import Transformer

CALGARY = "edwinzhng/slop-calgary"
HELSINKI = "kinotus/slop-helsinki"
GLENS = "strapcat/slop-glens-falls"
PINS = {
    CALGARY: (
        "4831e7f026f50a91b341e924b86c81c604e20c42",
        {
            "app/geo.js": "89b06666962378d0109d425344fa0f8dffb07ed8",
            "data/calgary-neighbourhood-terrain.bin": "9dee808e605e32b562b6170eb0a837d5d7f76464",
            "data/calgary-neighbourhood-terrain.json": "8749ad2edf310e5d06a87f8d0bc0b920d5466f40",
        },
    ),
    HELSINKI: (
        "3a57029d056ac7f1d0eafcb8869e8bcf1528a9bf",
        {"js/terrain.js": "ee0f428455fd84b2b3ed6d3ed2978ef60c942b9f"},
    ),
    GLENS: (
        "91b8405e7e9ff80ede52fa87f11181ff3658b1ba",
        {
            "tools/gf/data/gf_lidar_trees.json": "3cf223e3a1638102d06a85f1d9f4e8635ce8fa19",
            "tools/gf/geo-frame.mjs": "dc4f67ea97a43b7a3073aa3120af2d821f1f35b7",
            "tools/gf/build-gf-trees.mjs": "f36e7b656d1a94d3b709ffdeb8a0f07dc4046f80",
        },
    ),
}


def acquire(folder):
    hashes = {}
    for repo, (pin, files) in PINS.items():
        for rel, oid in files.items():
            location = folder / repo / rel
            location.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://raw.githubusercontent.com/{repo}/{pin}/{rel}"
            if not location.exists():
                location.write_bytes(urlopen(url, timeout=40).read())
            content = location.read_bytes()
            blob = b"blob " + str(len(content)).encode() + b"\0" + content
            if hashlib.sha1(blob).hexdigest() != oid:
                raise ValueError("Incorrect upstream blob for " + url)
            hashes[url] = sha(location)
    return hashes


def regional_offsets(points, grid, manifest):
    cols, rows = ((points - manifest["origin"]) / manifest["step"]).T
    valid = (cols >= 0) & (rows >= 0) & (cols < grid.shape[1] - 1) & (rows < grid.shape[0] - 1)
    c, r = np.floor(cols[valid]).astype(int), np.floor(rows[valid]).astype(int)
    u, v = cols[valid] - c, rows[valid] - r
    a, b, d, e = grid[r, c], grid[r, c + 1], grid[r + 1, c], grid[r + 1, c + 1]
    return valid, np.where(
        u + v <= 1, a * (1 - u - v) + b * u + d * v, e * (u + v - 1) + b * (1 - v) + d * (1 - u)
    )


def compare_park(folder, site):
    data = folder / CALGARY / "data"
    manifest = json.loads((data / "calgary-neighbourhood-terrain.json").read_bytes())
    packed = data / "calgary-neighbourhood-terrain.bin"
    assert sha(packed) == manifest["sha256"]
    values = (
        np.fromfile(packed, dtype="<i2").reshape(manifest["height"], manifest["width"])
        * manifest["unit"]
    )
    src = HERE.parents[1] / "calgary-fusion/inputs" / site
    bbox = json.loads((src / "receipt.json").read_bytes())["bbox_2955"]
    with rasterio.open(src / "dem.tif") as ds:
        lev = ds.read(1, masked=True).astype(float).filled(np.nan)
        col, row = np.meshgrid(np.arange(ds.width) + 0.5, np.arange(ds.height) + 0.5)
        x, y = ds.transform * (col, row)
        in_site = (x >= bbox[0]) & (x < bbox[2]) & (y >= bbox[1]) & (y < bbox[3]) & np.isfinite(lev)
        lon, lat = Transformer.from_crs(ds.crs, 4326, always_xy=True).transform(
            x[in_site], y[in_site]
        )
    command = """
        import {project} from './app/geo.js';
        import fs from 'node:fs';
        const points = JSON.parse(fs.readFileSync(0));
        console.log(JSON.stringify(points.map(point=>project(...point))));
    """
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", command],
        cwd=folder / CALGARY,
        input=json.dumps(np.column_stack([lon, lat]).tolist()),
        text=True,
        capture_output=True,
        check=True,
    )
    xy = np.asarray(json.loads(proc.stdout))
    valid, game = regional_offsets(xy, values, manifest)
    ground = lev[in_site][valid]
    out = dict(
        coverage=int(valid.sum()), referenceCells=len(xy), slopepackDtmHash=sha(src / "dem.tif")
    )
    if len(ground):
        difference = game - ground
        out.update(
            gameOffsetSpanM=float(np.ptp(game)),
            slopepackGroundSpanM=float(np.ptp(ground)),
            relativeReliefDifference=stats(difference - np.mean(difference)),
            alignment=(
                "One mean vertical offset removed across overlap. "
                "Diagnostic shape comparison with regional layer only."
            ),
        )
    return out


def run(folder):
    hashes = acquire(folder)
    # The Glens Falls builder validates the count, flags, bounds and duplicates before publishing.
    glens = folder / GLENS
    destination = glens / "trees-output.js"
    logs = subprocess.run(
        ["node", "tools/gf/build-gf-trees.mjs", str(destination)],
        cwd=glens,
        check=True,
        text=True,
        capture_output=True,
    )
    doc = json.loads((glens / "tools/gf/data/gf_lidar_trees.json").read_bytes())
    proc = subprocess.run(
        ["node", str(HERE / "helsinki.mjs"), str(folder / HELSINKI / "js/terrain.js")],
        check=True,
        text=True,
        capture_output=True,
    )
    return dict(
        pins={repo: pin for repo, (pin, _) in PINS.items()},
        sha256=hashes,
        glensFalls=dict(
            log="\n".join(
                line
                for line in logs.stdout.splitlines()
                if not line.startswith("[gf-trees] wrote ")
            ),
            counts=doc["counts"],
            generatedSha256=sha(destination),
        ),
        helsinki=json.loads(proc.stdout),
        calgary={name: compare_park(folder, name) for name in ["riley", "nose"]},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        save(HERE / "evidence/forks.json", run((args.cache or Path(scratch)).resolve()))
