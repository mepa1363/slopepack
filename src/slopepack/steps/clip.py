"""clip: reproject the raw DEM to EPSG:2955, clip to parcel + buffer, flag footprint cells.

Writes work/dem.tif (float32, nodata outside the clip), work/dem_mask.tif (uint8 status:
0 outside, 1 measured, 2 inferred) and work/dem.tif.provenance.json. See docs/adr/0001, 0002.
"""

import json
import math
import os
from datetime import date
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
    declared_vertical_datum,
    get_transformer,
    require_single_datum,
)
from slopepack.project import Lock, LotPaths, ProjectConfig, fingerprint
from slopepack.provenance import Provenance, RasterProvenance, Status, write_raster_sidecar

STEP = "clip"
NODATA = -32767.0
MEASURED, INFERRED = 1, 2
# Vertical sigma assumptions (sigma_from "assumed" until `qa` measures them; ADR 0001 decision 1).
HRDEM_SIGMA_V_M = 0.15  # spec example for HRDEM DTM
RESAMPLE_SIGMA_V_M = 0.05  # extra error from NRCan's reprojection to EPSG:3979 (placeholder)
INFERRED_SIGMA_V_M = 0.50  # DTM under buildings is interpolated by the producer (placeholder)


def _provenance(item: dict[str, Any], status: Status, sigma: float, method: str) -> Provenance:
    return Provenance(
        source="HRDEM DTM (NRCan CanElevation, hrdem-lidar)",
        project=item["id"],
        acquired=item["acquired"],
        method=method,
        status=status,
        sigma_v_m=sigma,
        sigma_from="assumed",
        crs=WORKING_CRS,  # type: ignore[arg-type]
        vdatum=WORKING_VDATUM.value,  # type: ignore[arg-type]
    )


def clip(lot: LotPaths, today: date | None = None) -> dict[str, Any]:
    sources_path = lot.work / "dem_sources.json"
    site_path = lot.work / "site.json"
    for need, hint in ((site_path, "resolve"), (sources_path, "dem")):
        if not need.exists():
            raise FileNotFoundError(f"{need} missing; run `slopepack {hint}` first")
    sources = json.loads(sources_path.read_text())
    item = sources["selected"]
    raw = lot.root / item["raw_file"]
    if not raw.exists():
        raise FileNotFoundError(f"{raw} missing; rerun `slopepack dem`")

    dem_out, mask_out = lot.work / "dem.tif", lot.work / "dem_mask.tif"
    side = dem_out.with_name(dem_out.name + ".provenance.json")
    lock = Lock(lot.lock)
    fp = fingerprint([lot.project_yaml, site_path, sources_path, raw], {"step": STEP}, lot.root)
    if not lock.is_stale(STEP, fp, [dem_out, mask_out, side]):
        return {"dem": str(dem_out), "mask": str(mask_out), "skipped": True}

    cfg = ProjectConfig.load(lot.project_yaml)
    # The datum guard: every input must declare CGVD2013, or we refuse.
    declared = [cfg.vdatum, sources.get("vertical_datum", "")]
    with rasterio.open(raw) as probe:
        file_datum = declared_vertical_datum(probe.crs.to_wkt()) if probe.crs else None
    if file_datum is not None:
        declared.append(file_datum.value)
    require_single_datum(declared)

    site = json.loads(site_path.read_text())
    area = shape(site["parcel"]["geometry"]).buffer(cfg.dem.buffer_m)
    res = float(item["resolution_m"])
    minx, miny, maxx, maxy = area.bounds
    x0, y0 = math.floor(minx / res) * res, math.floor(miny / res) * res
    x1, y1 = math.ceil(maxx / res) * res, math.ceil(maxy / res) * res
    width, height = round((x1 - x0) / res), round((y1 - y0) / res)
    transform = from_origin(x0, y1, res, res)

    lock.invalidate(STEP)
    with rasterio.open(raw) as src:
        src_crs = f"EPSG:{CRS.from_user_input(src.crs.to_wkt()).to_epsg()}"
        dst = bilinear_resample(
            src.read(1), src.transform, src.nodata, src_crs, transform, (height, width)
        )

    inside = geometry_mask([area], (height, width), transform, invert=True)
    missing = int((inside & ((dst == NODATA) | ~np.isfinite(dst))).sum())
    if missing:
        raise ValueError(f"{missing} cells inside parcel + buffer are missing in the source DEM")
    dst[~inside] = NODATA

    mask = np.zeros((height, width), dtype="uint8")
    mask[inside] = MEASURED
    if site["footprints"]:
        shapes = [f["geometry"] for f in site["footprints"]]
        # all_touched: any cell a roofline touches is flagged, which is the conservative choice
        under = ~geometry_mask(shapes, (height, width), transform, all_touched=True)
        mask[under & inside] = INFERRED

    _write(dem_out, dst, transform, "float32", NODATA)
    _write(mask_out, mask, transform, "uint8", None)
    sigma = math.hypot(HRDEM_SIGMA_V_M, RESAMPLE_SIGMA_V_M)
    method = (
        f"windowed COG read, bilinear reproject EPSG:{item['epsg']} to {WORKING_CRS}, "
        f"clip to parcel + {cfg.dem.buffer_m:g} m"
    )
    prov = RasterProvenance(
        cells={
            "measured": _provenance(item, Status.measured, sigma, method),
            "inferred": _provenance(
                item,
                Status.inferred,
                INFERRED_SIGMA_V_M,
                method + "; under a roofline, interpolated by the data producer",
            ),
        },
        mask_file=mask_out.name,
        mask_values={"outside": 0, "measured": MEASURED, "inferred": INFERRED},
    )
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


def _write(path, data: np.ndarray, transform, dtype: str, nodata: float | None) -> None:  # noqa: ANN001
    tmp = path.with_name(path.name + ".tmp")
    with rasterio.open(
        tmp,
        "w",
        driver="GTiff",
        width=data.shape[1],
        height=data.shape[0],
        count=1,
        dtype=dtype,
        crs=WORKING_CRS,
        transform=transform,
        nodata=nodata,
        compress="deflate",
    ) as out:
        out.write(data, 1)
    os.replace(tmp, path)
