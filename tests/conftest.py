"""Synthetic fixtures with exact answers: a ramp DEM in EPSG:3979 and a matching lot."""

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

from slopepack.project import LotPaths, ProjectConfig

# Parcel: 30 m x 40 m box in EPSG:2955, footprint 10 m x 10 m inside it.
PARCEL = (705_000.0, 5_659_000.0, 705_030.0, 5_659_040.0)
FOOTPRINT = (705_010.0, 5_659_010.0, 705_020.0, 5_659_020.0)
RAMP_BASE, RAMP_DX, RAMP_DY = 1000.0, 0.5, 0.25  # z = base + dx*col + dy*row
NODATA = -32767.0


def box(b: tuple[float, float, float, float]) -> dict:
    x0, y0, x1, y1 = b
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def make_ramp_cog(
    path: Path, hole: bool = False, hole_all: bool = False, crs: str = "EPSG:3979"
) -> tuple[float, float]:
    """1 m ramp raster in EPSG:3979 covering the parcel with margin. Returns (west, north)."""
    t = Transformer.from_crs("EPSG:2955", "EPSG:3979", always_xy=True)
    x0, y0, x1, y1 = t.transform_bounds(*PARCEL)
    west, north = float(int(x0) - 200), float(int(y1) + 200)
    width, height = int(x1 - x0) + 400, int(y1 - y0) + 400
    cols, rows = np.meshgrid(np.arange(width), np.arange(height))
    data = (RAMP_BASE + RAMP_DX * cols + RAMP_DY * rows).astype("float32")
    if hole or hole_all:
        data[:, : width // 2] = NODATA
    if hole_all:
        data[:] = NODATA
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="float32",
        crs=crs,
        transform=from_origin(west, north, 1.0, 1.0),
        nodata=NODATA,
    ) as dst:
        dst.write(data, 1)
    return west, north


@pytest.fixture
def lot(tmp_path: Path) -> LotPaths:
    lp = LotPaths(tmp_path / "lot-001")
    lp.ensure()
    ProjectConfig(name="lot-001", address="123 EXAMPLE ST SW").save(lp.project_yaml)
    site = {
        "crs": "EPSG:2955",
        "parcel": {"geometry": box(PARCEL)},
        "footprints": [{"kind": "house", "area_m2": 100.0, "geometry": box(FOOTPRINT)}],
    }
    (lp.work / "site.json").write_text(json.dumps(site))
    return lp
