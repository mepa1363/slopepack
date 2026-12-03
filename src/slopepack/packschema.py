"""pack.json schema (viewer input). Coordinates are local metres relative to ``origin``;
heights are absolute (CGVD2013) in vectors and relative to ``origin.h`` in the heightfield."""

from datetime import date
from math import hypot
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from slopepack.checkschema import ChecksDoc
from slopepack.observation_schema import SurfaceObservations
from slopepack.provenance import Provenance

Point = tuple[float, float]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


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
    encoding: Literal["raw", "gzip"] = "raw"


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
    polygons: list[list[list[Point]]]  # polygons, each [exterior, hole, ...]
    kind: str | None = None
    area_m2: float | None = None


class Layers(_M):
    contours: list[ContourLine]
    spots: list[Spot]
    parcel: PolygonLayer
    footprints: list[PolygonLayer]


class PackTerrace(_M):
    id: str
    level_m: float  # absolute CGVD2013 height, like contours and spots
    surface: str
    polygons: list[list[list[Point]]]


class PackWall(_M):
    id: str
    type: str
    coords: list[Point]  # local metres
    samples: list[tuple[float, float | None, float | None]]  # chainage, height, sigma


class PackOption(_M):
    option: Literal["A", "B", "C"]
    terraces: list[PackTerrace]
    walls: list[PackWall]


class PackKeep(_M):
    id: str
    kind: str
    polygons: list[list[list[Point]]]


class Site(_M):
    name: str
    address: str | None
    roll_number: str | None
    dls: dict[str, str]


class ClassBuffer(_M):
    """Which heightfield buffer says whether a cell is measured or inferred for a layer."""

    buffer: Literal["status", "derive_status", "flow_status"]
    values: dict[str, int]  # class name -> value in that buffer


MAX_PREVIEW_POINTS = 30_000


class AlignmentScan(_M):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    points: list[tuple[float, float, float]] = Field(min_length=3, max_length=MAX_PREVIEW_POINTS)
    frame: Literal["metric-z-up"] = "metric-z-up"
    input_up_axis: Literal["Y", "Z"]
    source: str
    acquired: str
    status: Literal["measured"] = "measured"
    sigma_v_m: float = Field(gt=0)
    sigma_h_m: float = Field(gt=0)
    method: str
    rms_limit_m: float = Field(gt=0)


class FittedScanPose(_M):
    """The four solved parameters: world easting, northing, height and heading. No scale or tilt."""

    x: float
    y: float
    z: float
    heading_deg: float


class FittedScan(_M):
    """A scan placed by the 4-parameter fit (ADR 0012), in the pack-local metre frame."""

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    points: list[tuple[float, float, float]] = Field(min_length=3, max_length=MAX_PREVIEW_POINTS)
    frame: Literal["pack-local"] = "pack-local"
    status: Literal["measured"] = "measured"
    source: str
    acquired: str
    sigma_v_m: float = Field(gt=0)
    sigma_h_m: float | None = Field(gt=0)  # None: the reference horizontal sigma is unknown
    parameters: FittedScanPose
    registration_rms_m: float = Field(ge=0)
    independent_accuracy_status: Literal["pass", "unknown"]
    method: str


class ExplorationLayout(_M):
    """Curated draft objects in the existing pack's local metric frame."""

    source: str = Field(min_length=1)
    date: date
    deck_start: Point
    direction: Point
    width_m: float = Field(gt=0)
    extended_depth_m: float = Field(ge=1)
    hybrid_depth_m: float = Field(ge=1)
    planting: tuple[float, float, float, float]
    play: tuple[float, float, float, float]
    route: list[Point] = Field(min_length=2)

    @model_validator(mode="after")
    def _dimensions(self) -> "ExplorationLayout":
        if abs(hypot(*self.direction) - 1) > 1e-6:
            raise ValueError("exploration direction must be a unit vector")
        if self.hybrid_depth_m > self.extended_depth_m:
            raise ValueError("hybrid depth exceeds extended deck depth")
        if any(v * 2 != round(v * 2) for v in (self.hybrid_depth_m, self.extended_depth_m)):
            raise ValueError("exploration depths must use half-metre increments")
        for x0, y0, x1, y1 in (self.planting, self.play):
            if x0 >= x1 or y0 >= y1:
                raise ValueError("exploration areas must have ordered, positive bounds")
        return self


class PackEave(_M):
    """An eave height the homeowner confirmed. The screen shows it instead of the p25 lower roof
    (which is not the eave); the estimate stays in the record. The sigma is an assumed constant,
    not a measurement."""

    value_m: float  # above the accepted ground
    sigma_v_m: float = Field(gt=0)
    status: Literal["user-confirmed"] = "user-confirmed"
    confirmed: date  # YYYY-MM-DD
    estimate_m: float  # the inferred lower roof (p25) shown instead of this before confirming
    prov: str  # "structures.eave"


class PackUnappliedEave(_M):
    """A stored eave confirmation that matches no building with an estimate in this pack."""

    height_m: float
    confirmed: date


class PackBuilding(_M):
    """Height of one City footprint above the accepted ground (ADR 0022)."""

    footprint: int = Field(ge=0)  # index into layers.footprints
    status: Literal["inferred", "unknown"]
    basis: str
    reason: str | None = None  # why the heights are unknown
    lower_roof_m: float | None = None  # p25 of height inside the footprint
    upper_roof_m: float | None = None  # p95
    median_m: float | None = None  # context only
    max_m: float | None = None  # context only
    sigma_v_m: float | None = None
    cells: int = Field(ge=0)
    missing_cells: int = Field(ge=0)
    prov: str | None = None  # "structures.building"
    eave: PackEave | None = None  # set only when the user confirmed an eave height
    fingerprint: str | None = None  # shape-and-place id of the footprint (eave confirmations)

    @model_validator(mode="after")
    def _status_matches_numbers(self) -> "PackBuilding":
        numbers = (self.lower_roof_m, self.upper_roof_m, self.median_m, self.max_m, self.sigma_v_m)
        if self.status == "inferred":
            if any(v is None for v in numbers) or self.prov is None or self.reason is not None:
                raise ValueError("an inferred building needs its heights, sigma and provenance")
        elif (
            any(v is not None for v in numbers)
            or self.prov is not None
            or self.eave is not None
            or not self.reason
        ):
            raise ValueError("an unknown building has a reason and no numbers")
        return self


class PackTree(_M):
    """A tree candidate: a local maximum of height, to be confirmed or removed by the user."""

    x: float  # local metres
    y: float
    height_m: float  # above the accepted ground
    crown_radius_m: float
    sigma_v_m: float
    # inferred: found in the surface model; user-confirmed or removed: the homeowner's decision
    status: Literal["inferred", "user-confirmed", "removed"] = "inferred"
    prov: str  # "structures.tree", or "structures.tree_confirmed" once confirmed
    fingerprint: str | None = None  # place id of the candidate (tree decisions)
    outside_parcel_m: float | None = None  # centre's distance outside the parcel; None if inside
    parcel_sigma_h_m: float | None = None  # the parcel line's horizontal sigma (None: not recorded)
    decided: date | None = None  # when the homeowner confirmed or removed it


class PackUnappliedTree(_M):
    """A stored tree decision that matches no candidate in this pack."""

    fingerprint: str
    status: Literal["user-confirmed", "removed"]
    decided: date


class PackFence(_M):
    id: str
    coords: list[Point]  # local metres
    height_m: float | None = None
    sigma_v_m: float | None = Field(None, gt=0)  # required with a user-confirmed height
    dated: date | None = None  # when the height was recorded; required if user-confirmed
    status: Literal["inferred", "user-confirmed", "designed"]
    prov: str

    @model_validator(mode="after")
    def _confirmed_fence_is_complete(self) -> "PackFence":
        if self.status == "user-confirmed" and (
            self.height_m is None or self.sigma_v_m is None or self.dated is None
        ):
            raise ValueError("a user-confirmed fence needs its height, sigma and date")
        return self


class Structures(_M):
    """House massing and tree candidates, as heights over the accepted ground."""

    status: Literal["inferred", "unknown"]
    reason: str | None = None
    project: str  # the federal pair the heights come from
    acquired: str  # acquisition date of the pair, YYYY-MM-DD
    vertical_accuracy_m: float | None = None  # the figure sigma is built from, if any
    vertical_accuracy_source: str | None = None
    ground_acquired: str | None = None  # acquisition of the accepted ground, as recorded
    stale: bool = False  # the ground is newer than the heights
    note: str | None = None
    unapplied_eaves: list[PackUnappliedEave] = []  # stored confirmations that matched nothing
    unapplied_trees: list[PackUnappliedTree] = []  # stored tree decisions that matched nothing
    height_reference: Literal["accepted-ground"] = "accepted-ground"
    buildings: list[PackBuilding] = []
    trees: list[PackTree] = []
    fences: list[PackFence] = []  # no source yet (docs/HOMEOWNER_PLAN.md P1)

    @model_validator(mode="after")
    def _unknown_holds_nothing(self) -> "Structures":
        if self.status == "unknown" and (
            not self.reason or self.buildings or self.trees or self.fences
        ):
            raise ValueError("unknown structures need a reason and hold no buildings or trees")
        if self.status == "inferred" and self.reason is not None:
            raise ValueError("inferred structures carry no reason")
        return self


class Pack(_M):
    version: Literal[1] = 1
    origin: Origin
    heightfield: Heightfield
    layers: Layers
    site: Site
    options: list[PackOption] = []
    keep: list[PackKeep] = []
    checks: ChecksDoc | None = None  # the full checks.json, shown as the comparison table
    provenance: dict[str, dict[str, Provenance]]
    class_buffers: dict[str, ClassBuffer]  # raster layer -> its class buffer
    alignment_scan: AlignmentScan | None = None
    fitted_scan: FittedScan | None = None
    exploration: ExplorationLayout | None = None
    observations: SurfaceObservations | None = None
    structures: Structures | None = None

    @model_validator(mode="after")
    def _provenance_is_complete(self) -> "Pack":
        for need in ("dem", "parcel"):
            if need not in self.provenance:
                raise ValueError(f"provenance for {need!r} is missing")
        if self.layers.footprints and "footprints" not in self.provenance:
            raise ValueError("provenance for 'footprints' is missing")
        for item in (*self.layers.contours, *self.layers.spots):
            layer, _, cls = item.prov.partition(".")
            if cls not in self.provenance.get(layer, {}):
                raise ValueError(f"prov key {item.prov!r} does not resolve")
        if self.structures is not None:
            self._structures_have_provenance(self.structures)
        buffers = {b.name for b in self.heightfield.buffers}
        for layer, cb in self.class_buffers.items():
            if layer not in self.provenance or cb.buffer not in buffers:
                raise ValueError(f"class buffer for {layer!r} points at nothing")
        return self

    def _structures_have_provenance(self, structures: Structures) -> None:
        records = self.provenance.get("structures", {})
        eaves = [b.eave for b in structures.buildings if b.eave is not None]
        for item in (*structures.buildings, *structures.trees, *structures.fences, *eaves):
            if item.prov is None:
                continue
            layer, _, cls = item.prov.partition(".")
            if layer != "structures" or cls not in records:
                raise ValueError(f"prov key {item.prov!r} does not resolve")
        if structures.buildings and any(
            b.footprint >= len(self.layers.footprints) for b in structures.buildings
        ):
            raise ValueError("a building points at a footprint that does not exist")
