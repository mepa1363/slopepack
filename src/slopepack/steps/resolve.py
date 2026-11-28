"""resolve: address -> parcel polygon, building footprints, DLS section. Writes work/site.json."""

import json
from datetime import date
from typing import Any

from shapely.geometry import mapping, shape

from slopepack.geodesy import (
    NAD83_CSRS_GEOGRAPHIC,
    WORKING_CRS,
    reproject_geometry,
    transform_geometry,
)
from slopepack.project import Lock, LotPaths, ProjectConfig, atomic_write, fingerprint
from slopepack.provenance import Provenance, Status
from slopepack.sources.calgary import CalgaryClient, NoFootprintError, pick_parcel
from slopepack.sources.township import DlsError, TownshipClient

STEP = "resolve"
# Decision 3 in docs/adr/0001: City vectors are served as EPSG:4326 but treated as
# NAD83(CSRS) geographic; the 1-2 m realisation ambiguity is carried as horizontal sigma.
SIGMA_H_M = 2.0
NO_KEY = "TOWNSHIP_CANADA_API_KEY not set"
NO_SECTION = "Township Canada has no DLS section at this point"
SPANS_EDGE = "parcel is within the horizontal uncertainty of a section boundary or spans it"


def _prov(source: str, method: str, acquired: str) -> dict[str, Any]:
    return Provenance(
        source=source,
        method=method,
        acquired=acquired,
        status=Status.measured,
        sigma_h_m=SIGMA_H_M,
        dims=2,
        sigma_from="assumed",
    ).model_dump(mode="json")


def resolve(
    lot: LotPaths,
    client: CalgaryClient,
    today: date | None = None,
    township: TownshipClient | None = None,
    *,
    candidate: tuple[dict, dict] | None = None,
) -> dict[str, Any]:
    today = today or date.today()
    out = lot.work / "site.json"
    lock = Lock(lot.lock)
    params = {"step": STEP, "dls": township is not None}
    if candidate is not None:
        params["candidate"] = candidate
    fp = fingerprint([lot.project_yaml], params, root=lot.root)
    if not lock.is_stale(STEP, fp, [out]):
        return json.loads(out.read_text())
    lock.invalidate(STEP)

    cfg = ProjectConfig.load(lot.project_yaml)
    provenance: dict[str, Any] = {}
    site: dict[str, Any] = {"name": cfg.name, "crs": WORKING_CRS, "provenance": provenance}

    if candidate is None:
        hit = client.find_address(cfg.address)
        row = pick_parcel(
            client.parcels_at(float(hit["longitude"]), float(hit["latitude"])), cfg.parcel_id
        )
    else:
        hit, row = candidate
    lon, lat = (float(hit["longitude"]), float(hit["latitude"]))
    point = transform_geometry(
        shape({"type": "Point", "coordinates": [lon, lat]}), NAD83_CSRS_GEOGRAPHIC
    )
    site["address"] = {"matched": hit["address"], "geometry": mapping(point)}
    provenance["address"] = _prov(
        hit.get("source", "City of Calgary Parcel Address (9zvu-p8uz)"),
        hit.get("method", "exact address match"),
        today.isoformat(),
    )

    parcel_ll = shape(row["multipolygon"])
    parcel = transform_geometry(parcel_ll, NAD83_CSRS_GEOGRAPHIC)
    site["parcel"] = {
        "cpid": row.get("cpid"),
        "roll_number": row.get("roll_number"),
        "address": row.get("address"),
        "land_size_sm": float(row["land_size_sm"]) if row.get("land_size_sm") else None,
        "geometry": mapping(parcel),
    }
    provenance["parcel"] = _prov(
        "City of Calgary Property Assessments (Parcel) (4bsw-nn7w)",
        "assessment-roll parcel polygon, 4326 treated as NAD83(CSRS)",
        str(row.get("roll_year") or today.year),
    )

    footprints = []
    mod_dates: list[str] = []
    for b in client.buildings_near(parcel_ll):
        geom = transform_geometry(shape(b["multipolygon"]), NAD83_CSRS_GEOGRAPHIC)
        mod = str(b.get("mod_dt_utc") or "")[:10]
        if mod:
            mod_dates.append(mod)
        footprints.append(
            {"kind": b.get("bldg_code_desc"), "area_m2": geom.area, "geometry": mapping(geom)}
        )
    if not footprints:
        raise NoFootprintError(
            "no building roof outline on the parcel; vacant lots are not supported in v0"
        )
    site["footprints"] = footprints
    provenance["footprints"] = _prov(
        "City of Calgary Buildings, DAS roof outline (uc4c-6kbd)",
        "roof outline (not foundation), kept if >= 50% of it is on the parcel, "
        "4326 treated as NAD83(CSRS)",
        max(mod_dates) if mod_dates else today.isoformat(),
    )

    site["dls"] = _dls(township, parcel, provenance, today)

    text = json.dumps(site, indent=2)
    atomic_write(out, text)
    lock.record(STEP, fp, [out])
    return json.loads(text)


def _dls(
    township: TownshipClient | None,
    parcel: Any,
    provenance: dict[str, Any],
    today: date,
) -> dict[str, Any]:
    """DLS section of the parcel centroid (SPEC section 5). `known` only if the whole parcel,
    padded by the horizontal uncertainty, lies inside that one section."""
    if township is None:
        return {"status": "unknown", "reason": NO_KEY}
    lon_lat = reproject_geometry(parcel.centroid, WORKING_CRS, NAD83_CSRS_GEOGRAPHIC)
    section = township.section_at(lon_lat.x, lon_lat.y)
    if section is None:
        return {"status": "unknown", "reason": NO_SECTION}
    boundary = reproject_geometry(shape(section.boundary), NAD83_CSRS_GEOGRAPHIC, WORKING_CRS)
    provenance["dls"] = _prov(
        "Township Canada Search API (DLS, unit Section)",
        "section containing the parcel centroid",
        today.isoformat(),
    )
    padded = parcel.buffer(SIGMA_H_M)
    if boundary.contains(padded):
        return {"status": "known", "legal_location": section.legal_location, "unit": "Section"}
    if boundary.distance(parcel.centroid) > SIGMA_H_M:
        raise DlsError(
            f"Township Canada section {section.legal_location} does not contain the parcel centroid"
        )
    return {"status": "unknown", "reason": SPANS_EDGE, "candidate": section.legal_location}
