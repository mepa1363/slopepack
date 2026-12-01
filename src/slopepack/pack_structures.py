"""Build the pack's `structures` section from an observation bundle (ADR 0022)."""

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from affine import Affine
from pydantic import BaseModel, ConfigDict
from rasterio.errors import RasterioError
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from slopepack.geodesy import WORKING_CRS
from slopepack.observation_schema import SurfaceObservations
from slopepack.packschema import PackBuilding, PackEave, PackTree, Structures
from slopepack.project import atomic_write
from slopepack.provenance import Provenance, Status
from slopepack.sources.hrdem import COLLECTION
from slopepack.structures import (
    BASIS,
    EDGE_MIXING_PITCH,
    TREE_BASIS,
    HeightRaster,
    building_heights,
    footprint_mask,
    height_sigma_m,
    read_height_raster,
    tree_candidates,
    tree_search_area,
)

SOURCE = f"HRDEM DSM minus DTM, one federal pair (NRCan CanElevation, {COLLECTION})"
NO_ACCURACY = (
    "the vertical accuracy of this federal project is not recorded (the catalogue has no "
    "figure), so heights would have no sigma"
)


# The homeowner's confirmed eave height (P1b). The file sits in the lot folder and is an input of
# the package step, so changing it rebuilds the pack.
EAVE_FILE = "eave.json"
# ASSUMED, not measured: how far a homeowner's own reading of the eave (a tape from the ground,
# or a ladder) may be off. 0.1 m is an owner-level guess for a careful reading; a tape or scan
# check would replace it. It is why the confirmed value has `sigma_from: assumed`.
USER_EAVE_SIGMA_M = 0.1
# Plausible eave heights for a house: below the lower bound is not a house eave, above the upper is
# more than a four-storey eave. Outside this range the input is a typo, so it is refused.
MIN_EAVE_M, MAX_EAVE_M = 1.5, 15.0
EAVE_METHOD = (
    "Eave height typed by the homeowner in Studio as the height of the eave above the accepted "
    f"ground. sigma {USER_EAVE_SIGMA_M:g} m is assumed for a careful reading, not measured."
)


class EaveConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    height_m: float
    confirmed: str  # YYYY-MM-DD


def read_eave_confirmations(root: Path) -> dict[int, EaveConfirmation]:
    """Confirmed eave heights by footprint index. A damaged file raises (no silent fallback)."""
    path = root / EAVE_FILE
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {
        int(index): EaveConfirmation.model_validate(value)
        for index, value in doc["confirmations"].items()
    }


def write_eave_confirmation(
    root: Path, footprint: int, height_m: float | None, today: date
) -> None:
    """Store, or with None remove, the confirmed eave of one footprint."""
    if height_m is not None and not (
        math.isfinite(height_m) and MIN_EAVE_M <= height_m <= MAX_EAVE_M
    ):
        raise ValueError(
            f"eave height must be between {MIN_EAVE_M:g} m and {MAX_EAVE_M:g} m, got {height_m}"
        )
    found = read_eave_confirmations(root)
    if height_m is None:
        found.pop(footprint, None)
    else:
        found[footprint] = EaveConfirmation(height_m=height_m, confirmed=today.isoformat())
    path = root / EAVE_FILE
    if not found:
        path.unlink(missing_ok=True)
        return
    atomic_write(
        path,
        json.dumps(
            {
                "version": 1,
                "confirmations": {str(k): v.model_dump() for k, v in sorted(found.items())},
            },
            indent=2,
        ),
    )


def _unapplied(confirmed: dict[int, EaveConfirmation], applied: set[int]) -> str | None:
    missing = sorted(set(confirmed) - applied)
    if not missing:
        return None
    names = ", ".join(f"footprint {i}" for i in missing)
    return (
        f"A confirmed eave height for {names} was not applied: there is no height estimate "
        "for it in this pack."
    )


def _join(*notes: str | None) -> str | None:
    text = " ".join(n for n in notes if n)
    return text or None


def _round(value: float | None, places: int = 3) -> float | None:
    return None if value is None else round(value, places)


def _year(text: str | None) -> int | None:
    return int(text[:4]) if text and text[:4].isdigit() else None


def _provenance(receipt: SurfaceObservations, cell_m: float, what: str, sigma: float) -> Provenance:
    assert receipt.vertical_accuracy_m is not None
    return Provenance(
        source=SOURCE,
        project=receipt.project,
        acquired=receipt.acquisition.isoformat(),
        method=(
            f"{what}. Height = DSM minus DTM of the same federal pair on the native "
            f"{cell_m:g} m grid: a difference within one pair, so no vertical datum is mixed and "
            "a shared bias cancels. Applied as a height over the accepted ground. "
            f"sigma = sqrt(2) x {receipt.vertical_accuracy_m:g} m vertical accuracy "
            f"({receipt.vertical_accuracy_source}) + {EDGE_MIXING_PITCH:g} x {cell_m:g} m "
            "edge-mixing term (assumed). ADR 0022"
        ),
        status=Status.inferred,
        sigma_v_m=round(sigma, 4),
        sigma_from="assumed",
        crs=WORKING_CRS,  # type: ignore[arg-type]
        quantity="height above accepted ground (m)",
    )


def _unknown(
    receipt: SurfaceObservations,
    ground_acquired: str | None,
    reason: str,
    confirmed: dict[int, EaveConfirmation],
) -> Structures:
    return Structures(
        status="unknown",
        reason=reason,
        note=_unapplied(confirmed, set()),
        project=receipt.project,
        acquired=receipt.acquisition.isoformat(),
        ground_acquired=ground_acquired,
        vertical_accuracy_m=receipt.vertical_accuracy_m,
        vertical_accuracy_source=receipt.vertical_accuracy_source,
    )


def build_structures(
    bundle: Path,
    receipt: SurfaceObservations,
    footprints: list[dict[str, Any]],
    origin: tuple[float, float],
    ground_acquired: str | None,
    *,
    parcel: BaseGeometry,
    ground_status: np.ndarray,
    ground_transform: Affine,
    confirmed: dict[int, EaveConfirmation] | None = None,
) -> tuple[Structures, dict[str, dict[str, Provenance]]]:
    """The section plus its provenance records (none when heights are unknown).

    Never raises for a data reason: an unusable bundle or a missing accuracy gives an unknown
    section with its reason, with no buildings and no trees.
    """
    confirmed = confirmed or {}
    if receipt.vertical_accuracy_m is None:
        return _unknown(receipt, ground_acquired, NO_ACCURACY, confirmed), {}
    try:
        raster: HeightRaster = read_height_raster(bundle, receipt.vertical_accuracy_m)
    except (ValueError, RasterioError) as err:
        return _unknown(
            receipt, ground_acquired, f"the paired native rasters are unusable: {err}", confirmed
        ), {}
    geometries = [shape(f["geometry"]) for f in footprints]
    heights = [building_heights(g, raster) for g in geometries]
    sigma = height_sigma_m(receipt.vertical_accuracy_m, raster.cell_m)
    records = {
        "building": _provenance(
            receipt,
            raster.cell_m,
            f"p25 and p95 of native cells inside the footprint. {BASIS}",
            sigma,
        ),
        "tree": _provenance(
            receipt,
            raster.cell_m,
            f"local maxima of height outside footprints. {TREE_BASIS}",
            sigma,
        ),
    }
    area = tree_search_area(raster, parcel, ground_status, ground_transform)
    trees = [
        PackTree(
            x=round(tree.x - origin[0], 2),
            y=round(tree.y - origin[1], 2),
            height_m=round(tree.height_m, 3),
            crown_radius_m=round(tree.crown_radius_m, 2),
            sigma_v_m=round(tree.sigma_v_m, 4),
            prov="structures.tree",
        )
        for tree in tree_candidates(raster, footprint_mask(geometries, raster), allowed=area)
    ]
    applied = {
        index for index, h in enumerate(heights) if h.status == "inferred" and index in confirmed
    }
    if applied:
        newest = max(confirmed[i].confirmed for i in applied)
        records["eave"] = Provenance(
            source="Homeowner, confirmed in Studio",
            acquired=newest,
            method=EAVE_METHOD,
            status=Status.user_confirmed,
            sigma_v_m=USER_EAVE_SIGMA_M,
            sigma_from="assumed",
            crs=WORKING_CRS,  # type: ignore[arg-type]
            quantity="eave height above accepted ground (m)",
        )
    buildings = [
        PackBuilding(
            footprint=index,
            status=h.status,
            basis=h.basis,
            reason=h.reason,
            lower_roof_m=_round(h.lower_roof_m),
            upper_roof_m=_round(h.upper_roof_m),
            median_m=_round(h.median_m),
            max_m=_round(h.max_m),
            sigma_v_m=_round(h.sigma_v_m, 4),
            cells=h.cells,
            missing_cells=h.missing_cells,
            prov="structures.building" if h.status == "inferred" else None,
            eave=PackEave(
                value_m=confirmed[index].height_m,
                sigma_v_m=USER_EAVE_SIGMA_M,
                confirmed=confirmed[index].confirmed,
                estimate_m=round(h.lower_roof_m, 3),
                prov="structures.eave",
            )
            if index in applied and h.lower_roof_m is not None
            else None,
        )
        for index, h in enumerate(heights)
    ]
    older, newer = _year(receipt.acquisition.isoformat()), _year(ground_acquired)
    stale = older is not None and newer is not None and newer > older
    note = (
        f"Heights are from {receipt.acquisition.isoformat()}; the ground is from "
        f"{ground_acquired}. A building or tree built, removed or grown since the lidar flight "
        "is not shown."
        if stale
        else None
    )
    note = _join(note, _unapplied(confirmed, applied))
    section = Structures(
        status="inferred",
        project=receipt.project,
        acquired=receipt.acquisition.isoformat(),
        ground_acquired=ground_acquired,
        vertical_accuracy_m=receipt.vertical_accuracy_m,
        vertical_accuracy_source=receipt.vertical_accuracy_source,
        stale=stale,
        note=note,
        buildings=buildings,
        trees=trees,
    )
    return section, {"structures": records}
