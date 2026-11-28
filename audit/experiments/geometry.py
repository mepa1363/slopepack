"""Compare compiled meshes to independently defined analytic surfaces and boundaries."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.transform import from_origin
from shapely.affinity import translate
from shapely.geometry import box, mapping
from slopepack.steps.scene import compile_scene
from tests.conftest import lot as fixture
from tests.synthetic import feature, write_options

from slopepack.raster import NODATA, write_raster
from slopepack.steps.check import check
from slopepack.steps.clip import clip
from slopepack.terrain import horn_gradient

E, N = 705000, 5659000


def height(s, x, y):
    cut, step = s.get("step", [0, 0])
    return 1000 + s["a"] * x + s["b"] * y + s.get("cross", 0) * x * y + step * (x >= cut)


def read(path):
    return json.loads(path.read_text())


def setup(root, s):
    root.mkdir()
    lot = fixture.__wrapped__(root)
    w, h = s["size"]
    parcel = box(0, 0, w, h)
    if s.get("notch"):
        parcel = parcel.difference(box(w / 2, h / 2, w, h))
    roof = box(1, h - 5, 4, h - 2)
    tree = box(w - 5, 2, w - 3, 4)
    obstacles = [tree, roof]
    if s.get("wall"):
        obstacles.append(box(10.8, 4, 11.2, h - 4))
    hole = box(5, 7, 8, 11) if s.get("hole") else None
    path = lot.work / "site.json"
    site = read(path)
    site["parcel"]["geometry"] = mapping(translate(parcel, E, N))
    site["footprints"][0]["geometry"] = mapping(translate(roof, E, N))
    site["footprints"][0]["area_m2"] = roof.area
    path.write_text(json.dumps(site))
    west, north = -10, h + 10
    y, x = np.mgrid[0 : h + 20, 0 : w + 20]
    x = x + west + 0.5
    y = north - y - 0.5
    z = height(s, x, y)
    if hole is not None:
        z[(x > 5) & (x < 8) & (y > 7) & (y < 11)] = NODATA
    raw = lot.raw / "ground.tif"
    write_raster(raw, z, from_origin(E + west, N + north, 1, 1), "float32", NODATA)
    (lot.work / "dem_sources.json").write_text(
        json.dumps(
            {
                "vertical_datum": "CGVD2013",
                "selected": {
                    "id": "Audit-analytic",
                    "acquired": "2026-11-28",
                    "epsg": 2955,
                    "resolution_m": 1,
                    "raw_file": "raw/ground.tif",
                },
            }
        )
    )
    clip(lot)
    return lot, parcel, obstacles, hole


def choose(s, brief, parcel, obstacles, hole, dem_grid):
    if "unsupported" in brief:
        return {"status": "unknown", "missing": brief["unsupported"]}
    if "conflict" in brief:
        return {"status": "rejected", "reason": "explicitly protected tree"}
    w, h = s["size"]
    dx, dy = brief["size"]
    possible = []
    for y in range(h - dy + 1):
        for x in range(w - dx + 1):
            p = box(x, y, x + dx, y + dy)
            if not parcel.covers(p) or any(p.intersects(o) for o in obstacles):
                continue
            if hole is not None and p.intersects(hole.buffer(1.5)):
                continue
            xx, yy = np.meshgrid(x + np.arange(dx) + 0.5, y + np.arange(dy) + 0.5)
            samples, transform, nodata = dem_grid
            cols, rows = (~transform) @ (xx + E, yy + N)
            z = samples[np.floor(rows).astype(int), np.floor(cols).astype(int)].astype(np.float64)
            if not np.isfinite(z).all() or np.any(z == nodata):
                continue
            level = float(np.median(z))
            possible.append((round(float(np.abs(z - level).sum()), 6), x, y, level))
    if not possible:
        return {"status": "rejected", "reason": "no feasible footprint on 1 m grid"}
    volume, x, y, level = min(possible)
    return {
        "status": "candidate",
        "op": "add_terrace",
        "surface": brief["surface"],
        "bounds": [x, y, x + dx, y + dy],
        "level_m": level,
        "modelled_bank_m3": volume,
        "unknown": ["field verification", "structural and accessibility review", "cost"],
    }


def compile_manual(lot, geom, obstacles, level, surface, folder):
    options = lot.root / "options.gpkg"
    if options.exists():
        options.unlink()  # only our disposable synthetic lot
    write_options(
        options,
        terraces=[feature(translate(geom, E, N), option="A", level_m=level, surface=surface)],
        keep=[feature(translate(obstacles[0], E, N), kind="tree")],
    )
    os.utime(options, (1795867200, 1795867200))
    check(lot)
    manifest = compile_scene(lot, folder, option="A")
    return read(manifest), read(lot.work / "checks.json")


def metrics(lot, s, parcel, baseline, out):
    origin = baseline["origin"]
    home = lot.root / "baseline"
    obj = next(o for o in baseline["objects"] if o["kind"] == "terrain")
    mesh = read(home / obj["geometry"]["path"])
    v = np.asarray(mesh["vertices"]) + [origin["e"] - E, origin["n"] - N, origin["h"]]
    tri = v[np.asarray(mesh["indices"]).reshape(-1, 3)]
    mid = tri.mean(axis=1)
    from shapely import contains_xy

    inside = contains_xy(parcel, mid[:, 0], mid[:, 1])
    mid = mid[inside]
    err = mid[:, 2] - height(s, mid[:, 0], mid[:, 1])
    q = np.percentile(np.abs(err), 95)
    expected_boundary = parcel.boundary
    ob = next(o for o in baseline["objects"] if o["kind"] == "parcel")
    rings = read(home / ob["geometry"]["path"])
    from shapely.geometry import MultiLineString

    xy = np.array(rings["vertices"])[:, :2] + [origin["e"] - E, origin["n"] - N]
    actual = MultiLineString(xy[np.asarray(rings["indices"]).reshape(-1, 2)].tolist())
    with rasterio.open(lot.work / "dem.tif") as src:
        z = src.read(1)
        yy, xx = np.indices(z.shape)
        xx = src.transform.c - E + xx + 0.5
        yy = src.transform.f - N - yy - 0.5
        valid = (z != src.nodata) & np.isfinite(z)
        gx, gy = horn_gradient(z, valid, 1)
        mask = contains_xy(parcel, xx, yy) & np.isfinite(gx)
        if "step" in s:
            mask &= np.abs(xx - s["step"][0]) > 1.5
        tx = s["a"] + s.get("cross", 0) * yy
        ty = s["b"] + s.get("cross", 0) * xx
        dgrade = (np.hypot(gx, gy) - np.hypot(tx, ty))[mask] * 100
        aspects = (np.rad2deg(np.arctan2(-gx, -gy) - np.arctan2(-tx, -ty)) + 180) % 360 - 180
        az = aspects[mask & (np.hypot(tx, ty) > 1e-6)]
    img = Image.new("RGB", (400, 320), "#edf0ed")
    draw = ImageDraw.Draw(img)
    w, h = s["size"]
    for (x, y, _), d in zip(mid, err, strict=True):
        x = 20 + x * 360 / w
        y = 285 - y * 255 / h
        color = (
            (190, 60, 35)
            if abs(d) > 0.10
            else ((229, 170, 70) if abs(d) > 0.001 else (63, 120, 101))
        )
        draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=color)
    draw.text((12, 4), s["id"] + " | triangle-centroid elevation error", fill="black")
    draw.text((12, 300), "Green <=1 mm   Amber <=10 cm   Red >10 cm", fill="black")
    img.save(out / (s["id"] + ".png"))
    return {
        "centroids": len(err),
        "elevation_rmse_m": float(np.sqrt(np.mean(err**2))),
        "elevation_p95_abs_m": float(q),
        "elevation_max_abs_m": float(np.max(np.abs(err))),
        "boundary_hausdorff_m": expected_boundary.hausdorff_distance(actual),
        "smooth_grade_rmse_percentage_points": float(np.sqrt(np.mean(dgrade**2))),
        "smooth_aspect_max_error_deg": float(np.max(np.abs(az))) if az.size else None,
        "parcel_area_m2": parcel.area,
        "triangles": len(tri),
        "inferred_or_missing_observations_are_not_survey_control": True,
    }


def run(out):
    out.mkdir(parents=True)
    spec = read(Path(__file__).with_name("sites.json"))
    results = []
    with TemporaryDirectory() as root:
        for s in spec["sites"]:
            try:
                lot, parcel, obstacles, hole = setup(Path(root) / s["id"], s)
            except ValueError as error:
                if not s.get("hole") or "missing in the source DEM" not in str(error):
                    raise
                results.append(
                    {
                        "site": s["id"],
                        "split": s["split"],
                        "acquisition": "refused_missing_ground",
                        "reason": str(error),
                        "geometry": None,
                        "briefs": {},
                    }
                )
                continue
            baseline = read(compile_scene(lot, lot.root / "baseline"))
            measure = metrics(lot, s, parcel, baseline, out)
            with rasterio.open(lot.work / "dem.tif") as dem:
                dem_grid = (dem.read(1), dem.transform, dem.nodata)
            rows = {}
            for brief in spec["briefs"]:
                row = choose(s, brief, parcel, obstacles, hole, dem_grid)
                rows[brief["id"]] = row
                if row["status"] == "candidate":
                    geom = box(*row["bounds"])
                    manifest, checks = compile_manual(
                        lot, geom, obstacles, row["level_m"], row["surface"], lot.root / brief["id"]
                    )
                    row["accepted_ground_digest_same"] = (
                        baseline["accepted_surface_sha256"] == manifest["accepted_surface_sha256"]
                    )
                    ob = next(o for o in manifest["objects"] if o["kind"] == "terrace")
                    g = read(lot.root / brief["id"] / ob["geometry"]["path"])
                    pts = np.array(g["vertices"])
                    org = manifest["origin"]
                    from shapely.geometry import MultiPoint

                    actual = MultiPoint(pts[:, :2] + [org["e"] - E, org["n"] - N]).convex_hull
                    row["as_built_boundary_hausdorff_m"] = float(
                        actual.boundary.hausdorff_distance(geom.boundary)
                    )
                    row["as_built_height_max_error_m"] = float(
                        np.max(np.abs(pts[:, 2] + org["h"] - row["level_m"]))
                    )
                    row["overlap_m2"] = sum(actual.intersection(o).area for o in obstacles)
                    row["outside_m2"] = actual.difference(parcel).area
            findings = {"site": s["id"], "split": s["split"], "geometry": measure, "briefs": rows}
            if s["id"] == "flat-family":
                outside = box(-2, 5, 2, 8)
                m, c = compile_manual(
                    lot, outside, obstacles, 1000.5, "patio", lot.root / "outside"
                )
                o = c["options"][0]
                findings["manual_boundary_negative_control"] = {
                    "outside_m2": outside.difference(parcel).area,
                    "compiled": any(obj["kind"] == "terrace" for obj in m["objects"]),
                    "reported_conflicts": o["conflicts"],
                    "check_keys": list(o),
                    "check_output": o,
                }
            results.append(findings)
    (out / "metrics.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
