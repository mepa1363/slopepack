"""Shared stand-ins for the federal pair: a recorded HRDEM window pair and a City-ground lot."""

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from slopepack.geodesy import get_transformer
from slopepack.sources.hrdem import HrdemItem
from slopepack.steps.clip import clip
from tests.conftest import FOOTPRINT, NODATA, make_plane_lot

ROOF_M = 6.0
DSM_URL, DTM_URL = "https://example.org/pair-dsm.tif", "https://example.org/pair-dtm.tif"


def roof_cells(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """True where a cell centre in EPSG:2955 lies inside the synthetic roof."""
    x0, y0, x1, y1 = FOOTPRINT
    return (xs > x0) & (xs < x1) & (ys > y0) & (ys < y1)


def write_pair(
    folder: Path,
    epsg: int,
    offset: float,
    *,
    dsm_tag: str | None = None,
    nodata_dsm: bool = False,
    tree: tuple[float, float, float] | None = None,
    neighbour: bool = False,
) -> tuple[Path, Path]:
    """A 1 m DTM (plane + offset) and DSM (DTM plus a 6 m roof) around the lot, in ``epsg``."""
    to_native = get_transformer("EPSG:2955", f"EPSG:{epsg}")
    x0, y0, x1, y1 = to_native.transform_bounds(704_950, 5_658_950, 705_080, 5_659_090)
    west, north = float(int(x0)), float(int(y1) + 1)
    width, height = int(x1 - x0) + 2, int(y1 - y0) + 2
    cols, rows = np.meshgrid(np.arange(width) + 0.5, np.arange(height) + 0.5)
    back = get_transformer(f"EPSG:{epsg}", "EPSG:2955")
    xs, ys = back.transform(west + cols, north - rows)
    dtm = (1000.0 + 0.0 * (xs - 705_000) - 0.1 * (ys - 5_659_000) + offset).astype("float32")
    dsm = np.where(roof_cells(xs, ys), dtm + ROOF_M, dtm).astype("float32")
    if tree is not None:  # a cone: (easting, northing, peak height), radius 5 m
        tx, ty, peak = tree
        r = np.hypot(xs - tx, ys - ty)
        dsm = (dsm + np.where(r < 5, peak * (1 - r / 5), 0.0)).astype("float32")
    if neighbour:  # another house's roof, east of the parcel (parcel ends at easting 705030)
        roof = (xs > 705_036) & (xs < 705_046) & (ys > 5_659_010) & (ys < 5_659_020)
        dsm = np.where(roof, dtm + ROOF_M, dsm).astype("float32")
    if nodata_dsm:
        dsm[:] = NODATA
    paths = []
    for name, data in (("dtm", dtm), ("dsm", dsm)):
        path = folder / f"pair-{name}-{epsg}.tif"
        with rasterio.open(
            path, "w", driver="GTiff", width=width, height=height, count=1, dtype="float32",
            crs=f"EPSG:{epsg}", transform=from_origin(west, north, 1, 1), nodata=NODATA,
        ) as out:  # fmt: skip
            out.write(data, 1)
            if name == "dsm" and dsm_tag:
                out.update_tags(VERTICAL_DATUM=dsm_tag)
        paths.append(path)
    return paths[0], paths[1]


class Catalogue:
    """Stands in for HrdemClient: a search that returns recorded items."""

    def __init__(self, items: list[HrdemItem]) -> None:
        self.items = items
        self.boxes: list[tuple[float, float, float, float]] = []

    def search(self, bbox):
        self.boxes.append(bbox)
        return self.items

    def item(self, _):
        raise AssertionError("a non-HRDEM ground selects by search, not by the ground's own item")


@pytest.fixture
def city_lot(lot, tmp_path, monkeypatch):
    """A synthetic lot whose accepted ground is a City 20 cm style source, not HRDEM."""
    make_plane_lot(lot, a=0, b=-0.1)
    path = lot.work / "dem_sources.json"
    doc = json.loads(path.read_text())
    doc.update(kind="city20", collection="City of Calgary DEM 20 cm", licence="City terms")
    doc["selected"]["id"] = "CALGARY-DEM20-S0000000"
    path.write_text(json.dumps(doc))
    clip(lot)

    real_open = rasterio.open

    def offline_only(fp, *args, **kwargs):
        if isinstance(fp, str) and fp.startswith(("http://", "https://", "/vsicurl")):
            raise AssertionError(f"a test tried to read the network: {fp}")
        return real_open(fp, *args, **kwargs)

    monkeypatch.setattr(rasterio, "open", offline_only)

    def serve(offset: float = 3.0, epsg: int = 3979, **fault):
        dtm, dsm = write_pair(tmp_path, epsg, offset, **fault)
        files = {DTM_URL: dtm, DSM_URL: dsm}

        def download(href, bounds, dest, *, epsg):
            from slopepack.sources.hrdem import download_window

            return download_window(str(files[href]), bounds, dest, epsg=epsg)

        monkeypatch.setattr("slopepack.steps.surfaces.download_window", download)
        monkeypatch.setattr("slopepack.steps.surfaces.coverage_fraction", lambda *a, **k: 1.0)
        item = HrdemItem("NRCAN-Pair_utm11_2020-1m", "2020-10-08", 1.0, epsg, DTM_URL, DSM_URL)
        return Catalogue([item])

    return lot, serve
