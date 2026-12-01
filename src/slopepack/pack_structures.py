"""Build the pack's `structures` section from an observation bundle (ADR 0022)."""

from pathlib import Path
from typing import Any

from shapely.geometry import shape

from slopepack.geodesy import WORKING_CRS
from slopepack.observation_schema import SurfaceObservations
from slopepack.packschema import PackBuilding, PackTree, Structures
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
)

SOURCE = f"HRDEM DSM minus DTM, one federal pair (NRCan CanElevation, {COLLECTION})"
NO_ACCURACY = (
    "the vertical accuracy of this federal project is not recorded (the catalogue has no "
    "figure), so heights would have no sigma"
)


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


def build_structures(
    bundle: Path,
    receipt: SurfaceObservations,
    footprints: list[dict[str, Any]],
    origin: tuple[float, float],
    ground_acquired: str | None,
) -> tuple[Structures, dict[str, dict[str, Provenance]]]:
    """The section plus its provenance records (none when heights are unknown)."""
    raster: HeightRaster = read_height_raster(bundle, receipt.vertical_accuracy_m)
    geometries = [shape(f["geometry"]) for f in footprints]
    heights = [building_heights(g, raster) for g in geometries]
    known = raster.vertical_accuracy_m is not None
    records: dict[str, dict[str, Provenance]] = {}
    trees: list[PackTree] = []
    if known:
        sigma = height_sigma_m(raster.vertical_accuracy_m or 0.0, raster.cell_m)
        records["building"] = _provenance(
            receipt,
            raster.cell_m,
            f"p25 and p95 of native cells inside the footprint. {BASIS}",
            sigma,
        )
        records["tree"] = _provenance(
            receipt,
            raster.cell_m,
            f"local maxima of height outside footprints. {TREE_BASIS}",
            sigma,
        )
        for tree in tree_candidates(raster, footprint_mask(geometries, raster)):
            trees.append(
                PackTree(
                    x=round(tree.x - origin[0], 2),
                    y=round(tree.y - origin[1], 2),
                    height_m=round(tree.height_m, 3),
                    crown_radius_m=round(tree.crown_radius_m, 2),
                    sigma_v_m=round(tree.sigma_v_m, 4),
                    prov="structures.tree",
                )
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
    section = Structures(
        status="inferred" if known else "unknown",
        reason=None if known else NO_ACCURACY,
        project=receipt.project,
        acquired=receipt.acquisition.isoformat(),
        ground_acquired=ground_acquired,
        stale=stale,
        note=note,
        buildings=buildings,
        trees=trees,
    )
    return section, ({"structures": records} if records else {})
