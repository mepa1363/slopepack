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
from pyproj import CRS
from rasterio.features import geometry_mask
from rasterio.io import DatasetReader
from rasterio.windows import Window, from_bounds
from rasterio.windows import transform as window_transform
from shapely.geometry.base import BaseGeometry

from slopepack.geodesy import WORKING_VDATUM, DatumMismatchError, declared_vertical_datum

STAC_URL = "https://datacube.services.geo.ca/stac/api"
COLLECTION = "hrdem-lidar"
LICENCE = "OGL-Canada-2.0"
VERTICAL_DATUM_SOURCE = "STAC collection hrdem-lidar description (rasters carry no vertical CRS)"
SEARCH_LIMIT = 50
MAX_WINDOW_AREA_M2 = 1_000_000  # refuse absurd windows (a wrongly resolved lot): 1 km^2
# Vertical accuracy of a lidar project, by STAC item id: (metres, where the figure came from).
# The STAC item and collection carry no accuracy. NRCan publishes it per project in the
# project metadata geodatabase (HRDEM Product Specification s7.5: "the accuracy value in the File
# Geodatabase of the project metadata"), which the download host refuses to automated clients.
# The product specification gives only a bound for the whole product ("generally better than
# 1 m"), which is not a sigma. The project's own figure could not be read (403), so the owner
# decided on 2026-12-01 to record NRCan's published guideline target instead: non-vegetated
# vertical accuracy at 95% of 19.6 cm (1.96 x RMSEz of 10 cm), so sigma = 0.196 / 1.96 = 0.10 m.
# That is a requirement for federal LiDAR projects, not a measurement for this project, and the
# source string says so. Replace it with the project's metadata figure, or with the measured
# bare-ground offset against the City DEM, when either is available. Add no other estimate here.
_GUIDELINE_SIGMA_M = 0.10
_GUIDELINE_SOURCE = (
    "NRCan Federal Airborne LiDAR Data Acquisition Guideline: non-vegetated vertical accuracy "
    "95% <= 19.6 cm (RMSEz 10 cm), so sigma 0.10 m. A guideline target, not measured for this "
    "project; the project metadata could not be downloaded"
)
PROJECT_VERTICAL_ACCURACY_M: dict[str, tuple[float, str]] = {
    "NRCAN-Calgary_West_utm11_2020-1m": (_GUIDELINE_SIGMA_M, _GUIDELINE_SOURCE),
}
_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
    "GTIFF_REPORT_COMPD_CS": "YES",  # otherwise GDAL hides any vertical CRS from us
    "GDAL_HTTP_TIMEOUT": "60",
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_HTTP_RETRY_DELAY": "2",
}


@dataclass(frozen=True)
class HrdemItem:
    id: str
    acquired: str  # YYYY-MM-DD, from the STAC item datetime
    resolution_m: float
    epsg: int
    dtm_href: str
    dsm_href: str | None = None


class HrdemClient:
    def __init__(
        self, http: httpx.Client, base: str = STAC_URL, *, allow_local_hrefs: bool = False
    ) -> None:
        self.http = http
        self.base = base
        self.allow_local_hrefs = allow_local_hrefs

    def item(self, item_id: str) -> HrdemItem:
        if not _ID_RE.fullmatch(item_id) or item_id in (".", ".."):
            raise ValueError("invalid HRDEM item id")
        response = self.http.get(f"{self.base}/collections/{COLLECTION}/items/{item_id}")
        response.raise_for_status()
        return _parse_item(response.json(), self.allow_local_hrefs)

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
        return [_parse_item(f, self.allow_local_hrefs) for f in feats]


def _parse_item(f: dict[str, Any], allow_local: bool = False) -> HrdemItem:
    item_id = f.get("id", "")
    try:
        if not _ID_RE.match(item_id):
            raise ValueError(f"unsafe STAC item id {item_id!r}")
        m = re.search(r"-(\d+(?:\.\d+)?)m$", item_id)
        if m is None:
            raise ValueError("cannot read resolution from the item id")
        props = f["properties"]
        when = props.get("datetime") or props.get("start_datetime")
        if not when or not re.match(r"^\d{4}-\d{2}-\d{2}", str(when)):
            raise ValueError("no acquisition date (datetime/start_datetime)")
        href = f["assets"]["dtm"]["href"]
        if not allow_local and not href.startswith("https://"):
            raise ValueError(f"DTM href is not https: {href!r}")
        upper = f["assets"].get("dsm")
        dsm = upper.get("href") if isinstance(upper, dict) else None
        if not isinstance(dsm, str) or (not allow_local and not dsm.startswith("https://")):
            dsm = None  # Ground-only projects remain eligible for the existing DTM workflow.
        return HrdemItem(
            item_id, str(when)[:10], float(m.group(1)), int(props["proj:epsg"]), href, dsm
        )
    except KeyError as e:
        raise ValueError(f"STAC item {item_id!r} is missing {e}") from e
    except ValueError as e:
        raise ValueError(f"STAC item {item_id!r}: {e}") from e


def horizontal_epsg(crs: Any) -> int | None:
    """EPSG code of a raster's horizontal CRS. ESRI-style .prj files (the City's
    `NAD_1983_3TM_114`) match an EPSG CRS only by their parameters (low confidence), so accept
    that only when exactly one EPSG CRS matches."""
    c = CRS.from_user_input(crs.to_wkt())
    if c.is_compound:
        c = next(sub for sub in c.sub_crs_list if not sub.is_vertical)
    code = c.to_epsg()
    if code is not None:
        return code
    matches = [a for a in c.list_authority(min_confidence=20) if a.auth_name == "EPSG"]
    return int(matches[0].code) if len(matches) == 1 else None


def _open(href: str, epsg: int | None) -> DatasetReader:
    """Open a DTM raster (call inside ``rasterio.Env(**_GDAL_ENV)``) and run the guards."""
    src = rasterio.open(href)
    try:
        if src.nodata is None:
            raise ValueError(f"{href}: raster has no nodata value; cannot tell valid cells")
        if src.crs is None:
            raise ValueError(f"{href}: raster has no CRS")
        if epsg is not None and horizontal_epsg(src.crs) != epsg:
            raise ValueError(f"{href}: CRS {horizontal_epsg(src.crs)} but STAC says EPSG:{epsg}")
        tag = src.tags().get("VERTICAL_DATUM")
        if tag is not None and tag != WORKING_VDATUM.value:
            raise DatumMismatchError(
                f"{href} declares VERTICAL_DATUM={tag}; expected {WORKING_VDATUM}"
            )
        datum = declared_vertical_datum(src.crs.to_wkt())
        if datum is not None and datum is not WORKING_VDATUM:
            raise DatumMismatchError(f"{href} declares {datum}; working datum is {WORKING_VDATUM}")
    except Exception:
        src.close()
        raise
    return src


def _snapped_window(src: DatasetReader, bounds: tuple[float, float, float, float]) -> Window:
    w = from_bounds(*bounds, transform=src.transform)
    c0, r0 = math.floor(w.col_off), math.floor(w.row_off)
    c1, r1 = math.ceil(w.col_off + w.width), math.ceil(w.row_off + w.height)
    win = Window(c0, r0, c1 - c0, r1 - r0)
    area = win.width * win.height * abs(src.res[0] * src.res[1])
    if area > MAX_WINDOW_AREA_M2:
        raise ValueError(
            f"window of {area / 1e6:.2f} km^2 exceeds the {MAX_WINDOW_AREA_M2 / 1e6} km^2 limit"
        )
    return win


def _read(src: DatasetReader, win: Window) -> tuple[np.ndarray, np.ndarray]:
    data = src.read(1, window=win, boundless=True, fill_value=src.nodata)
    valid = np.isfinite(data) & (data != src.nodata)
    return data, valid


def coverage_fraction(
    href: str,
    bounds: tuple[float, float, float, float],
    *,
    area: BaseGeometry | None = None,
    epsg: int | None = None,
) -> float:
    """Share of valid cells in the cell-snapped window; outside the raster counts as invalid.

    With ``area`` (raster CRS) only cells whose centre lies inside it are counted.
    """
    with rasterio.Env(**_GDAL_ENV), _open(href, epsg) as src:
        win = _snapped_window(src, bounds)
        _, valid = _read(src, win)
        if area is not None:
            inside = geometry_mask(
                [area.__geo_interface__],
                out_shape=valid.shape,
                transform=window_transform(win, src.transform),
                invert=True,
            )
            if not inside.any():
                return 0.0
            valid = valid[inside]
    return float(valid.mean())


def download_window(
    href: str,
    bounds: tuple[float, float, float, float],
    dest: Path,
    *,
    epsg: int | None = None,
) -> dict[str, Any]:
    """Write the cell-snapped window around ``bounds`` (raster CRS) to ``dest`` unchanged."""
    with rasterio.Env(**_GDAL_ENV), _open(href, epsg) as src:
        win = _snapped_window(src, bounds)
        data, valid = _read(src, win)
        if not valid.any():
            raise ValueError(f"no valid cells in window {bounds} of {href}")
        crs = CRS.from_user_input(src.crs.to_wkt())
        if crs.is_compound:  # store the 2D CRS only; the datum lives in dem_sources.json
            crs = next(sub for sub in crs.sub_crs_list if not sub.is_vertical)
        profile = {
            "driver": "GTiff",
            "width": int(win.width),
            "height": int(win.height),
            "count": 1,
            "dtype": "float32",
            "crs": crs.to_wkt(),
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
            "crs": f"EPSG:{horizontal_epsg(src.crs)}",
            "shape": [int(win.height), int(win.width)],
            "coverage": float(valid.mean()),
        }
