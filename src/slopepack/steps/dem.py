"""dem: find and download HRDEM tiles for parcel + buffer (raw/dem/, work/dem_sources.json)."""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from slopepack.geodesy import (
    NAD83_CSRS_GEOGRAPHIC,
    WORKING_CRS,
    WORKING_VDATUM,
    DatumMismatchError,
    VerticalDatum,
    declared_vertical_datum,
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
    client: HrdemClient | None,
    *,
    check: bool = False,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    site_path = lot.work / "site.json"
    if not site_path.exists():
        raise FileNotFoundError(f"{site_path} missing; run `slopepack resolve` first")
    out = lot.work / "dem_sources.json"
    if ProjectConfig.load(lot.project_yaml).dem.source == "city20":
        return _dem_city20(lot, check=check, today=today)
    if client is None:
        raise ValueError("an HRDEM client is required for dem.source hrdem")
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
        "kind": "hrdem",
        "collection": COLLECTION,
        "licence": LICENCE,
        "vertical_datum": WORKING_VDATUM.value,
        "vertical_datum_source": VERTICAL_DATUM_SOURCE,
        "retrieved": today.isoformat(),
    }
    atomic_write(out, json.dumps(report, indent=2))
    lock.record(STEP, fp, [out, lot.root / raw_rel])
    return json.loads(json.dumps(report))


def _dem_city20(lot: LotPaths, *, check: bool, today: date | None) -> dict[str, Any]:
    """Import the City of Calgary 20 cm DEM (an ASCII grid the user bought). ADR 0006."""
    today = today or date.today()
    cfg = ProjectConfig.load(lot.project_yaml)
    if cfg.dem.file is None:
        raise ValueError("dem.source city20 needs the delivered file: pass --file")
    asc = Path(cfg.dem.file).expanduser()
    if not asc.is_file():
        raise FileNotFoundError(f"City DEM file not found: {asc}")
    if cfg.dem.vertical_datum is None:
        raise DatumMismatchError(
            "the City DEM has no datum in its files: pass --vertical-datum "
            "(the City's delivery notes say CGVD28)"
        )
    if cfg.dem.vertical_datum not in {d.value for d in VerticalDatum}:
        raise DatumMismatchError(f"unknown vertical datum {cfg.dem.vertical_datum!r}")
    year = re.search(r"(\d{4})-\d{4}", asc.stem)
    tile = re.search(r"_(S\w+)$", asc.stem)
    if year is None or tile is None:
        raise ValueError(
            f"{asc.name!r} is not a City tile name (DEM_LIDAR_<years>_20cm_S<tile>); refusing, "
            "because the name would be published as the data source"
        )
    import rasterio

    with rasterio.Env(GTIFF_REPORT_COMPD_CS="YES"), rasterio.open(asc) as probe:
        declared = declared_vertical_datum(probe.crs.to_wkt()) if probe.crs else None
    if declared is not None and declared.value != cfg.dem.vertical_datum:
        raise DatumMismatchError(
            f"the file declares {declared.value} but --vertical-datum says {cfg.dem.vertical_datum}"
        )
    out, site_path = lot.work / "dem_sources.json", lot.work / "site.json"
    lock = Lock(lot.lock)
    st = asc.stat()
    params = {
        "step": STEP, "source": "city20", "file": str(asc.resolve()), "size": st.st_size,
        "mtime": st.st_mtime_ns, "datum": cfg.dem.vertical_datum,
    }  # fmt: skip
    fp = fingerprint([lot.project_yaml, site_path], params, lot.root)
    if not check:
        raw = _existing_raw(out, lot.root)
        if raw is not None and not lock.is_stale(STEP, fp, [out, raw]):
            return json.loads(out.read_text())

    parcel = shape(json.loads(site_path.read_text())["parcel"]["geometry"])
    area = parcel.buffer(cfg.dem.buffer_m)
    window_area = parcel.buffer(cfg.dem.buffer_m + MARGIN_M).bounds
    crs = "EPSG:3776"
    bounds = transform_bounds(window_area, WORKING_CRS, crs)
    cov = coverage_fraction(
        str(asc), bounds, area=reproject_geometry(area, WORKING_CRS, crs), epsg=3776
    )
    with rasterio.open(asc) as src:
        res = float(src.res[0])
    item_id = f"CALGARY-DEM20-{tile.group(1)}"
    row = {
        "id": item_id,
        "acquired": year.group(1),
        "resolution_m": res,
        "epsg": 3776,
        "coverage": cov,
    }
    report: dict[str, Any] = {"items": [row]}
    if check:
        return report
    if cov < MIN_COVERAGE:
        raise DemSelectionError(
            f"{asc.name} covers only {cov:.2%} of parcel + buffer; coverage must be complete"
        )

    lock.invalidate(STEP)
    raw_rel = f"raw/dem/{item_id}-dtm.tif"
    info = download_window(str(asc), bounds, lot.root / raw_rel, epsg=3776)
    for stale in (lot.raw / "dem").glob("*-dtm.tif"):
        if stale.name != f"{item_id}-dtm.tif":
            stale.unlink()
    with asc.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    report["selected"] = {
        **row,
        "raw_file": raw_rel,
        "source_href": asc.name,  # the file name only; the path stays on the user's machine
        "project": asc.stem,
        "window": info,
    }
    report |= {
        "kind": "city20",
        "collection": "City of Calgary DEM 20 cm",
        "licence": "City of Calgary purchase terms (see the order)",
        "vertical_datum": cfg.dem.vertical_datum,
        "vertical_datum_source": (
            "stated by the user from the City's delivery notes (CGVD28, GSD95 geoid); ADR 0006"
        ),
        "source_sha256": digest,
        "retrieved": today.isoformat(),
    }
    atomic_write(out, json.dumps(report, indent=2))
    lock.record(STEP, fp, [out, lot.root / raw_rel])
    return json.loads(json.dumps(report))
