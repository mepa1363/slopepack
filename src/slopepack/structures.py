"""House heights and tree candidates from the federal height raster (ADR 0022).

The input is a height above ground: DSM minus DTM taken from ONE federal pair, so a shared
vertical bias cancels and no vertical datum enters. It is applied over the lot's accepted
ground; the top of a house in 3D is the accepted ground plus the height.

Every result is `inferred` (a lidar surface, not a survey) or `unknown` with a reason. A sigma
needs the product's vertical accuracy; when that figure is missing the result is `unknown`,
never a guessed sigma.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import rasterio
from affine import Affine
from rasterio.features import geometry_mask
from scipy import ndimage
from shapely.geometry.base import BaseGeometry

from slopepack.geodesy import WORKING_CRS, get_transformer, reproject_geometry

# ASSUMED, an owner decision (docs/HOMEOWNER_PLAN.md open decision 5). The City roofline is a
# footprint, not a wall, and a native cell that straddles it mixes roof and eave or ground. The
# height error of such a cell is about one cell of horizontal offset times the roof pitch; 0.5
# is a 6:12 pitch (rise 0.5 per run 1). Unit: metres of height per metre of cell. It is not
# measured; a tape or scan check on one lot would replace it (sigma_from stays "assumed").
EDGE_MIXING_PITCH = 0.5
PERCENTILE_LOWER, PERCENTILE_UPPER = 25, 95  # ADR 0022: lower roof = p25, upper roof = p95
MIN_VALID_FRACTION = 0.9  # a footprint with less data than this gets no height
MIN_TREE_HEIGHT_M = 2.0  # ADR 0022
TREE_WINDOW_RADIUS_M = 2.0  # a candidate is the highest cell within this radius (assumed)
MAX_CROWN_RADIUS_M = 6.0  # cells farther than this from a peak are not its crown (assumed)
CROWN_HEIGHT_FRACTION = 0.5  # crown = cells at least this share of the peak height (assumed)
# The City roofline is uncertain by about a metre (clip.FOOTPRINT_MARGIN_M): cells this close
# to a footprint are the roof rim, not trees.
FOOTPRINT_EXCLUSION_M = 1.0
# Trees are searched on the parcel plus this margin, not over the whole native window (which holds
# the neighbours' roofs and crowns). Assumed: the City parcel and roofline positions are uncertain
# by about 2 m (clip.py records sigma_h 2 m for City sources), and a crown may overhang the line.
TREE_PARCEL_BUFFER_M = 2.0

BASIS = "HRDEM DSM minus DTM of one federal pair; p25 and p95 of native cells inside the footprint"
TREE_BASIS = "HRDEM DSM minus DTM of one federal pair; local maxima outside footprints"
UNAVAILABLE = "unavailable"

Status = Literal["inferred", "unknown"]


@dataclass(frozen=True)
class HeightRaster:
    """Height above ground (m), NaN where there is no data, on a north-up grid."""

    values: np.ndarray
    transform: Affine
    epsg: int
    vertical_accuracy_m: float | None

    @property
    def cell_m(self) -> float:
        return abs(self.transform.a)


@dataclass(frozen=True)
class BuildingHeight:
    status: Status
    basis: str
    reason: str | None = None
    lower_roof_m: float | None = None
    upper_roof_m: float | None = None
    median_m: float | None = None  # context only (ADR 0022)
    max_m: float | None = None  # context only
    sigma_v_m: float | None = None
    cells: int = 0
    missing_cells: int = 0


@dataclass(frozen=True)
class TreeCandidate:
    x: float  # EPSG:2955
    y: float
    height_m: float
    crown_radius_m: float
    sigma_v_m: float
    status: Literal["inferred"] = "inferred"


def height_sigma_m(vertical_accuracy_m: float, cell_m: float) -> float:
    """ADR 0022: sqrt(2) x the product's vertical accuracy, plus the edge-mixing term."""
    return math.sqrt(2) * vertical_accuracy_m + EDGE_MIXING_PITCH * cell_m


def _in_raster_crs(geometry: BaseGeometry, raster: HeightRaster) -> BaseGeometry:
    if raster.epsg == int(WORKING_CRS.split(":")[1]):
        return geometry
    return reproject_geometry(geometry, WORKING_CRS, f"EPSG:{raster.epsg}")


def footprint_mask(footprints: list[BaseGeometry], raster: HeightRaster) -> np.ndarray:
    """Cells whose centre lies inside any footprint (footprints in EPSG:2955)."""
    if not footprints:
        return np.zeros(raster.values.shape, dtype=bool)
    shapes = [_in_raster_crs(f, raster).__geo_interface__ for f in footprints]
    return geometry_mask(
        shapes, out_shape=raster.values.shape, transform=raster.transform, invert=True
    )


def _unknown(reason: str, cells: int = 0, missing: int = 0) -> BuildingHeight:
    return BuildingHeight("unknown", UNAVAILABLE, reason, cells=cells, missing_cells=missing)


def building_heights(footprint: BaseGeometry, raster: HeightRaster | None) -> BuildingHeight:
    """Lower roof (p25) and upper roof (p95) of the height inside one footprint (EPSG:2955)."""
    if raster is None:
        return _unknown("no DSM is available for this lot, so there is no height above ground")
    if raster.vertical_accuracy_m is None:
        return _unknown(
            "the product's vertical accuracy is unknown (no figure in the catalogue or in the "
            "recorded product documentation), so a height would have no sigma"
        )
    inside = footprint_mask([footprint], raster)
    cells = int(inside.sum())
    if cells == 0:
        return _unknown("the footprint covers no cells of the height raster")
    values = raster.values[inside]
    valid = np.isfinite(values)
    missing = cells - int(valid.sum())
    if valid.sum() < MIN_VALID_FRACTION * cells:
        return _unknown(
            f"only {int(valid.sum())} of {cells} footprint cells have data", cells, missing
        )
    heights = values[valid]
    lower, upper = np.percentile(heights, [PERCENTILE_LOWER, PERCENTILE_UPPER], method="linear")
    return BuildingHeight(
        status="inferred",
        basis=BASIS,
        lower_roof_m=float(lower),
        upper_roof_m=float(upper),
        median_m=float(np.median(heights)),
        max_m=float(heights.max()),
        sigma_v_m=height_sigma_m(raster.vertical_accuracy_m, raster.cell_m),
        cells=cells,
        missing_cells=missing,
    )


def tree_search_area(
    raster: HeightRaster,
    parcel: BaseGeometry,
    ground_status: np.ndarray,
    ground_transform: Affine,
) -> np.ndarray:
    """Native cells whose centre is on the parcel plus TREE_PARCEL_BUFFER_M (EPSG:2955 parcel)
    and on a cell of the accepted ground grid that has data (status above 0)."""
    area = _in_raster_crs(parcel.buffer(TREE_PARCEL_BUFFER_M), raster)
    on_parcel = geometry_mask(
        [area.__geo_interface__],
        out_shape=raster.values.shape,
        transform=raster.transform,
        invert=True,
    )
    rows, cols = np.indices(raster.values.shape)
    xs, ys = raster.transform @ (cols + 0.5, rows + 0.5)
    if raster.epsg != int(WORKING_CRS.split(":")[1]):
        xs, ys = get_transformer(f"EPSG:{raster.epsg}", WORKING_CRS).transform(
            xs, ys, errcheck=True
        )
    ground_col, ground_row = ~ground_transform @ (xs, ys)
    ground_col, ground_row = np.floor(ground_col).astype(int), np.floor(ground_row).astype(int)
    height, width = ground_status.shape
    inside = (ground_col >= 0) & (ground_col < width) & (ground_row >= 0) & (ground_row < height)
    covered = np.zeros(raster.values.shape, dtype=bool)
    covered[inside] = ground_status[ground_row[inside], ground_col[inside]] > 0
    return on_parcel & covered


def tree_candidates(
    raster: HeightRaster,
    mask: np.ndarray,
    min_h: float = MIN_TREE_HEIGHT_M,
    *,
    allowed: np.ndarray | None = None,
) -> list[TreeCandidate]:
    """Local maxima of height at least ``min_h`` that are not on or beside a footprint.

    ``mask`` is True inside footprints (see ``footprint_mask``). ``allowed`` limits where a peak
    may be (see ``tree_search_area``); None allows the whole raster. A peak whose search window
    reaches the raster edge or a cell without data is dropped: its crown may be cut, so its
    top is unknown. These are candidates, not a tree inventory: the user confirms or removes
    each one.
    """
    accuracy = raster.vertical_accuracy_m
    if accuracy is None:
        raise ValueError("tree heights need the product's vertical accuracy; it is unknown")
    if mask.shape != raster.values.shape:
        raise ValueError("footprint mask and height raster differ in shape")
    cell = raster.cell_m
    margin = math.ceil(FOOTPRINT_EXCLUSION_M / cell)
    excluded = ndimage.binary_dilation(mask, structure=np.ones((3, 3), bool), iterations=margin)
    if allowed is not None and allowed.shape != raster.values.shape:
        raise ValueError("search area and height raster differ in shape")
    finite = np.isfinite(raster.values)
    height = np.where(finite & ~excluded, raster.values, -np.inf)
    # Missing data and the raster edge count as higher than any peak, so no peak can sit within
    # the window of either (the footprint cells stay at -inf: a tree beside a roof is a peak).
    blocked = np.where(finite, height, np.inf)
    size = 2 * math.ceil(TREE_WINDOW_RADIUS_M / cell) + 1
    peaks = (height == ndimage.maximum_filter(blocked, size=size, mode="constant", cval=np.inf)) & (
        height >= min_h
    )
    if allowed is not None:
        peaks &= allowed
    labels, count = ndimage.label(peaks, structure=np.ones((3, 3), bool))
    if count == 0:
        return []
    index = np.arange(1, count + 1)
    centres = ndimage.center_of_mass(peaks, labels, index)
    tops = ndimage.maximum(height, labels, index)
    # Each cell belongs to its nearest peak cell; its crown is the cells near that peak that
    # are at least CROWN_HEIGHT_FRACTION of its height.
    distance, (near_r, near_c) = ndimage.distance_transform_edt(labels == 0, return_indices=True)
    owner = labels[near_r, near_c]
    near = distance * cell <= MAX_CROWN_RADIUS_M
    sigma = height_sigma_m(accuracy, cell)
    to_working = None
    if raster.epsg != int(WORKING_CRS.split(":")[1]):
        to_working = get_transformer(f"EPSG:{raster.epsg}", WORKING_CRS)
    found = []
    for label, (row, col), top in zip(index, centres, tops, strict=True):
        crown = near & (owner == label) & (height >= CROWN_HEIGHT_FRACTION * top)
        x, y = raster.transform @ (col + 0.5, row + 0.5)
        if to_working is not None:
            x, y = to_working.transform(x, y, errcheck=True)
        found.append(
            TreeCandidate(
                x=float(x),
                y=float(y),
                height_m=float(top),
                crown_radius_m=math.sqrt(int(crown.sum()) * cell * cell / math.pi),
                sigma_v_m=sigma,
            )
        )
    return found


def read_height_raster(directory: Path, vertical_accuracy_m: float | None) -> HeightRaster:
    """DSM minus DTM on the native grid of an observation bundle (both from one pair)."""
    with (
        rasterio.open(directory / "dtm-native.tif") as dtm,
        rasterio.open(directory / "dsm-native.tif") as dsm,
    ):
        if (dtm.transform, dtm.shape, dtm.crs) != (dsm.transform, dsm.shape, dsm.crs):
            raise ValueError("paired native DTM and DSM are not on the same grid")
        lower, upper = dtm.read(1).astype("float64"), dsm.read(1).astype("float64")
        valid = (
            np.isfinite(lower) & np.isfinite(upper) & (lower != dtm.nodata) & (upper != dsm.nodata)
        )
        epsg = dtm.crs.to_epsg()
        if epsg is None:
            raise ValueError("paired native rasters have no EPSG code")
        return HeightRaster(
            values=np.where(valid, upper - lower, np.nan),
            transform=dtm.transform,
            epsg=epsg,
            vertical_accuracy_m=vertical_accuracy_m,
        )


__all__ = [
    "BASIS",
    "TREE_BASIS",
    "BuildingHeight",
    "HeightRaster",
    "TreeCandidate",
    "building_heights",
    "footprint_mask",
    "height_sigma_m",
    "read_height_raster",
    "tree_candidates",
]
