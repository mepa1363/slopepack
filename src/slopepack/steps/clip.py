"""clip: reproject the raw DEM to EPSG:2955, clip to parcel + buffer, flag footprint cells.

Writes work/dem.tif (float32, nodata outside the clip), work/dem_mask.tif (uint8 status:
0 outside, 1 measured, 2 inferred) and work/dem.tif.provenance.json. See docs/adr/0001, 0002.
"""

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from affine import Affine
from pyproj import CRS
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from shapely.geometry import shape

from slopepack.geodesy import (
    WORKING_CRS,
    WORKING_VDATUM,
    cgvd28_to_cgvd2013,
    declared_vertical_datum,
    get_transformer,
    require_single_datum,
    transform_bounds,
)
from slopepack.grids import PINNED_SHA256
from slopepack.project import Lock, LotPaths, ProjectConfig, fingerprint
from slopepack.provenance import Provenance, RasterProvenance, Status, write_raster_sidecar
from slopepack.qa_calibration import Calibration
from slopepack.raster import NODATA, write_raster
from slopepack.sources.hrdem import horizontal_epsg

STEP = "clip"
MEASURED, INFERRED = 1, 2
STEP_VERSION = 2  # bump when the algorithm or constants change, so the step reruns
# Vertical sigma assumptions (sigma_from "assumed" until `qa` measures them; ADR 0001 decision 1).
HRDEM_SIGMA_V_M = 0.15  # spec example for HRDEM DTM
# Placeholder for the extra error of NRCan's reprojection to EPSG:3979. It does NOT yet include
# this step's own 3979 -> 2955 bilinear pass, which smooths the surface a little more.
RESAMPLE_SIGMA_V_M = 0.05
# Placeholder for cells under a roofline, interpolated by the producer: terrain error under
# the building, plus the resampling terms above are not added here.
INFERRED_SIGMA_V_M = 0.50
# City of Calgary 20 cm DEM (ADR 0006). Stated accuracy is +-5 cm at 95 % on flat hard surfaces,
# so sigma = 0.05 / 1.96 = 0.026 m, which we treat as the random cell-to-cell part.
CITY20_SIGMA_RANDOM_M = 0.026
# Placeholder: uncertainty of the CGVD28 to CGVD2013 step (the City's heights come from the GSD95
# geoid, the official transformation assumes the HT2 definition; the difference is undocumented).
CITY20_CONVERSION_SIGMA_M = 0.10
CITY20_INFERRED_SIGMA_M = 0.20  # placeholder: interpolated under roofs, before the conversion term
FOOTPRINT_MARGIN_M = 1.0  # flag cells within this of a roofline (its position is uncertain by 2 m)
SOURCE_NAMES = {
    "hrdem": "HRDEM DTM (NRCan CanElevation, hrdem-lidar)",
    "city20": "City of Calgary DEM 20 cm (LiDAR 2022-2024)",
}


def _provenance(
    item: dict[str, Any],
    status: Status,
    sigma: float,
    method: str,
    kind: str = "hrdem",
    random_sigma: float | None = None,
) -> Provenance:
    return Provenance(
        source=SOURCE_NAMES[kind],
        sigma_random_m=random_sigma,
        # City heights go through a NAD83 -> CSRS null shift (stated accuracy 2 m, ADR 0006)
        sigma_h_m=2.0 if kind == "city20" else None,
        project=item["id"],
        acquired=item["acquired"],
        method=method,
        status=status,
        sigma_v_m=sigma,
        sigma_from="assumed",
        crs=WORKING_CRS,  # type: ignore[arg-type]
        vdatum=WORKING_VDATUM.value,  # type: ignore[arg-type]
    )


def _clip_source(lot: LotPaths) -> tuple[dict[str, Any], Path]:
    sources_path = lot.work / "dem_sources.json"
    site_path = lot.work / "site.json"
    for need, hint in ((site_path, "resolve"), (sources_path, "dem")):
        if not need.exists():
            raise FileNotFoundError(f"{need} missing; run `slopepack {hint}` first")
    sources = json.loads(sources_path.read_text())
    raw = lot.root / sources["selected"]["raw_file"]
    if not raw.exists():
        raise FileNotFoundError(f"{raw} missing; rerun `slopepack dem`")

    return sources, raw


def _clip_fingerprint(
    lot: LotPaths, sources: dict[str, Any], raw: Path
) -> tuple[str, Calibration | None]:
    kind = sources.get("kind", "hrdem")
    if kind not in SOURCE_NAMES:
        raise ValueError(f"unknown DEM source kind {kind!r} in dem_sources.json")
    convert = kind == "city20" and sources.get("vertical_datum") == "CGVD28"
    params = {
        "kind": kind,
        "convert": convert,
        "city20": [CITY20_SIGMA_RANDOM_M, CITY20_CONVERSION_SIGMA_M, CITY20_INFERRED_SIGMA_M],
        "footprint_margin": FOOTPRINT_MARGIN_M,
        "grids": sorted(PINNED_SHA256.items()),
        "step": STEP,
        "version": STEP_VERSION,
        "sigmas": [HRDEM_SIGMA_V_M, RESAMPLE_SIGMA_V_M, INFERRED_SIGMA_V_M],
        "nodata": NODATA,
    }
    inputs = [lot.project_yaml, lot.work / "site.json", lot.work / "dem_sources.json", raw]
    override_path = lot.root / "project.json"
    calibration = None
    if override_path.is_file():
        inputs.append(override_path)
        calibration = Calibration.model_validate_json(override_path.read_text())
        inputs.extend({evidence.archive(lot.work) for evidence in calibration.classes.values()})
    return fingerprint(inputs, params, lot.root), calibration


def require_accepted_clip(lot: LotPaths, outputs: tuple[Path, Path, Path]) -> None:
    """Refuse a missing or stale clip revision without running the step."""
    sources, raw = _clip_source(lot)
    fingerprint, _ = _clip_fingerprint(lot, sources, raw)
    if Lock(lot.lock).is_stale(STEP, fingerprint, outputs):
        raise ValueError("no current accepted clipped surface. Run slopepack clip first.")


def clip(lot: LotPaths) -> dict[str, Any]:
    sources, raw = _clip_source(lot)
    site_path = lot.work / "site.json"
    item = sources["selected"]
    dem_out, mask_out = lot.work / "dem.tif", lot.work / "dem_mask.tif"
    side = dem_out.with_name(dem_out.name + ".provenance.json")
    lock = Lock(lot.lock)
    kind = sources.get("kind", "hrdem")
    convert = kind == "city20" and sources.get("vertical_datum") == "CGVD28"
    fp, calibration = _clip_fingerprint(lot, sources, raw)
    if not lock.is_stale(STEP, fp, [dem_out, mask_out, side]):
        return {"dem": str(dem_out), "mask": str(mask_out), "skipped": True}

    # Any failure from here on must not leave the previous run's outputs looking valid.
    lock.invalidate(STEP)
    for f in (dem_out, mask_out, side):
        f.unlink(missing_ok=True)

    cfg = ProjectConfig.load(lot.project_yaml)
    # The datum guard: every input must declare CGVD2013, or we refuse.
    # City heights are CGVD28 and are converted explicitly below; anything else must already be
    # CGVD2013 (HRDEM declared as CGVD28 would be wrong data, so that stays a refusal).
    declared = [cfg.vdatum, "CGVD2013" if convert else sources.get("vertical_datum", "")]
    with rasterio.Env(GTIFF_REPORT_COMPD_CS="YES"), rasterio.open(raw) as probe:
        if probe.crs is None or probe.nodata is None:
            raise ValueError(f"{raw}: raster needs a CRS and a nodata value")
        if horizontal_epsg(probe.crs) != item["epsg"]:
            raise ValueError(
                f"{raw}: CRS EPSG:{horizontal_epsg(probe.crs)} but dem_sources.json says "
                f"EPSG:{item['epsg']}"
            )
        file_datum = declared_vertical_datum(probe.crs.to_wkt())
        raw_bounds = probe.bounds
    if file_datum is not None:
        declared.append(file_datum.value)
    require_single_datum(declared)

    site = json.loads(site_path.read_text())
    area = shape(site["parcel"]["geometry"]).buffer(cfg.dem.buffer_m)
    res = float(item["resolution_m"])
    minx, miny, maxx, maxy = area.bounds
    x0, y0 = (
        round(math.floor(minx / res + 1e-9) * res, 6),
        round(math.floor(miny / res + 1e-9) * res, 6),
    )
    x1, y1 = (
        round(math.ceil(maxx / res - 1e-9) * res, 6),
        round(math.ceil(maxy / res - 1e-9) * res, 6),
    )
    width, height = round((x1 - x0) / res), round((y1 - y0) / res)
    transform = from_origin(x0, y1, res, res)

    need = transform_bounds((x0, y0, x1, y1), WORKING_CRS, f"EPSG:{item['epsg']}")
    if (
        need[0] - res < raw_bounds.left
        or need[1] - res < raw_bounds.bottom
        or need[2] + res > raw_bounds.right
        or need[3] + res > raw_bounds.top
    ):
        raise ValueError(
            "the raw DEM does not extend past parcel + buffer; the buffer changed? "
            "rerun `slopepack dem`"
        )
    with rasterio.open(raw) as src:
        src_crs = f"EPSG:{CRS.from_user_input(src.crs.to_wkt()).to_epsg()}"
        dst = bilinear_resample(
            src.read(1), src.transform, src.nodata, src_crs, transform, (height, width)
        )

    shift_note = ""
    if convert:
        # CGVD28 -> CGVD2013 with NRCan's grids, at each output cell's position (EPSG:3776).
        valid = (dst != NODATA) & np.isfinite(dst)
        rr, cc = np.nonzero(valid)
        cx, cy = transform @ (cc + 0.5, rr + 0.5)
        sx, sy = get_transformer(WORKING_CRS, "EPSG:3776").transform(cx, cy, errcheck=True)
        z28 = dst[rr, cc].astype("float64")
        z13 = cgvd28_to_cgvd2013(np.asarray(sx), np.asarray(sy), z28)
        dst[rr, cc] = z13.astype("float32")
        shift_note = f" (mean shift {float(np.mean(z13 - z28)):+.3f} m)"

    inside = geometry_mask([area], (height, width), transform, invert=True)
    missing = int((inside & ((dst == NODATA) | ~np.isfinite(dst))).sum())
    if missing:
        raise ValueError(f"{missing} cells inside parcel + buffer are missing in the source DEM")
    dst[~inside] = NODATA

    mask = np.zeros((height, width), dtype="uint8")
    mask[inside] = MEASURED
    if site["footprints"]:
        # Each output cell blends source cells up to ~1.4 px away, so flag everything within one
        # source pixel of a roofline (all_touched adds the half cell on the output grid).
        shapes = [
            shape(f["geometry"]).buffer(max(res, FOOTPRINT_MARGIN_M)) for f in site["footprints"]
        ]
        under = ~geometry_mask(shapes, (height, width), transform, all_touched=True)
        mask[under & inside] = INFERRED

    write_raster(dem_out, dst, transform, "float32", NODATA)
    write_raster(mask_out, mask, transform, "uint8", None)
    if kind == "city20":
        sigma = math.hypot(CITY20_SIGMA_RANDOM_M, CITY20_CONVERSION_SIGMA_M if convert else 0.0)
        sigma_inferred = math.hypot(
            CITY20_INFERRED_SIGMA_M, CITY20_CONVERSION_SIGMA_M if convert else 0.0
        )
        random_sigma: float | None = CITY20_SIGMA_RANDOM_M
        random_inferred: float | None = CITY20_INFERRED_SIGMA_M  # local interpolation under roofs
        method = (
            f"windowed read of the City ASCII grid, bilinear reproject EPSG:{item['epsg']} to "
            f"{WORKING_CRS}"
            + (
                f", CGVD28 heights converted to CGVD2013(CGG2013a) with NRCan grids{shift_note}"
                if convert
                else ""
            )
            + f", clip to parcel + {cfg.dem.buffer_m:g} m"
            + "; LiDAR 2022-2024 (the date shown is the first year)"
        )
    else:
        sigma = math.hypot(HRDEM_SIGMA_V_M, RESAMPLE_SIGMA_V_M)
        sigma_inferred = INFERRED_SIGMA_V_M
        random_sigma = None
        random_inferred = None
        method = (
            f"windowed COG read, bilinear reproject EPSG:{item['epsg']} to {WORKING_CRS}, "
            f"clip to parcel + {cfg.dem.buffer_m:g} m"
        )
    prov = RasterProvenance(
        cells={
            "measured": _provenance(item, Status.measured, sigma, method, kind, random_sigma),
            "inferred": _provenance(
                item,
                Status.inferred,
                sigma_inferred,
                method + "; under a roofline, interpolated by the data producer",
                kind,
                random_inferred,
            ),
        },
        mask_file=mask_out.name,
        mask_values={"outside": 0, "measured": MEASURED, "inferred": INFERRED},
    )
    if calibration:
        calibration.apply(lot.root, dem_out, mask_out, prov)
    write_raster_sidecar(dem_out, prov)
    lock.record(STEP, fp, [dem_out, mask_out, side])
    return {"dem": str(dem_out), "mask": str(mask_out), "skipped": False}


def bilinear_resample(
    data: np.ndarray,
    src_transform: Affine,
    src_nodata: float,
    src_crs: str,
    dst_transform: Affine,
    shape: tuple[int, int],
) -> np.ndarray:
    """Bilinear-resample ``data`` onto an EPSG:2955 grid; any cell whose 2x2 support has a
    missing or out-of-raster neighbour becomes NODATA.

    Cell centres go through pyproj in double precision. GDAL's warp was measured to place
    cells up to ~0.08 px off here (tolerance=0 changed nothing), which is several cm of
    elevation on a steep slope, so we do not use it.
    """
    rows, cols = np.indices(shape)
    xs, ys = dst_transform @ (cols + 0.5, rows + 0.5)
    sx, sy = get_transformer(WORKING_CRS, src_crs).transform(xs, ys, errcheck=True)
    fc, fr = ~src_transform @ (sx, sy)
    fc, fr = fc - 0.5, fr - 0.5  # to pixel-centre coordinates
    c0, r0 = np.floor(fc).astype(int), np.floor(fr).astype(int)
    tc, tr = fc - c0, fr - r0
    h, w = data.shape
    out = np.full(shape, NODATA, dtype="float64")
    ok = (c0 >= 0) & (r0 >= 0) & (c0 + 1 < w) & (r0 + 1 < h)
    c0c, r0c = np.clip(c0, 0, w - 2), np.clip(r0, 0, h - 2)
    corners = [(0, 0, (1 - tc) * (1 - tr)), (1, 0, tc * (1 - tr)),
               (0, 1, (1 - tc) * tr), (1, 1, tc * tr)]  # fmt: skip
    acc = np.zeros(shape)
    for dc, dr, wgt in corners:
        v = data[r0c + dr, c0c + dc].astype("float64")
        ok &= np.isfinite(v) & (v != src_nodata)
        acc += wgt * v
    out[ok] = acc[ok]
    return out.astype("float32")
