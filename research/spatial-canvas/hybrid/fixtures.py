"""Frozen appearance samples, simulated registration, and classified public returns."""

import datetime
import hashlib
import io
import json
from pathlib import Path

import laspy
import numpy as np
import rasterio
from pyproj import CRS
from scipy.ndimage import map_coordinates
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parent
FUSION = ROOT.parents[1] / "calgary-fusion"


def jsonfile(rel, value):
    (ROOT / rel).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def residuals(d):
    d = d[np.isfinite(d)]
    if not len(d):
        return {"n": 0}
    return dict(
        n=len(d),
        mean_signed_m=float(d.mean()),
        rmse_m=float(np.sqrt((d**2).mean())),
        median_signed_m=float(np.median(d)),
        p95_abs_m=float(np.percentile(abs(d), 95)),
    )


def synthetic():
    # Fit metric similarity from five simulated 3-D landmarks. Reserve three others.
    targets = np.array(
        [
            [-12, -10, -1.44],
            [12, -10, 1.44],
            [-12, 10, -1.44],
            [-4, 3, 4],
            [0, 0, 0],
            [-10, 9, 4],
            [9, 7, 1.08],
            [8, -8, 0.96],
        ]
    )
    truth_r = Rotation.from_euler("zyx", [19, -6, 4], degrees=True).as_matrix()
    translation = np.array([2, -3, 1])
    scale = 1.31
    sources = np.round(((targets - translation) @ truth_r) / scale, 3)
    src, tgt = sources[:5], targets[:5]
    a, b = src - src.mean(axis=0), tgt - tgt.mean(axis=0)
    u, s, v = np.linalg.svd(b.T @ a)
    sign = np.sign(np.linalg.det(u @ v))
    r = u @ np.diag([1, 1, sign]) @ v
    k = np.sum(s * np.array([1, 1, sign])) / np.sum(a * a)
    t = tgt.mean(axis=0) - k * r @ src.mean(axis=0)
    registered = k * sources @ r.T + t
    hard = np.linalg.norm(registered[5:] - targets[5:], axis=1)
    failed = np.linalg.norm(registered[5:] + np.array([0.45, 0, 0]) - targets[5:], axis=1)
    matrix = np.eye(4)
    matrix[:3, :3] = k * r
    matrix[:3, 3] = t
    jsonfile(
        "assets/registration.json",
        dict(
            source_units="arbitrary synthetic scanner",
            target="metric ENU",
            source_controls=sources.tolist(),
            target_controls=targets.tolist(),
            fit_indices=list(range(5)),
            test_indices=[5, 6, 7],
            matrix=matrix.tolist(),
            scale=k,
            withheld_residuals_m=hard.tolist(),
            shifted_withheld_residuals_m=failed.tolist(),
            admissible_max_m=0.01,
        ),
    )
    assert hard.max() < 0.01 and failed.min() > 0.4
    # Explicit point source for the editor. Ground and roofs use separate comparison surfaces.
    y, x = np.mgrid[-10:10.1:0.5, -12:12.1:0.5]
    x, y = x.ravel(), y.ravel()
    roof = (x >= -10) & (x <= -4) & (y >= 3) & (y <= 9)
    rows = np.c_[x, y, np.where(roof, 4, 0.12 * x), np.where(roof, 6, 2)]
    # Store shifted samples in LAS with a large projected origin and millimetre
    # quantization. Recompute the expected surface from decoded positions and class.
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [0.001] * 3
    origin = np.array([701526.0, 5666834.0, 1225.0])
    header.offsets = origin
    generated = laspy.LasData(header)
    generated.x, generated.y, generated.z = (rows[:, :3] + origin + [0, 0, 0.25]).T
    generated.classification = rows[:, 3].astype("uint8")
    stream = io.BytesIO()
    generated.write(stream)
    stream.seek(0)
    loaded = laspy.read(stream)
    east = np.asarray(loaded.x) - origin[0]
    elevation = np.asarray(loaded.z) - origin[2]
    observed = {}
    for cls in (2, 6):
        mask = loaded.classification == cls
        expected = 0.12 * east[mask] if cls == 2 else np.full(mask.sum(), 4.0)
        observed[str(cls)] = residuals(elevation[mask] - expected)
        assert abs(observed[str(cls)]["mean_signed_m"] - 0.25) < 1e-6
    jsonfile(
        "evidence/synthetic-points.json",
        dict(
            source="LAS 1.4 decoded half-metre grid with shifted Z and a projected origin.",
            expected_vertical_offset_m=0.25,
            observed=observed,
        ),
    )
    # Packed geometry for browser. Changing slope displaces only the generated ground.
    binary = np.asarray(rows, dtype="<f4")
    (ROOT / "assets/site-points.bin").write_bytes(binary.tobytes())


def read_ground(path, xyz):
    with rasterio.open(path) as ds:
        assert ds.crs.to_epsg() == 2955
        col, row = ~ds.transform * (xyz[:, 0], xyz[:, 1])
        arr = ds.read(1, masked=True).astype(float).filled(np.nan)
        return map_coordinates(arr, [row - 0.5, col - 0.5], order=1, mode="constant", cval=np.nan)


def real_points():
    report = {}
    for site in ["nose", "riley"]:
        folder = FUSION / "inputs" / site
        xyz = np.load(folder / "returns.npz")["xyz_class"]
        attrs = np.load(folder / "return-attributes.npz")
        receipt = json.loads((folder / "receipt.json").read_text())
        crs = CRS.from_wkt(receipt["copc_crs"])
        assert [c.to_json_dict()["id"]["code"] for c in crs.sub_crs_list] == [2955, 6647]
        bbox = receipt["bbox_2955"]
        area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
        eligible = ~attrs["withheld"] & ~attrs["overlap"]
        class2 = (xyz[:, 3] == 2) & eligible
        ground = read_ground(folder / "dem.tif", xyz)
        data = {
            "bbox_2955": bbox,
            "tile_dates": receipt["copc_tiles"],
            "source_count": len(xyz),
            "eligible_count": int(eligible.sum()),
            "ground_returns_per_m2": float(class2.sum() / area),
            "classified_counts": {
                str(int(c)): int((xyz[:, 3] == c).sum()) for c in np.unique(xyz[:, 3])
            },
            "ground_minus_dtm": residuals((xyz[:, 2] - ground)[class2]),
        }
        with rasterio.open(folder / "dsm-native.tif") as ds:
            from pyproj import Transformer

            transformer = Transformer.from_crs(2955, ds.crs, always_xy=True)
            east, north = transformer.transform(xyz[:, 0], xyz[:, 1])
            col, row = ~ds.transform * (east, north)
            surface = map_coordinates(
                ds.read(1, masked=True).astype(float).filled(np.nan),
                [row - 0.5, col - 0.5],
                order=1,
                mode="constant",
                cval=np.nan,
            )
        # First return on confidently classified elevated surfaces only. Understory is incomparable.
        for cls in [5, 6]:
            keep = (xyz[:, 3] == cls) & eligible & (attrs["return_number"] == 1)
            data[f"class{cls}_first_minus_dsm"] = residuals((xyz[:, 2] - surface)[keep])
        from shapely import contains_xy
        from shapely.geometry import shape
        from shapely.ops import unary_union

        roofs = unary_union(
            [shape(f["geometry"]) for f in json.loads((folder / "roofs.json").read_text())]
        ).buffer(-1)
        keep = (
            eligible & (xyz[:, 3] == 1) & (attrs["return_number"] == 1) & (xyz[:, 2] - ground > 2)
        )
        inside = contains_xy(roofs, xyz[:, 0], xyz[:, 1])
        data["unclassified_first_1m_inside_dated_roof_minus_dsm"] = residuals(
            (xyz[:, 2] - surface)[keep & inside]
        )
        # Return-based section through AOI along E at mid-north, 1 m bin.
        mid = (bbox[1] + bbox[3]) / 2
        profile = []
        for east in np.arange(bbox[0], bbox[2], 1):
            selected = (
                (abs(xyz[:, 1] - mid) <= 0.5)
                & (xyz[:, 0] >= east)
                & (xyz[:, 0] < east + 1)
                & class2
            )
            profile.append(float(np.median(xyz[selected, 2])) if selected.any() else None)
        data["ground_section_median_z_m"] = profile
        data["ground_section_populated_fraction"] = sum(v is not None for v in profile) / len(
            profile
        )
        report[site] = data
        if site == "nose":
            header = laspy.LasHeader(point_format=6, version="1.4")
            # LAS 1.4 includes explicit compound WKT with CGVD2013.
            header.creation_date = datetime.date(2026, 11, 28)
            header.scales = [0.001] * 3
            header.offsets = xyz[:, :3].min(axis=0)
            header.add_crs(crs)
            las = laspy.LasData(header)
            stride = 4
            take = np.flatnonzero(eligible)[::stride]
            las.x, las.y, las.z = xyz[take, :3].T
            las.classification = xyz[take, 3].astype("uint8")
            las.intensity = attrs["intensity"][take]
            las.return_number = attrs["return_number"][take]
            las.number_of_returns = attrs["number_of_returns"][take]
            las.write(ROOT / "public/nose-native.las")
            # The OpenGeos reader did not parse this compound CRS. Make a display-only
            # derivative: longitude/latitude with unchanged CGVD2013 orthometric z.
            from pyproj import Transformer

            geo = Transformer.from_crs(2955, 4326, always_xy=True)
            lng, lat = geo.transform(xyz[take, 0], xyz[take, 1])
            disp_header = laspy.LasHeader(point_format=6, version="1.4")
            disp_header.creation_date = datetime.date(2026, 11, 28)
            disp_header.scales = [1e-9, 1e-9, 0.001]
            disp_header.offsets = [np.mean(lng), np.mean(lat), 0]
            disp_header.add_crs(CRS.from_epsg(4326))
            disp = laspy.LasData(disp_header)
            disp.x, disp.y, disp.z = lng, lat, xyz[take, 2]
            for field in ["classification", "intensity", "number_of_returns", "return_number"]:
                setattr(disp, field, getattr(las, field))
            disp.write(ROOT / "public/nose.las")
            data["viewer_points"] = len(take)
            data["viewer_sha256"] = hashlib.sha256(
                (ROOT / "public/nose.las").read_bytes()
            ).hexdigest()
            data["viewer_crs"] = "EPSG:4326 (XY), CGVD2013 orthometric metres (unchanged Z)"
    jsonfile("evidence/point-residuals.json", report)


if __name__ == "__main__":
    synthetic()
    real_points()
