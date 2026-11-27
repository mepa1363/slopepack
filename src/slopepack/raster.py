"""Small raster helpers shared by steps."""

import os
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine

from slopepack.geodesy import WORKING_CRS

NODATA = -32767.0


def write_raster(
    path: Path, data: np.ndarray, transform: Affine, dtype: str, nodata: float | None
) -> None:
    """Write one band in EPSG:2955, atomically."""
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
        out.write(data.astype(dtype), 1)
    os.replace(tmp, path)
