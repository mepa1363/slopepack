"""HRDEM (NRCan CanElevation) via STAC: search, coverage check, windowed download.

Collection ``hrdem-lidar`` is one item per LiDAR project; its COGs are EPSG:3979 and carry
no vertical CRS (CGVD2013 comes from the collection text). See docs/adr/0001.
"""

import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import rasterio
from rasterio.io import DatasetReader
from rasterio.windows import Window, from_bounds
from rasterio.windows import transform as window_transform

from slopepack.geodesy import WORKING_VDATUM, DatumMismatchError, declared_vertical_datum

STAC_URL = "https://datacube.services.geo.ca/stac/api"
COLLECTION = "hrdem-lidar"
LICENCE = "OGL-Canada-2.0"
VERTICAL_DATUM_SOURCE = "STAC collection hrdem-lidar description (rasters carry no vertical CRS)"
SEARCH_LIMIT = 50


@dataclass(frozen=True)
class HrdemItem:
    id: str
    acquired: str  # YYYY-MM-DD, from the STAC item datetime
    resolution_m: float
    epsg: int
    dtm_href: str


class HrdemClient:
    def __init__(self, http: httpx.Client, base: str = STAC_URL) -> None:
        self.http = http
        self.base = base

    def search(self, bbox_ll: tuple[float, float, float, float]) -> list[HrdemItem]:
        params = {
            "collections": COLLECTION,
            "bbox": ",".join(f"{v}" for v in bbox_ll),
            "limit": str(SEARCH_LIMIT),
        }
        r = self.http.get(f"{self.base}/search", params=params)
        r.raise_for_status()
        body = r.json()
        feats = body["features"]
        matched = body.get("numberMatched")
        if len(feats) >= SEARCH_LIMIT or (matched is not None and matched > len(feats)):
            raise ValueError(f"STAC search truncated at {len(feats)} items; narrow the bbox")
        return [_parse_item(f) for f in feats]


def _parse_item(f: dict[str, Any]) -> HrdemItem:
    m = re.search(r"-(\d+(?:\.\d+)?)m$", f["id"])
    if m is None:
        raise ValueError(f"cannot read resolution from STAC item id {f['id']!r}")
    return HrdemItem(
        id=f["id"],
        acquired=str(f["properties"]["datetime"])[:10],
        resolution_m=float(m.group(1)),
        epsg=int(f["properties"]["proj:epsg"]),
        dtm_href=f["assets"]["dtm"]["href"],
    )


def _open(href: str) -> DatasetReader:
    env = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif"}
    with rasterio.Env(**env):
        src = rasterio.open(href)
    if src.nodata is None:
        src.close()
        raise ValueError(f"{href}: raster has no nodata value; cannot tell valid cells")
    datum = declared_vertical_datum(src.crs.to_wkt()) if src.crs else None
    if datum is not None and datum is not WORKING_VDATUM:
        src.close()
        raise DatumMismatchError(f"{href} declares {datum}; working datum is {WORKING_VDATUM}")
    return src


def _snapped_window(src: DatasetReader, bounds: tuple[float, float, float, float]) -> Window:
    w = from_bounds(*bounds, transform=src.transform)
    c0, r0 = math.floor(w.col_off), math.floor(w.row_off)
    c1, r1 = math.ceil(w.col_off + w.width), math.ceil(w.row_off + w.height)
    return Window(c0, r0, c1 - c0, r1 - r0)


def _read(src: DatasetReader, win: Window) -> tuple[np.ndarray, np.ndarray]:
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        data = src.read(1, window=win, boundless=True, fill_value=src.nodata)
    valid = np.isfinite(data) & (data != src.nodata)
    return data, valid


def coverage_fraction(href: str, bounds: tuple[float, float, float, float]) -> float:
    """Share of valid cells in the cell-snapped window; outside the raster counts as invalid."""
    with _open(href) as src:
        _, valid = _read(src, _snapped_window(src, bounds))
    return float(valid.mean())


def download_window(
    href: str, bounds: tuple[float, float, float, float], dest: Path
) -> dict[str, Any]:
    """Write the cell-snapped window around ``bounds`` (raster CRS) to ``dest`` unchanged."""
    with _open(href) as src:
        win = _snapped_window(src, bounds)
        data, valid = _read(src, win)
        if not valid.any():
            raise ValueError(f"no valid cells in window {bounds} of {href}")
        profile = {
            "driver": "GTiff",
            "width": int(win.width),
            "height": int(win.height),
            "count": 1,
            "dtype": "float32",
            "crs": src.crs,
            "transform": window_transform(win, src.transform),
            "nodata": src.nodata,
            "compress": "deflate",
        }
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        with rasterio.open(tmp, "w", **profile) as out:
            out.write(data.astype("float32"), 1)
        os.replace(tmp, dest)
        return {
            "crs": src.crs.to_string(),
            "shape": [int(win.height), int(win.width)],
            "coverage": float(valid.mean()),
        }
