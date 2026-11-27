"""pack.json schema (viewer input). Coordinates are local metres relative to ``origin``;
heights are absolute (CGVD2013) in vectors and relative to ``origin.h`` in the heightfield."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from slopepack.provenance import Provenance

Point = tuple[float, float]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Origin(_M):
    e: float  # EPSG:2955 easting, whole metres (float64 in JSON)
    n: float
    h: float  # CGVD2013 height, whole metres
    crs: Literal["EPSG:2955"] = "EPSG:2955"
    vdatum: Literal["CGVD2013"] = "CGVD2013"
    method: str


class BufferView(_M):
    name: str
    dtype: Literal["float32", "uint8"]
    offset: int  # bytes into terrain.bin, always a multiple of 4
    length: int  # element count


class Heightfield(_M):
    width: int
    height: int
    cell_m: float
    x0: float  # local x of the north-west cell centre
    y0: float  # local y of the north-west cell centre
    nodata: Literal["NaN"] = "NaN"  # float buffers use NaN; status 0 = outside
    buffers: list[BufferView]


class ContourLine(_M):
    elev: float  # absolute height, metres
    interval_m: float
    index: bool
    status: Literal["measured", "inferred"]
    prov: str  # "<layer>.<class>" key into `provenance`
    line: list[Point]


class Spot(_M):
    kind: Literal["parcel_corner", "house_corner", "high", "low"]
    x: float
    y: float
    h: float  # absolute height, metres
    sigma_v_m: float
    status: Literal["measured", "inferred"]
    prov: str


class PolygonLayer(_M):
    rings: list[list[Point]]
    kind: str | None = None
    area_m2: float | None = None


class Layers(_M):
    contours: list[ContourLine]
    spots: list[Spot]
    parcel: PolygonLayer
    footprints: list[PolygonLayer]


class Site(_M):
    name: str
    address: str | None
    roll_number: str | None
    dls: dict[str, str]


class Pack(_M):
    version: Literal[1] = 1
    origin: Origin
    heightfield: Heightfield
    layers: Layers
    site: Site
    provenance: dict[str, dict[str, Provenance]]
