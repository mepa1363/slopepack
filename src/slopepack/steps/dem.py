"""dem: find and download HRDEM tiles for parcel + buffer (raw/dem/, work/dem_sources.json)."""

import json
from datetime import date
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from slopepack.geodesy import (
    NAD83_CSRS_GEOGRAPHIC,
    WORKING_CRS,
    WORKING_VDATUM,
    reproject_geometry,
    transform_bounds,
)
from slopepack.project import Lock, LotPaths, ProjectConfig, atomic_write, fingerprint
from slopepack.sources.hrdem import (
    COLLECTION,
    LICENCE,
    VERTICAL_DATUM_SOURCE,
    HrdemClient,
    HrdemItem,
    coverage_fraction,
    download_window,
)

STEP = "dem"
MARGIN_M = 3.0  # extra around parcel + buffer so bilinear resampling has support at the edge
MIN_COVERAGE = 1.0  # every cell inside parcel + buffer must be valid


class DemSelectionError(LookupError):
    """No single HRDEM project can be chosen."""


def _row(item: HrdemItem, coverage: float) -> dict[str, Any]:
    return {
        "id": item.id,
        "acquired": item.acquired,
        "resolution_m": item.resolution_m,
        "epsg": item.epsg,
        "coverage": coverage,
    }


def _existing_raw(out: Path, root: Path) -> Path | None:
    """The raw file recorded in an existing dem_sources.json, or None if unusable."""
    if not out.exists():
        return None
    try:
        return root / json.loads(out.read_text())["selected"]["raw_file"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None  # unreadable or old-schema file: treat the step as stale


def dem(
    lot: LotPaths,
    client: HrdemClient,
    *,
    check: bool = False,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    site_path = lot.work / "site.json"
    if not site_path.exists():
        raise FileNotFoundError(f"{site_path} missing; run `slopepack resolve` first")
    out = lot.work / "dem_sources.json"
    lock = Lock(lot.lock)
    fp = fingerprint([lot.project_yaml, site_path], {"step": STEP}, lot.root)
    if not check:
        raw = _existing_raw(out, lot.root)
        if raw is not None and not lock.is_stale(STEP, fp, [out, raw]):
            return json.loads(out.read_text())

    cfg = ProjectConfig.load(lot.project_yaml)
    parcel = shape(json.loads(site_path.read_text())["parcel"]["geometry"])
    area = parcel.buffer(cfg.dem.buffer_m)  # what clip needs; the download adds a margin
    window_area = parcel.buffer(cfg.dem.buffer_m + MARGIN_M).bounds
    west, south, east, north = transform_bounds(window_area, WORKING_CRS, NAD83_CSRS_GEOGRAPHIC)
    items = client.search((west, south, east, north))
    if not items:
        raise DemSelectionError("no HRDEM coverage: STAC search returned no items for this lot")

    rows, bounds_by_id = [], {}
    for it in items:
        crs = f"EPSG:{it.epsg}"
        bounds_by_id[it.id] = transform_bounds(window_area, WORKING_CRS, crs)
        cov = coverage_fraction(
            it.dtm_href,
            bounds_by_id[it.id],
            area=reproject_geometry(area, WORKING_CRS, crs),
            epsg=it.epsg,
        )
        rows.append(_row(it, cov))
    report: dict[str, Any] = {"items": rows}
    if check:
        return report

    by_id = {it.id: it for it in items}
    cov_by_id = {r["id"]: r["coverage"] for r in rows}
    if cfg.dem.project is not None:
        if cfg.dem.project not in by_id:
            raise DemSelectionError(f"project {cfg.dem.project!r} not among {sorted(by_id)}")
        chosen = by_id[cfg.dem.project]
    else:
        overlapping = [it for it in items if cov_by_id[it.id] > 0]
        if len(overlapping) != 1:
            raise DemSelectionError(
                f"{len(overlapping)} HRDEM projects overlap {[it.id for it in overlapping]}; "
                "projects are not edge-matched, so pick one with --project"
                if overlapping
                else "HRDEM projects were found nearby but none has valid cells on this lot"
            )
        chosen = overlapping[0]
    cov = cov_by_id[chosen.id]
    if cov < MIN_COVERAGE:
        raise DemSelectionError(
            f"{chosen.id} covers only {cov:.2%} of parcel + buffer; coverage must be complete"
        )

    lock.invalidate(STEP)
    raw_rel = f"raw/dem/{chosen.id}-dtm.tif"
    info = download_window(
        chosen.dtm_href, bounds_by_id[chosen.id], lot.root / raw_rel, epsg=chosen.epsg
    )
    for stale in (lot.raw / "dem").glob("*-dtm.tif"):  # never leave another project behind
        if stale.name != f"{chosen.id}-dtm.tif":
            stale.unlink()
    report["selected"] = {
        **_row(chosen, cov),
        "raw_file": raw_rel,
        "source_href": chosen.dtm_href,
        "window": info,
    }
    report |= {
        "collection": COLLECTION,
        "licence": LICENCE,
        "vertical_datum": WORKING_VDATUM.value,
        "vertical_datum_source": VERTICAL_DATUM_SOURCE,
        "retrieved": today.isoformat(),
    }
    atomic_write(out, json.dumps(report, indent=2))
    lock.record(STEP, fp, [out, lot.root / raw_rel])
    return json.loads(json.dumps(report))
