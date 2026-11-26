"""CRS constants, vertical-datum guard and transforms. See docs/adr/0002."""

from collections.abc import Iterable
from enum import StrEnum
from functools import cache

from pyproj import Transformer

WORKING_CRS = "EPSG:2955"  # NAD83(CSRS) / UTM zone 11N
NAD83_CSRS_GEOGRAPHIC = "EPSG:4617"
WGS84 = "EPSG:4326"


class VerticalDatum(StrEnum):
    CGVD2013 = "CGVD2013"
    CGVD28 = "CGVD28"


WORKING_VDATUM = VerticalDatum.CGVD2013


class DatumMismatchError(ValueError):
    """Raised when vertical datums are mixed, unknown, or not the working datum."""


def require_single_datum(datums: Iterable[str]) -> VerticalDatum:
    """Return the one shared datum, which must be the working datum, else refuse."""
    seen = set(datums)
    if not seen:
        raise DatumMismatchError("no vertical datum declared; refusing to guess")
    unknown = sorted(d for d in seen if d not in VerticalDatum.__members__)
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
    return Transformer.from_crs(src, dst, always_xy=True)


def to_working_crs(x: float, y: float, src: str) -> tuple[float, float]:
    """Transform one point (x/lon, y/lat order) to EPSG:2955 in double precision.

    ``src`` is required: WGS84 and NAD83(CSRS) differ by about 1 m in Calgary.
    """
    return _transformer(src, WORKING_CRS).transform(x, y)
