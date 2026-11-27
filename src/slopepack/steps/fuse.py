"""Register a declared metric scan and merge confirmed bare-ground returns."""

import json
import math
from pathlib import Path
from typing import Literal

import numpy as np
import rasterio
from affine import Affine
from pydantic import BaseModel, ConfigDict, Field
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from scipy.ndimage import distance_transform_edt
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from slopepack.geodesy import (
    WGS84,
    WORKING_CRS,
    WORKING_VDATUM,
    get_transformer,
    require_single_datum,
)
from slopepack.project import Lock, LotPaths, atomic_write, fingerprint, hash_files
from slopepack.provenance import (
    RasterProvenance,
    Status,
    read_raster_sidecar,
    sidecar_path,
    write_raster_sidecar,
)
from slopepack.qa_calibration import content_sha256, evidence_path, read_evidence
from slopepack.raster import NODATA, write_raster
from slopepack.scan_fit import (
    MAX_RMS_M,
    Fit,
    ManualSeed,
    Pose,
    fit_rigid,
    metric_z_up,
    open3d_backend,
    search_headings,
)
from slopepack.steps.clip import bilinear_resample
from slopepack.steps.qa import qa

CELL_M = 0.1
FEATHER_M = 1.0
FUSE_VERSION = 1
FUSED_FILES = (
    "dem_fused.tif",
    "dem_fused_source.tif",
    "dem_fused.tif.provenance.json",
    "dem_fused_status.tif",
    "dem_fused_status.provenance.json",
)
BASE_FILES = ("dem.tif", "dem_mask.tif", "dem.tif.provenance.json", "site.json")


def surface_inputs(lot: LotPaths, fused: bool) -> tuple[Path, Path, Path]:
    if not fused:
        return tuple(lot.work / name for name in BASE_FILES[:3])
    fit_path = lot.work / "scan_fit.json"
    lock = Lock(lot.lock)
    if not fit_path.is_file() or "fuse" not in lock.steps:
        raise ValueError("no accepted fused surface. Run slopepack fuse first.")
    files = [fit_path, *(lot.work / name for name in FUSED_FILES)]
    expected = lock.steps["fuse"]["inputs"]
    if lock.is_stale("fuse", expected, files):
        raise ValueError("the fused surface is unresolved or stale. Rerun slopepack fuse.")
    report = json.loads(fit_path.read_text())
    recorded = [Path(name) for name in report["inputs"]]
    if not all(p.is_file() for p in recorded):
        raise ValueError("the fused surface is unresolved or stale. Rerun slopepack fuse.")
    params = {**report["parameters_for_cache"], "version": FUSE_VERSION}
    inputs = fingerprint(recorded, params, lot.root)
    if (
        report["status"] != "pass"
        or inputs != expected
        or report["base_sha256"] != hash_files([lot.work / name for name in BASE_FILES], lot.root)
    ):
        raise ValueError("the fused surface is unresolved or stale. Rerun slopepack fuse.")
    return tuple(lot.work / FUSED_FILES[i] for i in (0, 3, 4))


class HardGround(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    crs: Literal["EPSG:2955"]
    source: str
    acquired: str = Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")
    status: Literal["measured", "user-confirmed"]
    polygons: list[dict]


class WallPlane(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    crs: Literal["EPSG:2955"]
    vertical_datum: Literal["CGVD2013"]
    start: tuple[float, float]
    end: tuple[float, float]
    bottom_m: float
    top_m: float
    sigma_h_m: float = Field(gt=0)
    source: str
    acquired: str = Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")
    status: Literal["measured", "user-confirmed"]

    def points_and_normals(self, spacing: float) -> tuple[np.ndarray, np.ndarray]:
        start, end = np.array(self.start), np.array(self.end)
        v = end - start
        length = float(np.linalg.norm(v))
        height = self.top_m - self.bottom_m
        if min(length, height) <= 0:
            raise ValueError("a confirmed wall plane needs positive length and height")
        along, heights = np.meshgrid(
            np.linspace(0, 1, math.ceil(length / spacing) + 1),
            np.linspace(self.bottom_m, self.top_m, math.ceil(height / spacing) + 1),
        )
        xy = start + along.ravel()[:, None] * v
        points = np.column_stack((xy, heights.ravel()))
        normal = np.array((-v[1], v[0], 0)) / length
        return points, np.broadcast_to(normal, points.shape)


class ScanInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    units: Literal["m"]
    gravity_aligned: Literal[True]
    up_axis: Literal["Y", "Z"]
    source: str = Field(min_length=1)
    acquired: str = Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")
    sigma_v_m: float = Field(gt=0)
    sigma_h_m: float = Field(gt=0)
    ground_only: bool
    hard_ground: HardGround | None = None
    wall_planes: list[WallPlane] = Field(default_factory=list)


def read_scan(path: Path, axis: Literal["Y", "Z"]) -> np.ndarray:
    o3d = open3d_backend()
    if path.suffix.lower() in {".ply", ".pcd", ".xyz", ".xyzn", ".xyzrgb"}:
        data = o3d.io.read_point_cloud(
            str(path), remove_nan_points=True, remove_infinite_points=True
        ).points
    elif path.suffix.lower() in {".obj", ".glb", ".stl"}:
        data = o3d.io.read_triangle_mesh(str(path)).vertices
    else:
        raise ValueError("scan format must be a local PLY, PCD, XYZ, OBJ, STL, or GLB")
    points = metric_z_up(np.asarray(data), axis)
    if not len(points) or not np.isfinite(points).all():
        raise ValueError("scan contains no usable finite metric points")
    return points


def _controls(
    dem: np.ndarray, mask: np.ndarray, transform: Affine, info: ScanInfo
) -> tuple[np.ndarray, np.ndarray]:
    points, normals = [], []
    if info.hard_ground:
        polygons = [shape(p) for p in info.hard_ground.polygons]
        if not polygons or any(
            not p.is_valid
            or p.is_empty
            or p.has_z
            or p.geom_type not in {"Polygon", "MultiPolygon"}
            for p in polygons
        ):
            raise ValueError("hard ground controls require valid 2D polygons in EPSG:2955")
        inside = geometry_mask(polygons, dem.shape, transform, invert=True)
        base = np.where(mask == 1, dem, np.nan)
        north_down, east = np.gradient(base, transform.a)
        r, c = np.nonzero(inside & np.isfinite(east) & np.isfinite(north_down) & (mask == 1))
        x, y = transform @ (c + 0.5, r + 0.5)
        points.append(np.column_stack((x, y, dem[r, c])))
        normals.append(np.column_stack((-east[r, c], north_down[r, c], np.ones(len(r)))))
    for wall in info.wall_planes:
        p, n = wall.points_and_normals(max(CELL_M, transform.a / 2))
        points.append(p)
        normals.append(n)
    empty = np.empty((0, 3))
    return (np.concatenate(points), np.concatenate(normals)) if points else (empty, empty)


def merge_ground(
    dem: np.ndarray, status: np.ndarray, transform: Affine, crs: str, ground: np.ndarray
) -> tuple[np.ndarray, np.ndarray, Affine]:
    """Cell minima with an inward feather. Source codes: 1 DEM, 2 inferred, 3 scan, 4 blend."""
    rows, cols = dem.shape
    cell = transform.a
    dims = (math.ceil(rows * cell / CELL_M), math.ceil(cols * cell / CELL_M))
    grid = from_origin(transform.c, transform.f, CELL_M, CELL_M)
    padded = transform @ Affine.translation(-1, -1)
    base = bilinear_resample(
        np.pad(np.where(status > 0, dem, NODATA), 1, mode="edge"),
        padded,
        NODATA,
        crs,
        grid,
        dims,
    )
    underlying = bilinear_resample(
        np.pad(status.astype("float64"), 1, mode="edge"),
        padded,
        0,
        crs,
        grid,
        dims,
    )
    valid = (base != NODATA) & (underlying > 0)
    sources = np.where(valid, np.where(underlying == 1, 1, 2), 0).astype("uint8")
    base[~valid] = NODATA
    east, north = (~grid) @ (ground[:, 0], ground[:, 1])
    c, r = np.floor(east).astype("int64"), np.floor(north).astype("int64")
    within = (c >= 0) & (c < dims[1]) & (r >= 0) & (r < dims[0])
    c, r, z = c[within], r[within], ground[within, 2]
    bare = sources[r, c] == 1
    minima = np.full(dims, np.inf)
    np.minimum.at(minima, (r[bare], c[bare]), z[bare])
    observed = np.isfinite(minima)
    distance = distance_transform_edt(np.pad(observed, 1), sampling=CELL_M)[1:-1, 1:-1]
    weights = np.minimum(distance[observed] / FEATHER_M, 1)
    base[observed] = base[observed] * (1 - weights) + minima[observed] * weights
    sources[observed] = np.where(weights >= 1, 3, 4)
    return base, sources, grid


def _publish_surface(
    lot: LotPaths,
    base: RasterProvenance,
    fused: np.ndarray,
    source_mask: np.ndarray,
    transform: Affine,
    info: ScanInfo,
    fit_rms: float,
) -> None:
    dem = lot.work / FUSED_FILES[0]
    source = lot.work / FUSED_FILES[1]
    status = lot.work / FUSED_FILES[3]
    measured = base.cells["measured"]
    inferred = base.cells["inferred"]
    wall_h = max((wall.sigma_h_m for wall in info.wall_planes), default=0)
    target_h = measured.sigma_h_m if info.hard_ground else 0.0
    scan_h = (
        None if target_h is None else math.hypot(info.sigma_h_m, max(target_h, wall_h), fit_rms)
    )
    scan_sigma = math.sqrt(measured.sigma_v_m**2 + info.sigma_v_m**2 + fit_rms**2 + wall_h**2)
    scan = measured.model_copy(
        update={
            "source": info.source,
            "project": None,
            "acquired": info.acquired,
            "method": "minimum bare-ground return in occupied 0.1 m cell after four-parameter fit",
            "sigma_v_m": scan_sigma,
            "sigma_h_m": scan_h,
            "sigma_from": "assumed",
            "sigma_random_m": None,
        }
    )
    blend = scan.model_copy(
        update={
            "source": f"{measured.source} and {scan.source}",
            "method": "one-metre inward feather of aligned scan and interpolated DEM",
            "status": Status.inferred,
            "sigma_h_m": max(measured.sigma_h_m, scan_h)
            if measured.sigma_h_m is not None and scan_h is not None
            else None,
        }
    )
    detailed = RasterProvenance(
        cells={
            "measured": measured,
            "inferred": base.cells["inferred"],
            "scan_measured": scan,
            "feathered": blend,
        },
        mask_file=source.name,
        mask_values={
            "outside": 0,
            "measured": 1,
            "inferred": 2,
            "scan_measured": 3,
            "feathered": 4,
        },
    )
    # Existing checks and viewer use two quality classes. Use conservative sigma envelopes
    # and retain a separate detailed source mask and its provenance for QA.
    fallback = RasterProvenance(
        cells={
            "measured": scan.model_copy(
                update={
                    "source": blend.source,
                    "method": "conservative envelope for DEM and scan measured classes",
                    "sigma_h_m": blend.sigma_h_m,
                }
            ),
            "inferred": blend.model_copy(
                update={
                    "sigma_v_m": max(blend.sigma_v_m, base.cells["inferred"].sigma_v_m),
                    "method": "conservative envelope for interpolation and feathered cells",
                    "sigma_h_m": max(inferred.sigma_h_m, blend.sigma_h_m)
                    if inferred.sigma_h_m is not None and blend.sigma_h_m is not None
                    else None,
                }
            ),
        },
        mask_file=status.name,
        mask_values={"outside": 0, "measured": 1, "inferred": 2},
    )
    write_raster(dem, fused, transform, "float32", NODATA)
    write_raster(source, source_mask, transform, "uint8", None)
    write_raster(status, np.choose(source_mask, [0, 1, 2, 1, 2]), transform, "uint8", None)
    write_raster_sidecar(dem, detailed)
    atomic_write(lot.work / FUSED_FILES[4], fallback.model_dump_json(indent=2))


def _placement(
    parcel: BaseGeometry,
    target: np.ndarray,
    scan: np.ndarray,
    gps: str | None,
) -> Pose:
    if gps is None:
        x, y = parcel.centroid.x, parcel.centroid.y
    else:
        lat, lon = (float(value) for value in gps.split(","))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("--gps must be WGS 84 latitude,longitude")
        x, y = get_transformer(WGS84, WORKING_CRS).transform(lon, lat, errcheck=True)
    return Pose(x=x, y=y, z=np.median(target[:, 2]) - np.median(scan[:, 2]), heading_deg=0)


def fuse(
    lot: LotPaths,
    scan_path: Path,
    metadata_path: Path,
    *,
    initial: Path | None = None,
    gps: str | None = None,
    ground_path: Path | None = None,
    checkpoints: Path | None = None,
) -> dict:
    dem = lot.work / "dem.tif"
    mask_path = lot.work / "dem_mask.tif"
    site = lot.work / "site.json"
    report_path = lot.work / "scan_fit.json"
    produced = [lot.work / n for n in FUSED_FILES]
    base = read_raster_sidecar(dem)
    roles = {
        "scan": scan_path,
        "metadata": metadata_path,
        "initial": initial,
        "ground": ground_path,
        "checkpoints": checkpoints,
    }
    params = {
        "version": FUSE_VERSION,
        "gps": gps,
        **{role: str(path.resolve()) if path is not None else None for role, path in roles.items()},
    }
    paths = [dem, mask_path, sidecar_path(dem), site]
    paths.extend(p for p in roles.values() if p is not None)
    if checkpoints:
        paths.extend({evidence_path(lot.work, digest) for digest in base.qa_reports.values()})
    paths = sorted({p.resolve() for p in paths})
    fp = fingerprint(paths, params, lot.root)
    lock = Lock(lot.lock)
    if report_path.exists():
        previous = json.loads(report_path.read_text())
        outputs = [report_path, *produced] if previous["status"] == "pass" else [report_path]
        if not lock.is_stale("fuse", fp, outputs):
            return previous
    lock.invalidate("fuse")
    for path in [report_path, *produced]:
        path.unlink(missing_ok=True)
    info = ScanInfo.model_validate_json(metadata_path.read_text())
    if not info.ground_only and ground_path is None:
        raise ValueError("a scan with non-ground features requires a confirmed --ground-scan file")
    raw = read_scan(scan_path, info.up_axis)
    ground = read_scan(ground_path, info.up_axis) if ground_path else raw
    scan_sha = content_sha256(scan_path)
    seed = ManualSeed.model_validate_json(initial.read_text()) if initial else None
    if seed:
        if seed.scan_sha256 != scan_sha:
            raise ValueError("the manual alignment belongs to a different scan")
        if seed.input_up_axis is not None and seed.input_up_axis != info.up_axis:
            raise ValueError("the manual alignment input up-axis differs from the scan metadata")
    with rasterio.open(dem) as raster, rasterio.open(mask_path) as mask:
        if (
            raster.crs is None
            or raster.crs.to_string() != WORKING_CRS
            or (
                raster.crs,
                raster.transform,
                raster.shape,
            )
            != (mask.crs, mask.transform, mask.shape)
        ):
            raise ValueError("base DEM and mask must share their EPSG:2955 raster grid")
        if (
            raster.scales != (1.0,)
            or raster.offsets != (0.0,)
            or raster.units[0] not in (None, "m")
        ):
            raise ValueError("base DEM must store unscaled metre elevations")
        tag = raster.tags().get("VERTICAL_DATUM")
        z, status, transform = raster.read(1), mask.read(1), raster.transform
    if transform.b or transform.d or transform.a <= 0 or transform.e != -transform.a:
        raise ValueError("scan fusion needs a north-up square base DEM grid")
    require_single_datum([*(p.vdatum for p in base.cells.values()), *([tag] if tag else [])])
    if not np.any(status == 1) or not np.isfinite(z[status > 0]).all():
        raise ValueError("base DEM has no finite measured ground")
    parcel = shape(json.loads(site.read_text())["parcel"]["geometry"])
    target, normals = _controls(z, status, transform, info)
    origin = np.array((parcel.centroid.x, parcel.centroid.y, np.median(z[status == 1])))
    if not len(target):
        fit = Fit("unknown", None, "no confirmed hard ground or physical wall planes", None, 0)
    else:
        rough = seed.parameters if seed else _placement(parcel, target, raw, gps)
        relative = Pose(
            x=rough.x - origin[0],
            y=rough.y - origin[1],
            z=rough.z - origin[2],
            heading_deg=rough.heading_deg,
        )
        algorithm = fit_rigid if initial else search_headings
        fit = algorithm(
            raw,
            target - origin,
            normals,
            relative,
            max_distance_m=max(0.35, 1.5 * transform.a),
            huber_m=max(0.03, math.hypot(base.cells["measured"].sigma_v_m, info.sigma_v_m)),
        )
    world = None
    qa_report = None
    if fit.pose is not None:
        world = Pose(
            x=fit.pose.x + origin[0],
            y=fit.pose.y + origin[1],
            z=fit.pose.z + origin[2],
            heading_deg=fit.pose.heading_deg,
        )
        fused, sources, grid = merge_ground(
            z, status, transform, WORKING_CRS, world.forward(ground)
        )
        if not np.any(sources == 3):
            fit = Fit(
                "unknown",
                None,
                "ground coverage has no supported interior scan cells",
                fit.rms_m,
                fit.inliers,
            )
        else:
            success = False
            try:
                _publish_surface(lot, base, fused, sources, grid, info, fit.rms_m)
                if checkpoints:
                    qa_report = qa(lot, checkpoints, target=produced[0])
                    scan = qa_report["classes"]["scan_measured"]
                    held_out = qa_report["kind"] == "absolute_checkpoints"
                    positions = {
                        (round(s["x"], 6), round(s["y"], 6))
                        for s in qa_report.get("samples", [])
                        if s["class"] == "scan_measured"
                    }
                    for digest in base.qa_reports.values():
                        prior = read_evidence(lot.work, digest)
                        used = {(round(s["x"], 6), round(s["y"], 6)) for s in prior["samples"]}
                        held_out &= not bool(used & positions)
                    if not held_out or scan["n"] < 5 or scan["p95_abs_m"] > MAX_RMS_M:
                        fit = Fit(
                            "unknown",
                            None,
                            "independent checkpoints cannot establish 0.10 m agreement",
                            fit.rms_m,
                            fit.inliers,
                        )
                success = fit.status == "pass"
            finally:
                if not success:
                    for path in produced:
                        path.unlink(missing_ok=True)
    if fit.status == "unknown":
        for path in produced:
            path.unlink(missing_ok=True)
    report = {
        "version": 1,
        "status": fit.status,
        "reason": fit.reason,
        "crs": WORKING_CRS,
        "vertical_datum": WORKING_VDATUM,
        "scan_sha256": scan_sha,
        "inputs": [str(path) for path in paths],
        "parameters_for_cache": params,
        "base_sha256": hash_files([lot.work / name for name in BASE_FILES], lot.root),
        "parameters": world.model_dump() if fit.status == "pass" else None,
        "registration_rms_m": fit.rms_m,
        "inliers": fit.inliers,
        "independent_checkpoints": qa_report,
        "independent_accuracy_status": "pass" if qa_report and fit.status == "pass" else "unknown",
        "provenance": {
            "scan": info.model_dump(mode="json"),
            "source_sha256": scan_sha,
            "target": base.cells["measured"].model_dump(mode="json"),
            "origin": origin.tolist(),
            "method": "Huber point-to-plane ICP",
        },
    }
    atomic_write(report_path, json.dumps(report, indent=2, allow_nan=False))
    lock = Lock(lot.lock)  # QA may have written its own record.
    lock.record("fuse", fp, [report_path, *produced] if fit.status == "pass" else [report_path])
    return report
