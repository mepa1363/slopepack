"""Offline reconstruction from frozen licensed clips. All coordinates in metres."""

import json
import hashlib
import time
import struct
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from rasterio.windows import from_bounds
import shapely
from shapely.geometry import Polygon
from scipy import ndimage
from slopepack.design import Surface
from slopepack.geodesy import get_transformer, cgvd28_to_cgvd2013
from slopepack.packschema import Origin
from slopepack.scene_geometry import Mesh, surface_mesh
from slopepack.scene_glb import write_glb
from slopepack.steps.clip import bilinear_resample, NODATA

ROOT = Path(__file__).resolve().parents[1]


def read(p):
    return json.loads(p.read_text())


def save(p, v):
    p.write_text(json.dumps(v, indent=2, allow_nan=False) + "\n")


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def stats(values):
    a = np.asarray(values)
    a = a[np.isfinite(a)]
    return (
        {
            "n": int(a.size),
            "bias_m": float(a.mean()),
            "rmse_m": float(np.sqrt(np.mean(a * a))),
            "median_m": float(np.median(a)),
            "p95_absolute_m": float(np.percentile(abs(a), 95)),
        }
        if a.size
        else {"n": 0}
    )


def resample(path, tform, size):
    with rasterio.open(path) as ds:
        a = bilinear_resample(
            ds.read(1), ds.transform, ds.nodata, "EPSG:" + str(ds.crs.to_epsg()), tform, size
        )
    a[a == NODATA] = np.nan
    return a


def grid_obj(z, tform, origin, mask=None):
    valid = np.isfinite(z) if mask is None else np.isfinite(z) & mask
    if not np.any(valid[1:, 1:] & valid[:-1, :-1] & valid[1:, :-1] & valid[:-1, 1:]):
        return None
    return surface_mesh(Surface(z, valid.astype("uint8"), tform, None), origin)


def masked_records(objects):
    return [(i, g) for i, g in objects if g is not None]


def mask_for(rows, size, tform):
    return (
        geometry_mask([r["geometry"] for r in rows], size, tform, invert=True)
        if rows
        else np.zeros(size, dtype=bool)
    )


def city_z(z, x, y):
    good = np.isfinite(z)
    v = z.copy()
    xx, yy = get_transformer("EPSG:2955", "EPSG:3776").transform(x[good], y[good])
    v[good] = cgvd28_to_cgvd2013(xx, yy, z[good])
    return v


def building_mesh(f, origin, audit):
    # Work in the plane of each face so vertical walls retain area. Map constrained
    # 2D triangles back to original XYZ vertices, including deviations from planar.
    mesh = Mesh()
    triangles = []
    original_area = 0.0
    tess_area = 0.0
    for poly in f["polygons"]:
        rings = [np.array(r, dtype=float) for r in poly]
        points = np.vstack(rings)
        assert points.shape[1] == 3
        normal = np.linalg.svd(points - points.mean(0), full_matrices=False)[2][-1]
        dims = np.flatnonzero(np.arange(3) != np.argmax(np.abs(normal)))
        projected = Polygon(rings[0][:, dims], [r[:, dims] for r in rings[1:]])
        if projected.area < 1e-8:
            continue
        if not projected.is_valid:
            repaired = shapely.make_valid(projected)
            pieces = [
                g for g in shapely.get_parts(repaired) if g.geom_type in ("Polygon", "MultiPolygon")
            ]
            area_only = shapely.union_all(pieces)
            assert np.isclose(area_only.area, projected.area, rtol=1e-7, atol=1e-8)
            projected = area_only
            audit["zero_area_spur_repairs"] += 1
        xyz = {tuple(p[dims]): tuple(p) for p in points}
        original_area += projected.area
        for tri in shapely.constrained_delaunay_triangles(projected).geoms:
            tess_area += tri.area
            triangles.append([xyz[tuple(p)] for p in list(tri.exterior.coords)[:-1]])
    assert np.isclose(original_area, tess_area, rtol=1e-7)
    a = np.array(triangles)
    x, y, z = a.reshape(-1, 3).T
    ex, ny = get_transformer("EPSG:3776", "EPSG:2955").transform(x, y)
    h = cgvd28_to_cgvd2013(x, y, z)
    for face in np.stack([ex - origin.e, ny - origin.n, h - origin.h], axis=1).reshape(-1, 3, 3):
        mesh.add(map(tuple, face))
    return mesh.geometry(str(f["id"]))


PALETTE = {
    "ground": (0.74, 0.72, 0.58),
    "building": (0.65, 0.38, 0.24),
    "canopy": (0.24, 0.54, 0.32),
    "surface": (0.34, 0.53, 0.65),
}


def role(i):
    prefix = i.split("-")[0]
    return prefix if prefix in PALETTE else "surface"


def scene(path, parts, origin):
    parts = masked_records(parts)
    # Keep the compiler's binary geometry unmodified. Add display materials,
    # attribution and local grid origin to its glTF JSON layer.
    data = write_glb(parts)
    n = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20 : 20 + n])
    binary_chunk = data[20 + n :]
    doc["asset"]["copyright"] = (
        "Contains information licensed under the Open Government Licence – City of Calgary and the Open Government Licence – Canada."
    )
    doc["asset"]["extras"] = {
        "origin": origin.model_dump(),
        "axis_mapping": "X=east, Y=up, Z=-north",
        "evidence": "manifest.json",
        "colour": "diagnostic semantic material",
    }
    doc["materials"] = [
        {
            "name": k,
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": [*(c**2.2 for c in rgb), 1],
                "metallicFactor": 0,
                "roughnessFactor": 1,
            },
        }
        for k, rgb in PALETTE.items()
    ]
    for mesh, (i, _) in zip(doc["meshes"], parts, strict=True):
        mesh["primitives"][0]["material"] = list(PALETTE).index(role(i))
    header = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    path.write_bytes(
        struct.pack(
            "<4sIII4s", b"glTF", 2, 20 + len(header) + len(binary_chunk), len(header), b"JSON"
        )
        + header
        + binary_chunk
    )
    return {
        "file": path.name,
        "sha256": sha(path),
        "objects": {
            i: {"triangles": len(g.indices) // 3, "vertices": len(g.vertices)} for i, g in parts
        },
    }


def roof_elevations(buildings, x, y):
    # Uppermost real triangle at probe location. Vertical faces have zero plan area.
    out = np.full(x.shape, np.nan)
    for _, g in buildings:
        pts = np.array(g.vertices)
        for a, b, c in pts[np.array(g.indices).reshape(-1, 3)]:
            det = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(det) < 1e-8:
                continue
            s = ((x - a[0]) * (c[1] - a[1]) - (y - a[1]) * (c[0] - a[0])) / det
            t = ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) / det
            inside = (s >= 0) & (t >= 0) & (s + t <= 1)
            z = a[2] + s * (b[2] - a[2]) + t * (c[2] - a[2])
            out[inside] = np.fmax(out[inside], z[inside])
    return out


def render_board(site, panels, radius, zmax):
    fig = plt.figure(figsize=(12, 7.6), layout="constrained")
    for num, (label, parts) in enumerate(panels, 1):
        ax = fig.add_subplot(2, 3, num, projection="3d", proj_type="ortho")
        polygons = []
        colors = []
        for i, g in masked_records(parts):
            pts = np.array(g.vertices)
            faces = pts[np.array(g.indices).reshape(-1, 3)]
            up = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
            up /= np.maximum(np.linalg.norm(up, axis=1, keepdims=True), 1e-12)
            shade = 0.52 + 0.48 * np.abs(up @ np.array([-0.43, 0.3, 0.85]))
            rgb = np.array(PALETTE[role(i)])
            polygons.append(faces)
            colors.append(np.clip(rgb * shade[:, None], 0, 1))
        if polygons:
            ax.add_collection3d(
                Poly3DCollection(
                    np.concatenate(polygons),
                    facecolors=np.concatenate(colors),
                    linewidths=0,
                    antialiaseds=False,
                )
            )
        ax.set(xlim=(-radius, radius), ylim=(-radius, radius), zlim=(-1, zmax))
        ax.set_box_aspect((2 * radius, 2 * radius, zmax + 1))
        ax.view_init(33, -54)
        ax.set_axis_off()
        ax.set_title(label, fontsize=10)
    fig.suptitle(f"{site.title()} Park  |  same camera and metric scale", fontsize=16)
    fig.savefig(ROOT / "evidence" / f"{site}-views.png", dpi=150)
    plt.close(fig)


def run(site):
    start = time.perf_counter()
    inp = ROOT / "inputs" / site
    out = ROOT / "scenes" / site
    out.mkdir(parents=True, exist_ok=True)
    receipt = read(inp / "receipt.json")
    xmin, ymin, xmax, ymax = receipt["bbox_2955"]
    w = int(xmax - xmin)
    size = (w, w)
    t = from_origin(xmin, ymax, 1, 1)
    rows, cols = np.indices(size)
    x, y = t @ (cols + 0.5, rows + 0.5)
    with rasterio.open(inp / "dem.tif") as ds:
        terrain = ds.read(1, window=from_bounds(xmin, ymin, xmax, ymax, ds.transform)).astype(float)
        assert terrain.shape == size and (terrain != ds.nodata).all()
    with rasterio.open(inp / "dem_mask.tif") as ds:
        ground_status = ds.read(1, window=from_bounds(xmin, ymin, xmax, ymax, ds.transform))
    assert ground_status.shape == terrain.shape and np.isin(ground_status, [1, 2]).all()
    origin = Origin(
        e=(xmin + xmax) / 2,
        n=(ymin + ymax) / 2,
        h=float(np.floor(terrain.min())),
        method="Study centre and floored minimum terrain height",
    )
    dsm = resample(inp / "dsm-native.tif", t, size)
    dtm = resample(inp / "dtm-native.tif", t, size)
    assert np.max(abs(dtm - terrain)) < 0.001
    ndsm = dsm - dtm
    canopy_rows = read(inp / "canopy.json")
    roofs = mask_for(read(inp / "roofs.json"), size, t)
    crown = mask_for(canopy_rows, size, t)
    g = ("ground-hrdem", grid_obj(terrain, t, origin))
    surf = ("surface-dsm", grid_obj(dsm, t, origin))
    objects = ndsm > 2
    elevated = ("above-ground-unclassified", grid_obj(dsm, t, origin, objects))
    audit = {"zero_area_spur_repairs": 0}
    buildings = [
        ("building-city-" + str(f["id"]), building_mesh(f, origin, audit))
        for f in read(inp / "building-faces.json")
    ]
    model_top = roof_elevations(buildings, x - origin.e, y - origin.n) + origin.h
    occupied = np.isfinite(model_top)
    vegetation = []
    for rec in canopy_rows:
        m = mask_for([rec], size, t) & objects & ~(roofs | occupied)
        vegetation.append(
            ("canopy-city-" + str(rec["properties"]["objectid"]), grid_obj(dsm, t, origin, m))
        )
    vegetation = masked_records(vegetation)
    city_native = inp / "city2m-native.tif"
    ct = from_origin(xmin, ymax, 2, 2)
    cs = (w // 2, w // 2)
    cy, cx = np.indices(cs)
    xx, yy = ct @ (cx + 0.5, cy + 0.5)
    city = city_z(resample(city_native, ct, cs), xx, yy)
    municipal = ("ground-city2m", grid_obj(city, ct, origin))
    registered_city = city_z(resample(city_native, t, size), x, y)
    deltas = registered_city - terrain
    cloud = np.load(inp / "returns.npz")["xyz_class"]
    gx, gy, gz, code = cloud.T
    # Unfilled 25 cm bins, minimum of supplier-classified ground only. Retain
    # full returns separately; minimum can be biased low and is not field truth.
    cw = w * 4
    ct25 = from_origin(xmin, ymax, 0.25, 0.25)
    cc = np.floor((gx - xmin) * 4).astype(int)
    rr = np.floor((ymax - gy) * 4).astype(int)
    good = (code == 2) & (cc >= 0) & (rr >= 0) & (cc < cw) & (rr < cw)
    cloud_ground = np.full((cw, cw), np.inf)
    np.minimum.at(cloud_ground, (rr[good], cc[good]), gz[good])
    cloud_ground[~np.isfinite(cloud_ground)] = np.nan
    cloudmesh = ("ground-class2-25cm", grid_obj(cloud_ground, ct25, origin))
    pts = cloud[:, :3] - [origin.e, origin.n, origin.h]
    ply = np.zeros(
        len(pts), dtype=[("x", "<f8"), ("y", "<f8"), ("z", "<f8"), ("classification", "u1")]
    )
    ply["x"], ply["y"], ply["z"] = pts.T
    ply["classification"] = code
    hdr = f"ply\nformat binary_little_endian 1.0\ncomment local ENU metres\nelement vertex {len(ply)}\nproperty double x\nproperty double y\nproperty double z\nproperty uchar classification\nend_header\n"
    (out / "returns.ply").write_bytes(hdr.encode() + ply.tobytes())
    scenes = {
        "01-terrain": [g],
        "02-city-2m": [municipal],
        "03-paired-surfaces": [g, surf],
        "04-above-ground": [g, elevated],
        "05-buildings": [g, *buildings],
        "06-canopy": [g, *vegetation],
        "07-return-ground": [cloudmesh],
        "09-semantic": [g, *buildings, *vegetation],
    }
    exported = {
        k: scene(out / (k + ".glb"), v, origin) for k, v in scenes.items() if masked_records(v)
    }

    def iou(a, b):
        union = (a | b).sum()
        return float((a & b).sum() / union) if union else None

    data = {
        "site": site,
        "origin": origin.model_dump(),
        "units": "metres",
        "axis_mapping_glb": "X=east, Y=up, Z=-north",
        "engine_ground_relief_m": float(np.ptp(terrain)),
        "dtm_native_to_production_max_m": float(np.max(abs(dtm - terrain))),
        "grid_cells": w * w,
        "paired_valid_cells": int(np.isfinite(ndsm).sum()),
        "negative_ndsm_cells": int((ndsm < 0).sum()),
        "min_ndsm_m": float(np.nanmin(ndsm)),
        "max_ndsm_m": float(np.nanmax(ndsm)),
        "above_2m_centres": int(objects.sum()),
        "elevated_components_4_connected": int(ndimage.label(objects)[1]),
        "city_minus_hrdem_m": stats(deltas),
        "dsm_minus_city_roof_m": stats((dsm - model_top)[ndimage.binary_erosion(occupied)]),
        "triangulation": audit,
        "semantic_ground_geometry_sha256": hashlib.sha256(
            g[1].model_dump_json().encode()
        ).hexdigest(),
        "roof_or_canopy_vs_elevated_iou": iou(roofs | crown, objects),
        "gdb_plan_vs_das_roof_iou": iou(occupied, roofs),
        "canopy_roof_conflict_cells": int((crown & (roofs | occupied)).sum()),
        "provider_canopy_features": len(canopy_rows),
        "canopy_envelopes_with_faces": len(vegetation),
        "inventory_points": len(read(inp / "trees.json")),
        "observed_city_buildings": len(buildings),
        "class_counts": dict(Counter(str(int(c)) for c in code)),
        "returns": len(cloud),
        "returns_per_m2": len(cloud) / (w * w),
        "ground_25cm_populated_fraction": float(np.isfinite(cloud_ground).mean()),
        "withheld_residential_accuracy": None,
        "full_scene_exports": exported,
    }
    if (inp / "federal-roofs.json").exists():
        federal = mask_for(read(inp / "federal-roofs.json"), size, t)
        data.update(
            federal_roof_features=len(read(inp / "federal-roofs.json")),
            federal_vs_city_das_iou=iou(federal, roofs),
        )
    np.savez_compressed(
        out / "aligned.npz",
        terrain=terrain,
        ground_status=ground_status,
        dsm=dsm,
        ndsm=ndsm,
        city_minus_hrdem=deltas,
        canopy=crown,
        roof=roofs,
        city_rooftop=model_top,
        ground_return_bin_025=cloud_ground,
    )
    lineage = {
        "ground-hrdem": {
            "status": "source-classified per cell",
            "asset": "aligned.npz:ground_status",
            "classes": {"1": "provider ground", "2": "inferred under roof buffer"},
            "inferred_cells": int((ground_status == 2).sum()),
            "source": "../../inputs/" + site + "/dem.tif.provenance.json",
            "vertical_uncertainty": "See assumed per-class sigma in source sidecar",
            "field_verified": False,
        }
    }
    for record in read(inp / "building-faces.json"):
        lineage["building-city-" + str(record["id"])] = {
            "source": "Open Calgary cchr-krqg multipatch GDB",
            "source_id": record["id"],
            "source_date_field": record["date_field"],
            "status": "inferred roof planes and projected walls",
            "original_z": "CGVD28",
            "published_z": "CGVD2013",
            "absolute_accuracy_m": None,
            "openings": "unknown",
        }
    for rec in canopy_rows:
        object_id = "canopy-city-" + str(rec["properties"]["objectid"])
        if object_id in dict(vegetation):
            lineage[object_id] = {
                "source": "Open Calgary mn2n-4z98 (2022) and NRCan " + receipt["stac"]["id"],
                "status": "inferred envelope",
                "method": "all four cell centres in one canopy polygon, height >2 m, outside building masks",
                "retention": "visible top only",
                "tree_identity": "unknown",
                "absolute_accuracy_m": None,
            }
    data["semantic_lineage"] = lineage
    data["offline_geometry_and_export_s"] = time.perf_counter() - start
    save(out / "manifest.json", data)
    panels = [
        ("Federal terrain", [g]),
        ("Municipal 2 m terrain", [municipal]),
        ("First visible surface", [surf]),
        ("Municipal building faces", [g, *buildings]),
        ("Canopy-supported envelope", [g, *vegetation]),
        ("Combined semantic scene", scenes["09-semantic"]),
    ]
    render_board(site, panels, w / 2, max(4, float(np.nanmax(dsm) - origin.h)))
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout="constrained")
    for ax, a, title, unit, cmap in zip(
        axes,
        [ndsm, deltas, cloud_ground],
        ["DSM minus terrain", "City minus federal ground", "Class 2 returns in 25 cm cells"],
        ["m", "m", "CGVD2013 m"],
        ["viridis", "coolwarm", "terrain"],
    ):
        im = ax.imshow(a, extent=(0, w, 0, w), cmap=cmap, interpolation="nearest")
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("east (m)")
        fig.colorbar(im, ax=ax, shrink=0.7, label=unit)
    fig.suptitle(site.title() + " Park  |  north up, white cells have no data")
    fig.savefig(ROOT / "evidence" / f"{site}-differences.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    for name in ["riley", "nose"]:
        run(name)
