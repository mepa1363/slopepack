"""dem: find and download HRDEM tiles for parcel + buffer (raw/dem/, work/dem_sources.json)."""

import json
from datetime import date
from typing import Any

from shapely.geometry import shape

from slopepack.geodesy import NAD83_CSRS_GEOGRAPHIC, WORKING_CRS, WORKING_VDATUM, transform_bounds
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
MIN_COVERAGE = 0.999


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


def dem(
    lot: LotPaths,
    client: HrdemClient,
    *,
    check: bool = False,
    project: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    site_path = lot.work / "site.json"
    if not site_path.exists():
        raise FileNotFoundError(f"{site_path} missing; run `slopepack resolve` first")
    out = lot.work / "dem_sources.json"
    lock = Lock(lot.lock)
    fp = fingerprint([lot.project_yaml, site_path], {"step": STEP, "project": project}, lot.root)
    if not check:
        outputs = [out]
        if out.exists():
            outputs.append(lot.root / json.loads(out.read_text())["selected"]["raw_file"])
        if not lock.is_stale(STEP, fp, outputs):
            return json.loads(out.read_text())

    cfg = ProjectConfig.load(lot.project_yaml)
    parcel = shape(json.loads(site_path.read_text())["parcel"]["geometry"])
    area = parcel.buffer(cfg.dem.buffer_m + MARGIN_M).bounds
    west, south, east, north = transform_bounds(area, WORKING_CRS, NAD83_CSRS_GEOGRAPHIC)
    items = client.search((west, south, east, north))
    if not items:
        raise DemSelectionError("no HRDEM coverage: STAC search returned no items for this lot")

    rows, bounds_by_id = [], {}
    for it in items:
        b = transform_bounds(area, WORKING_CRS, f"EPSG:{it.epsg}")
        bounds_by_id[it.id] = b
        rows.append(_row(it, coverage_fraction(it.dtm_href, b)))
    report: dict[str, Any] = {"items": rows}
    if check:
        return report

    by_id = {it.id: it for it in items}
    if project is not None:
        if project not in by_id:
            raise DemSelectionError(f"project {project!r} not among {sorted(by_id)}")
        chosen = by_id[project]
    elif len(items) == 1:
        chosen = items[0]
    else:
        raise DemSelectionError(
            f"{len(items)} overlapping HRDEM projects {sorted(by_id)}; projects are not "
            "edge-matched, so pick one with --project"
        )
    cov = next(r["coverage"] for r in rows if r["id"] == chosen.id)
    if cov < MIN_COVERAGE:
        raise DemSelectionError(
            f"{chosen.id} covers only {cov:.1%} of parcel + buffer; coverage must be complete"
        )

    lock.invalidate(STEP)
    raw_rel = f"raw/dem/{chosen.id}-dtm.tif"
    info = download_window(chosen.dtm_href, bounds_by_id[chosen.id], lot.root / raw_rel)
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
