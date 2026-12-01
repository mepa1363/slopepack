"""Build the pack's `structures` section from an observation bundle (ADR 0022)."""

import hashlib
import json
import math
from datetime import date
from pathlib import Path
from typing import Any, Literal

import numpy as np
from affine import Affine
from pydantic import BaseModel, ConfigDict, Field
from rasterio.errors import RasterioError
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry

from slopepack.geodesy import WORKING_CRS
from slopepack.observation_schema import SurfaceObservations
from slopepack.packschema import (
    PackBuilding,
    PackEave,
    PackTree,
    PackUnappliedEave,
    PackUnappliedTree,
    Structures,
)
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
    "ground. It is shown instead of the surface model's lower roof (p25), which is not the eave. "
    f"sigma {USER_EAVE_SIGMA_M:g} m is assumed for a careful reading, not measured."
)


# The homeowner's decision on each tree candidate: confirm that it is a tree, or remove it. The
# file sits in the lot folder next to eave.json and is an input of the package step.
TREES_FILE = "trees.json"
TreeStatus = Literal["user-confirmed", "removed"]
TREE_STATUSES = ("user-confirmed", "removed")
TREE_CONFIRMED_METHOD = (
    "The homeowner confirmed in Studio that this candidate is a tree. Only that it exists is "
    "confirmed: its height and crown stay the surface-model estimate, with the same sigma."
)


class TreeDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TreeStatus
    decided: date


def tree_fingerprint(x: float, y: float) -> str:
    """Identify a tree candidate by where it is (EPSG:2955, rounded to 0.1 m), not by its place
    in a list. ASSUMED: a repeat run on the same height pair gives the same peak cell."""
    return hashlib.sha256(f"{x:.1f}|{y:.1f}".encode()).hexdigest()[:16]


def outside_parcel_m(parcel: BaseGeometry, x: float, y: float) -> float | None:
    """How far (m, to 0.1) a point is outside the parcel boundary; None if it is on or inside."""
    distance = round(parcel.distance(Point(x, y)), 1)
    return distance if distance > 0 else None


def read_tree_decisions(root: Path) -> dict[str, TreeDecision]:
    """Decisions by tree fingerprint. A damaged file raises ValueError."""
    path = root / TREES_FILE
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("decisions"), dict):
        raise ValueError(f"{TREES_FILE} has no 'decisions' mapping")
    return {str(k): TreeDecision.model_validate(v) for k, v in doc["decisions"].items()}


def write_tree_decision(
    root: Path, fingerprint: str, status: TreeStatus | None, today: date
) -> None:
    """Store, or with None remove, the decision on one tree candidate."""
    found = read_tree_decisions(root)
    if status is None:
        found.pop(fingerprint, None)
    elif status not in TREE_STATUSES:
        raise ValueError(f"tree decision must be one of {', '.join(TREE_STATUSES)}, got {status!r}")
    else:
        found[fingerprint] = TreeDecision(status=status, decided=today)
    path = root / TREES_FILE
    if not found:
        path.unlink(missing_ok=True)
        return
    decisions = {k: v.model_dump(mode="json") for k, v in sorted(found.items())}
    atomic_write(path, json.dumps({"version": 1, "decisions": decisions}, indent=2))


def clear_tree_decisions(root: Path) -> None:
    (root / TREES_FILE).unlink(missing_ok=True)


class EaveConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    height_m: float = Field(ge=MIN_EAVE_M, le=MAX_EAVE_M)
    confirmed: date


def footprint_fingerprint(geometry: BaseGeometry) -> str:
    """Identify a building by its shape and place, not by its position in a list.

    The City API may return footprints in a different order between calls. The hash is of the
    area and centroid in EPSG:2955, rounded to 0.1 m (m2 for the area). ASSUMED: a repeat City
    call returns the same geometry to that precision; if it does not, the confirmation is
    reported as not applied (never attached to another building).
    """
    area, centre = geometry.area, geometry.centroid
    text = f"{area:.1f}|{centre.x:.1f}|{centre.y:.1f}"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_eave_confirmations(root: Path) -> dict[str, EaveConfirmation]:
    """Confirmed eave heights by footprint fingerprint. A damaged file raises ValueError."""
    path = root / EAVE_FILE
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("confirmations"), dict):
        raise ValueError(f"{EAVE_FILE} has no 'confirmations' mapping")
    return {
        str(key): EaveConfirmation.model_validate(value)
        for key, value in doc["confirmations"].items()
    }


def _store(root: Path, found: dict[str, EaveConfirmation]) -> None:
    path = root / EAVE_FILE
    if not found:
        path.unlink(missing_ok=True)
        return
    confirmations = {k: v.model_dump(mode="json") for k, v in sorted(found.items())}
    atomic_write(path, json.dumps({"version": 1, "confirmations": confirmations}, indent=2))


def write_eave_confirmation(
    root: Path, fingerprint: str, height_m: float | None, today: date
) -> None:
    """Store, or with None remove, the confirmed eave of one building."""
    found = read_eave_confirmations(root)
    if height_m is None:
        found.pop(fingerprint, None)
    else:
        if not (math.isfinite(height_m) and MIN_EAVE_M <= height_m <= MAX_EAVE_M):
            raise ValueError(
                f"eave height must be between {MIN_EAVE_M:g} m and {MAX_EAVE_M:g} m, got {height_m}"
            )
        found[fingerprint] = EaveConfirmation(height_m=height_m, confirmed=today)
    _store(root, found)


def clear_eave_confirmations(root: Path) -> None:
    """Remove every confirmed eave, including ones that match no building any more."""
    (root / EAVE_FILE).unlink(missing_ok=True)


def _unapplied(
    confirmed: dict[str, EaveConfirmation], applied: set[str]
) -> tuple[list[PackUnappliedEave], str | None]:
    missing = [c for key, c in sorted(confirmed.items()) if key not in applied]
    if not missing:
        return [], None
    items = [PackUnappliedEave(height_m=c.height_m, confirmed=c.confirmed) for c in missing]
    names = "; ".join(f"{c.height_m:g} m on {c.confirmed.isoformat()}" for c in missing)
    return items, (
        f"Your confirmed eave height ({names}) was not applied: no building in this pack "
        "matches the one you confirmed, or it has no height estimate."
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
    confirmed: dict[str, EaveConfirmation],
) -> Structures:
    unapplied, note = _unapplied(confirmed, set())
    return Structures(
        status="unknown",
        reason=reason,
        note=note,
        unapplied_eaves=unapplied,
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
    confirmed: dict[str, EaveConfirmation] | None = None,
    tree_decisions: dict[str, TreeDecision] | None = None,
    parcel_sigma_h_m: float | None = None,
) -> tuple[Structures, dict[str, dict[str, Provenance]]]:
    """The section plus its provenance records (none when heights are unknown).

    Never raises for a data reason: an unusable bundle or a missing accuracy gives an unknown
    section with its reason, with no buildings and no trees.
    """
    confirmed = confirmed or {}
    decisions = tree_decisions or {}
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
    trees = []
    seen_trees: set[str] = set()
    for tree in tree_candidates(raster, footprint_mask(geometries, raster), allowed=area):
        fingerprint = tree_fingerprint(tree.x, tree.y)
        decision = decisions.get(fingerprint)
        if decision:
            seen_trees.add(fingerprint)
        confirmed_tree = decision is not None and decision.status == "user-confirmed"
        trees.append(
            PackTree(
                x=round(tree.x - origin[0], 2),
                y=round(tree.y - origin[1], 2),
                height_m=round(tree.height_m, 3),
                crown_radius_m=round(tree.crown_radius_m, 2),
                sigma_v_m=round(tree.sigma_v_m, 4),
                status=decision.status if decision else "inferred",
                prov="structures.tree_confirmed" if confirmed_tree else "structures.tree",
                fingerprint=fingerprint,
                outside_parcel_m=outside_parcel_m(parcel, tree.x, tree.y),
                parcel_sigma_h_m=parcel_sigma_h_m,
                decided=decision.decided if decision else None,
            )
        )
    confirmed_trees = [
        d for k, d in decisions.items() if k in seen_trees and d.status == "user-confirmed"
    ]
    if confirmed_trees:
        records["tree_confirmed"] = Provenance(
            source="Homeowner, confirmed in Studio",
            acquired=max(d.decided for d in confirmed_trees).isoformat(),
            method=TREE_CONFIRMED_METHOD,
            status=Status.user_confirmed,
            sigma_v_m=round(sigma, 4),
            sigma_from="assumed",
            crs=WORKING_CRS,  # type: ignore[arg-type]
            quantity="height above accepted ground (m)",
        )
    prints = [footprint_fingerprint(g) for g in geometries]
    applied = {
        prints[index]
        for index, h in enumerate(heights)
        if h.status == "inferred" and prints[index] in confirmed
    }
    if applied:
        newest = max(confirmed[key].confirmed for key in applied)
        records["eave"] = Provenance(
            source="Homeowner, confirmed in Studio",
            acquired=newest.isoformat(),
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
            fingerprint=prints[index],
            eave=PackEave(
                value_m=confirmed[prints[index]].height_m,
                sigma_v_m=USER_EAVE_SIGMA_M,
                confirmed=confirmed[prints[index]].confirmed,
                estimate_m=round(h.lower_roof_m, 3),
                prov="structures.eave",
            )
            if prints[index] in applied and h.lower_roof_m is not None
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
    unapplied, unapplied_note = _unapplied(confirmed, applied)
    lost_trees = [
        PackUnappliedTree(fingerprint=k, status=d.status, decided=d.decided)
        for k, d in sorted(decisions.items())
        if k not in seen_trees
    ]
    lost = len(lost_trees)
    tree_note = (
        f"{lost} tree decision{'s' if lost != 1 else ''} you made matches no tree candidate in "
        "this pack, so it was not applied."
        if lost
        else None
    )
    note = _join(note, unapplied_note, tree_note)
    section = Structures(
        status="inferred",
        project=receipt.project,
        acquired=receipt.acquisition.isoformat(),
        ground_acquired=ground_acquired,
        vertical_accuracy_m=receipt.vertical_accuracy_m,
        vertical_accuracy_source=receipt.vertical_accuracy_source,
        stale=stale,
        note=note,
        unapplied_eaves=unapplied,
        unapplied_trees=lost_trees,
        buildings=buildings,
        trees=trees,
    )
    return section, {"structures": records}
