"""CRS constants, vertical-datum guard and transforms. See docs/adr/0002."""

from collections.abc import Iterable
from enum import StrEnum
from functools import cache

import numpy as np
import shapely
from pyproj import CRS, Transformer
from shapely.geometry.base import BaseGeometry

WORKING_CRS = "EPSG:2955"  # NAD83(CSRS) / UTM zone 11N
NAD83_CSRS_GEOGRAPHIC = "EPSG:4617"
WGS84 = "EPSG:4326"


class VerticalDatum(StrEnum):
    CGVD2013 = "CGVD2013"
    CGVD28 = "CGVD28"


WORKING_VDATUM = VerticalDatum.CGVD2013
_DATUM_VALUES = {d.value for d in VerticalDatum}

# Vertical CRS EPSG codes -> datum. CGG2013 and CGG2013a are the same datum with
# different geoid-model realisations (cm-level); both are treated as CGVD2013. See ADR 0002.
_VERTICAL_EPSG = {
    6647: VerticalDatum.CGVD2013,
    9245: VerticalDatum.CGVD2013,
    5713: VerticalDatum.CGVD28,
}


def vertical_datum_from_crs(crs: str | CRS) -> VerticalDatum:
    """Map a vertical CRS (e.g. from GDAL metadata) to a datum, or refuse."""
    epsg = CRS.from_user_input(crs).to_epsg()
    if epsg not in _VERTICAL_EPSG:
        raise DatumMismatchError(f"unknown vertical CRS {crs!r} (EPSG {epsg})")
    return _VERTICAL_EPSG[epsg]


class DatumMismatchError(ValueError):
    """Raised when vertical datums are mixed, unknown, or not the working datum."""


def require_single_datum(datums: Iterable[str]) -> VerticalDatum:
    """Return the one shared datum, which must be the working datum, else refuse."""
    if isinstance(datums, str):
        raise TypeError("pass a list of datum names, not a string")
    seen = set(datums)
    if not seen:
        raise DatumMismatchError("no vertical datum declared; refusing to guess")
    unknown = sorted(d for d in seen if d not in _DATUM_VALUES)
    if unknown:
        raise DatumMismatchError(f"unknown vertical datum(s): {unknown}")
    if len(seen) > 1:
        raise DatumMismatchError(
            f"mixed vertical datums {sorted(seen)}; convert explicitly to {WORKING_VDATUM}"
        )
    (only,) = seen
    datum = VerticalDatum(only)
    if datum is not WORKING_VDATUM:
        raise DatumMismatchError(f"input is {datum}; working datum is {WORKING_VDATUM}")
    return datum


@cache
def _transformer(src: str, dst: str) -> Transformer:
    # No ballpark fallback: a missing NRCan grid must raise, not silently shift by up to 5 m.
    return Transformer.from_crs(src, dst, always_xy=True, allow_ballpark=False)


def to_working_crs(x: float, y: float, src: str) -> tuple[float, float]:
    """Transform one point (x/lon, y/lat order) to EPSG:2955 in double precision.

    ``src`` is required: WGS84 and NAD83(CSRS) differ by about 1 m in Calgary.
    """
    return _transformer(src, WORKING_CRS).transform(x, y, errcheck=True)


def transform_geometry[G: BaseGeometry](geom: G, src: str) -> G:
    """Transform a shapely geometry to EPSG:2955 (x/lon, y/lat order)."""
    t = _transformer(src, WORKING_CRS)

    def fn(coords: np.ndarray) -> np.ndarray:
        x, y = t.transform(coords[:, 0], coords[:, 1], errcheck=True)
        return np.column_stack([x, y])

    return shapely.transform(geom, fn)


def declared_vertical_datum(crs: str | CRS) -> VerticalDatum | None:
    """Vertical datum declared by a compound CRS, or None if the CRS is 2D only."""
    c = CRS.from_user_input(crs)
    if not c.is_compound:
        return None
    for sub in c.sub_crs_list:
        if sub.is_vertical:
            return vertical_datum_from_crs(sub)
    return None


def transform_bounds(
    bounds: tuple[float, float, float, float], src: str, dst: str
) -> tuple[float, float, float, float]:
    """Transform a bounding box (densified edges) between CRSs, double precision."""
    return _transformer(src, dst).transform_bounds(*bounds, densify_pts=21, errcheck=True)


def reproject_geometry[G: BaseGeometry](geom: G, src: str, dst: str) -> G:
    """Transform a shapely geometry between any two CRSs (x/lon, y/lat order)."""
    t = _transformer(src, dst)

    def fn(coords: np.ndarray) -> np.ndarray:
        x, y = t.transform(coords[:, 0], coords[:, 1], errcheck=True)
        return np.column_stack([x, y])

    return shapely.transform(geom, fn)


def get_transformer(src: str, dst: str) -> Transformer:
    """Cached always_xy transformer without ballpark fallback."""
    return _transformer(src, dst)


def cgvd28_to_cgvd2013(
    x: np.ndarray, y: np.ndarray, z: np.ndarray, src_crs: str = "EPSG:3776"
) -> np.ndarray:
    """CGVD28 heights to CGVD2013(CGG2013a) with NRCan's grids, for points in ``src_crs``.

    Only the returned heights are used. The operation runs through NAD83(CSRS); its horizontal
    half for original-NAD83 input is a null shift (a metre-level offset changes the height
    correction by well under a millimetre), so that part may be a ballpark. The VERTICAL part must
    use the grids: an operation described as a "ballpark vertical transformation" is refused.
    Needs ``slopepack.grids``; raises if the grids are missing or the shift would be zero.
    """
    from pyproj.transformer import TransformerGroup

    from slopepack import grids

    grids.use()
    group = TransformerGroup(f"{src_crs}+5713", "EPSG:2955+6647", always_xy=True)
    usable = [t for t in group.transformers if "ballpark vertical" not in t.description.lower()]
    if not usable:
        raise DatumMismatchError("no grid-based CGVD28 to CGVD2013 operation is available")
    _, _, out = usable[0].transform(x, y, z, errcheck=True)
    out = np.asarray(out, dtype="float64")
    if not np.any(np.isfinite(out - z) & (np.abs(out - z) > 1e-6)):
        raise DatumMismatchError("CGVD28 to CGVD2013 gave no change: the grid was not applied")
    return out
