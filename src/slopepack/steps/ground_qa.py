"""ground_qa: measure the federal DTM against the lot's accepted City ground on bare ground only.

Reads the accepted ground (work/dem.tif, City 20 cm, converted CGVD28 to CGVD2013 by clip) and
the federal bundle that `surfaces` wrote, and writes work/ground_qa.json: the median of
(federal DTM minus City ground), a robust spread and the cell count, with a provenance record.
It only reports. It changes no other step's output. See docs/adr/0028-ground-accuracy-qa.md.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import rasterio
from pydantic import BaseModel, ConfigDict, Field, model_validator
from rasterio.features import geometry_mask
from shapely.geometry import shape
from shapely.ops import unary_union

from slopepack.geodesy import WORKING_CRS, declared_vertical_datum, get_transformer
from slopepack.observation_schema import FILES, SurfaceObservations
from slopepack.project import Lock, LotPaths, atomic_write, fingerprint, hash_files
from slopepack.raster import NODATA
from slopepack.steps.clip import require_accepted_clip
from slopepack.steps.fuse import surface_inputs
from slopepack.steps.surfaces import read_surfaces

STEP = "ground_qa"
STEP_VERSION = 1  # bump when the algorithm or constants change, so the step reruns
OUTPUT = "ground_qa.json"
MEASURED_CELL = 1  # dem_mask.tif value of a measured (not inferred) cell
# Ground cells within this of a roofline are dropped (the footprint is a roofline whose position
# is uncertain by 2 m, and the federal DTM is interpolated under and beside buildings).
FOOTPRINT_EXCLUDE_MARGIN_M = 2.0
# A federal cell whose DSM stands more than this above its DTM is not bare (trees, cars, fences).
DSM_MINUS_DTM_MAX_M = 0.30
# Fewer bare cells than this cannot support a median and a robust spread.
MIN_BARE_CELLS = 30
# A federal cell needs at least this share of its nominal number of ground cells, all of them bare.
MIN_FILL = 0.9
# The mean of a federal cell's ground-cell centres must lie within this fraction of a federal cell
# of its centre. On a grid that is not aligned with ours the block is lopsided, and on a slope a
# lopsided mean is a biased value at the cell centre (bias = slope x centroid offset).
CENTROID_TOL_CELLS = 0.15
MAD_TO_SIGMA = 1.4826
CONVERSION_RECORD = "CGVD28 heights converted to CGVD2013"  # clip's method text (ADR 0028)
SIGMA_NOT_DERIVED = (
    "not derived: neighbouring cells share their errors, so sigma / sqrt(N) would be too small "
    "and no independent sample count is available; spread_m is the cell-to-cell scatter"
)
METHOD = (
    "federal DTM (CGVD2013, native 1 m grid) minus the accepted City ground (CGVD28 converted to "
    "CGVD2013 by clip), the ground block-averaged to the federal cell (full coverage only); bare "
    f"cells only: no ground cell within {FOOTPRINT_EXCLUDE_MARGIN_M:g} m of a footprint, none "
    f"inferred or masked, federal DSM minus DTM at most {DSM_MINUS_DTM_MAX_M:g} m; offset = "
    "median, spread = 1.4826 x MAD"
)


class GroundProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    method: str
    status: Literal["measured"]
    vdatum: Literal["CGVD2013"]
    crs: Literal["EPSG:2955"] = WORKING_CRS  # type: ignore[assignment]
    federal_project: str
    federal_acquired: str
    ground_project: str
    ground_acquired: str
    sigma_v_m: None = None  # always null: see sigma_v_note
    sigma_v_note: str


class GroundAccuracy(BaseModel):
    """status `measured` holds numbers and provenance; `unknown` holds a reason and nothing else."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    status: Literal["measured", "unknown"]
    reason: str | None = None
    offset_m: float | None = None
    spread_m: float | None = None
    n_cells: int | None = Field(None, ge=1)
    provenance: GroundProvenance | None = None
    parameters: dict[str, float | int] = {}

    @model_validator(mode="after")
    def _check(self) -> "GroundAccuracy":
        numbers = (self.offset_m, self.spread_m, self.n_cells, self.provenance)
        if self.status == "unknown":
            if not self.reason or any(v is not None for v in numbers):
                raise ValueError("an unknown result has a reason and no numbers")
        elif self.reason is not None or any(v is None for v in numbers):
            raise ValueError("a measured result has numbers and provenance, and no reason")
        return self


@dataclass(frozen=True)
class GroundQaRun:
    result: GroundAccuracy
    skipped: bool
    path: Path


def _parameters() -> dict[str, float | int]:
    return {
        "footprint_exclude_margin_m": FOOTPRINT_EXCLUDE_MARGIN_M,
        "dsm_minus_dtm_max_m": DSM_MINUS_DTM_MAX_M,
        "min_bare_cells": MIN_BARE_CELLS,
        "min_fill": MIN_FILL,
        "centroid_tol_cells": CENTROID_TOL_CELLS,
    }


def _unknown(reason: str) -> GroundAccuracy:
    return GroundAccuracy(status="unknown", reason=reason, parameters=_parameters())


def _datum_problem(lot: LotPaths, sources: dict) -> str | None:
    """Why the ground cannot be compared with a CGVD2013 surface, or None if its record is sound."""
    if sources.get("kind") != "city20":
        return (
            "the accepted ground is the federal DTM itself (or not the City 20 cm DEM), so "
            "comparing it with the federal DTM measures nothing"
        )
    sidecar = lot.work / "dem.tif.provenance.json"
    try:
        cells = json.loads(sidecar.read_text())["cells"]
        measured = cells["measured"]
    except (OSError, KeyError, ValueError) as error:
        return f"the ground's provenance record is unreadable ({error})"
    if (
        sources.get("vertical_datum") != "CGVD28"
        or measured.get("vdatum") != "CGVD2013"
        or CONVERSION_RECORD not in str(measured.get("method", ""))
    ):
        return (
            "the ground's datum record does not say its heights were converted from CGVD28 to "
            "CGVD2013, so it is not compared with the CGVD2013 federal DTM"
        )
    return None


def _read_bundle(
    surfaces: Path, ground_revision: str
) -> tuple[SurfaceObservations | None, str | None]:
    if not (surfaces / "observations.json").is_file():
        return None, f"no federal DTM/DSM bundle at {surfaces}; run `slopepack surfaces` first"
    problem = _federal_datum_problem(surfaces)
    if problem is not None:
        return None, problem
    try:
        return read_surfaces(surfaces, ground_revision), None
    except ValueError as error:
        return None, f"the federal bundle cannot be used: {error}"


def _federal_datum_problem(surfaces: Path) -> str | None:
    """Why a native federal raster is not CGVD2013, read from the raster itself, else None.

    A raster with no vertical CRS (2D only, as `surfaces` stores it) is the federal CGVD2013
    product by the bundle's receipt (`datum` is fixed to CGVD2013 in its schema).
    """
    for name in FILES[:2]:
        path = surfaces / name
        if not path.is_file():
            continue  # read_surfaces reports a missing file
        with rasterio.Env(GTIFF_REPORT_COMPD_CS="YES"), rasterio.open(path) as src:
            wkt = src.crs.to_wkt() if src.crs is not None else None
        if wkt is None:
            continue  # read_surfaces refuses a raster with no CRS
        try:
            datum = declared_vertical_datum(wkt)
        except ValueError as error:
            return f"{name} declares a vertical datum that is not recognised: {error}"
        if datum is not None and datum.value != "CGVD2013":
            return (
                f"{name} declares {datum.value}, not CGVD2013; it is not compared with the ground"
            )
    return None


def _input_files(lot: LotPaths, surfaces: Path, ground: tuple[Path, Path, Path]) -> list[Path]:
    files = [*ground, lot.work / "dem_sources.json", lot.work / "site.json"]
    for name in ("observations.json", FILES[0], FILES[1]):
        if (surfaces / name).is_file():
            files.append(surfaces / name)
    return files


def block_means(
    ground: np.ndarray,
    good: np.ndarray,
    ground_transform: rasterio.Affine,
    native_transform: rasterio.Affine,
    native_shape: tuple[int, int],
    native_epsg: int,
    native_res_m: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Mean of the good ground cells in each federal cell, and whether that cell is fully covered.

    A ground cell belongs to the federal cell that contains its centre. A federal cell is covered
    when every ground cell of that cell is good, there are at least MIN_FILL of the nominal number
    of them, and its four corners lie inside the ground raster. Means are in double precision.
    """
    rows, cols = np.indices(ground.shape)
    xs, ys = ground_transform @ (cols + 0.5, rows + 0.5)
    if native_epsg != 2955:
        xs, ys = get_transformer(WORKING_CRS, f"EPSG:{native_epsg}").transform(
            xs, ys, errcheck=True
        )
    fc, fr = ~native_transform @ (xs, ys)
    ci, ri = np.floor(fc).astype(int), np.floor(fr).astype(int)
    height, width = native_shape
    inside = (ci >= 0) & (ci < width) & (ri >= 0) & (ri < height)
    flat = (ri * width + ci)[inside]
    size = height * width
    total = np.bincount(flat, minlength=size)
    keep = good[inside]
    count = np.bincount(flat[keep], minlength=size)
    summed = np.bincount(flat[keep], weights=ground[inside][keep].astype("float64"), minlength=size)
    cx = np.bincount(flat[keep], weights=(fc - ci)[inside][keep], minlength=size)
    cy = np.bincount(flat[keep], weights=(fr - ri)[inside][keep], minlength=size)
    nominal = (native_res_m / abs(ground_transform.a)) ** 2
    covered = (count == total) & (count >= math.ceil(MIN_FILL * nominal)) & (count > 0)
    safe = np.maximum(count, 1)
    covered &= np.hypot(cx / safe - 0.5, cy / safe - 0.5) <= CENTROID_TOL_CELLS
    covered &= _corners_inside(
        covered, native_transform, native_shape, native_epsg, ground, ground_transform
    )
    mean = np.full(size, np.nan)
    mean[covered] = summed[covered] / count[covered]
    return mean.reshape(native_shape), covered.reshape(native_shape)


def _corners_inside(
    candidate: np.ndarray,
    native_transform: rasterio.Affine,
    native_shape: tuple[int, int],
    native_epsg: int,
    ground: np.ndarray,
    ground_transform: rasterio.Affine,
) -> np.ndarray:
    """True where all four corners of a candidate federal cell lie inside the ground raster."""
    width = native_shape[1]
    idx = np.flatnonzero(candidate)
    r, c = np.divmod(idx, width)
    out = np.zeros(candidate.shape, dtype=bool)
    ok = np.ones(idx.shape, dtype=bool)
    to_work = None if native_epsg == 2955 else get_transformer(f"EPSG:{native_epsg}", WORKING_CRS)
    for dc, dr in ((0, 0), (1, 0), (0, 1), (1, 1)):
        x, y = native_transform @ (c + dc, r + dr)
        if to_work is not None:
            x, y = to_work.transform(x, y, errcheck=True)
        gc, gr = ~ground_transform @ (x, y)
        ok &= (gc >= 0) & (gc <= ground.shape[1]) & (gr >= 0) & (gr <= ground.shape[0])
    out[idx[ok]] = True
    return out


def _measure(
    lot: LotPaths, surfaces: Path, receipt: SurfaceObservations, sources: dict
) -> GroundAccuracy:
    with rasterio.open(lot.work / "dem.tif") as dem, rasterio.open(lot.work / "dem_mask.tif") as m:
        ground = dem.read(1).astype("float64")
        mask, g_tf = m.read(1), dem.transform
    footprints = json.loads((lot.work / "site.json").read_text())["footprints"]
    good = (ground != NODATA) & np.isfinite(ground) & (mask == MEASURED_CELL)
    if footprints:
        zone = unary_union([shape(f["geometry"]) for f in footprints]).buffer(
            FOOTPRINT_EXCLUDE_MARGIN_M
        )
        good &= ~geometry_mask([zone], ground.shape, g_tf, invert=True)
    with rasterio.open(surfaces / FILES[0]) as lo, rasterio.open(surfaces / FILES[1]) as hi:
        dtm, dsm = lo.read(1).astype("float64"), hi.read(1).astype("float64")
        n_tf, n_nodata, n_res = lo.transform, lo.nodata, lo.res[0]
        d_nodata = hi.nodata
    mean, covered = block_means(ground, good, g_tf, n_tf, dtm.shape, receipt.source_epsg, n_res)
    federal_ok = np.isfinite(dtm) & np.isfinite(dsm) & (dtm != n_nodata) & (dsm != d_nodata)
    bare = covered & federal_ok & ((dsm - dtm) <= DSM_MINUS_DTM_MAX_M)
    n = int(bare.sum())
    if n < MIN_BARE_CELLS:
        return _unknown(
            f"only {n} bare federal cells have full ground coverage; at least {MIN_BARE_CELLS} "
            "are needed"
        )
    diff = dtm[bare] - mean[bare]
    offset = float(np.median(diff))
    spread = float(MAD_TO_SIGMA * np.median(np.abs(diff - offset)))
    selected = sources["selected"]
    return GroundAccuracy(
        status="measured",
        offset_m=round(offset, 3),
        spread_m=round(spread, 3),
        n_cells=n,
        parameters=_parameters(),
        provenance=GroundProvenance(
            source=f"HRDEM DTM {receipt.project} minus City of Calgary DEM 20 cm {selected['id']}",
            method=METHOD,
            status="measured",
            vdatum="CGVD2013",
            federal_project=receipt.project,
            federal_acquired=str(receipt.acquisition),
            ground_project=selected["id"],
            ground_acquired=str(selected["acquired"]),
            sigma_v_note=SIGMA_NOT_DERIVED,
        ),
    )


def ground_qa(lot: LotPaths, surfaces: Path) -> GroundQaRun:
    """Measure the federal DTM against the accepted ground; skipped when nothing changed."""
    accepted = surface_inputs(lot, False)
    require_accepted_clip(lot, accepted)
    out = lot.work / OUTPUT
    inputs = _input_files(lot, surfaces, accepted)
    params = {
        "step": STEP,
        "version": STEP_VERSION,
        "surfaces": str(surfaces.resolve()),
        **_parameters(),
    }
    fp = fingerprint(inputs, params, lot.root)
    lock = Lock(lot.lock)
    if not lock.is_stale(STEP, fp, [out]):
        return GroundQaRun(GroundAccuracy.model_validate_json(out.read_text()), True, out)
    lock.invalidate(STEP)
    out.unlink(missing_ok=True)
    sources = json.loads((lot.work / "dem_sources.json").read_text())
    result: GroundAccuracy
    problem = _datum_problem(lot, sources)
    if problem is not None:
        result = _unknown(problem)
    else:
        receipt, why = _read_bundle(surfaces, hash_files(accepted, lot.root))
        result = (
            _unknown(why) if receipt is None or why else _measure(lot, surfaces, receipt, sources)
        )
    atomic_write(out, result.model_dump_json(indent=2))
    lock.record(STEP, fp, [out])
    return GroundQaRun(result, False, out)
