"""Compare a placed PLY to two locked property packs using measured ground triangles."""

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from prepare_property import check_source_pack, placed_points

from slopepack.steps.clip import SOURCE_NAMES


def terrain_differences(pack_dir, xyz, origin):
    raw = json.loads((pack_dir / "pack.json").read_bytes())
    if any(raw["origin"][k] != origin[k] for k in ("crs", "vdatum", "e", "n", "h")):
        raise ValueError("The two property packs must use the same frame")
    hf = raw["heightfield"]
    buf = gzip.decompress((pack_dir / "terrain.bin.gz").read_bytes())
    height, width = hf["height"], hf["width"]

    def view(name):
        rec = next(r for r in hf["buffers"] if r["name"] == name)
        return np.frombuffer(buf, rec["dtype"], count=rec["length"], offset=rec["offset"]).reshape(
            height, width
        )

    z = view("z")
    status = view("status")
    diff = np.full(len(xyz), np.nan)
    for k in range(0, len(xyz), 100000):
        points = xyz[k : k + 100000].astype("float64")
        col = (points[:, 0] - hf["x0"]) / hf["cell_m"]
        row = (points[:, 2] + hf["y0"]) / hf["cell_m"]
        c, r = np.floor(col).astype(int), np.floor(row).astype(int)
        inside = (c >= 0) & (r >= 0) & (c + 1 < width) & (r + 1 < height)
        c = np.clip(c, 0, width - 2)
        r = np.clip(r, 0, height - 2)
        offsets = [(0, 0), (0, 1), (1, 0), (1, 1)]
        for dr, dc in offsets:
            inside &= (status[r + dr, c + dc] == 1) & np.isfinite(z[r + dr, c + dc])
        a, b, d, e = [z[r + dr, c + dc].astype("float64") for dr, dc in offsets]
        u, v = col - c, row - r
        ground = np.where(
            u + v <= 1, a + u * (b - a) + v * (d - a), e + (1 - u) * (d - e) + (1 - v) * (b - e)
        )
        diff[k : k + len(points)] = np.where(inside, points[:, 1] - ground, np.nan)
    return diff


def summary(residuals):
    good = residuals[np.isfinite(residuals)]
    return {
        "count": len(good),
        "median_scan_minus_terrain_m": float(np.median(good)) if len(good) else None,
        "below_0.15_m_count": int(np.count_nonzero(good < -0.15)),
    }


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_source_roles(federal, municipal):
    for pack, expected in ((federal, "hrdem"), (municipal, "city20")):
        if pack["provenance"]["dem"]["measured"]["source"] != SOURCE_NAMES[expected]:
            raise ValueError(f"The comparison requires a {expected} ground source in this slot")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("federal_pack", "municipal_pack", "scan", "placement", "workspace", "output_dir"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    fed, city = args.federal_pack.resolve(), args.municipal_pack.resolve()
    pf, scan, workspace = args.placement, args.scan, args.workspace
    for folder in (fed, city):
        check_source_pack(folder)
    placement = json.loads(pf.read_bytes())
    federal_pack, municipal_pack = (json.loads((p / "pack.json").read_bytes()) for p in (fed, city))
    verify_source_roles(federal_pack, municipal_pack)
    origin = federal_pack["origin"]
    xyz, _, n, _ = placed_points(scan, placement, origin, limit=sys.maxsize)
    sample_indices = np.arange(min(200000, n)) * n // min(200000, n)
    with ZipFile(workspace) as bundle:
        meta = json.loads(bundle.read("workspace.json"))
        if (
            meta["scan_sha256"] != placement["scan_sha256"]
            or bundle.read("positions.bin") != xyz[sample_indices].astype("<f4").tobytes()
            or any(
                bundle.read(name) != (fed / name).read_bytes()
                for name in ["pack.json", "terrain.bin.gz", "site.dxf"]
            )
        ):
            raise ValueError(
                "The private workspace does not match the current placement and property pack"
            )
    federal = terrain_differences(fed, xyz, origin)
    municipal = terrain_differences(city, xyz, origin)
    both = np.isfinite(federal) & np.isfinite(municipal)
    result = {
        "checkout": subprocess.check_output(
            ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"], text=True
        ).strip(),
        "scope": (
            "All original PLY vertices in the saved placement, measured triangles only. "
            "Points include objects and vegetation. Differences do not measure field accuracy."
        ),
        "workspace_sha256": sha(workspace),
        "source_points": n,
        "federal_all": summary(federal),
        "municipal_all": summary(municipal),
        "shared_support_federal": summary(federal[both]),
        "shared_support_municipal": summary(municipal[both]),
        "display_sample_federal": summary(federal[sample_indices]),
        "sha256": {
            "scan": sha(scan),
            "placement": sha(pf),
            **{
                role + "/" + name: sha(folder / name)
                for role, folder in (("federal", fed), ("municipal", city))
                for name in ("pack.json", "terrain.bin.gz", "site.dxf")
            },
        },
    }
    args.output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (args.output_dir / "terrain-comparison.json").open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
