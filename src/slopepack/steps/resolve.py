"""resolve: address -> parcel polygon, building footprints, DLS section. Writes work/site.json."""

import json
from datetime import date
from typing import Any

from shapely.geometry import mapping, shape

from slopepack.geodesy import NAD83_CSRS_GEOGRAPHIC, WORKING_CRS, transform_geometry
from slopepack.project import Lock, LotPaths, ProjectConfig, atomic_write, fingerprint
from slopepack.provenance import Provenance, Status
from slopepack.sources.calgary import CalgaryClient, NoFootprintError, pick_parcel

STEP = "resolve"
# Decision 3 in docs/adr/0001: City vectors are served as EPSG:4326 but treated as
# NAD83(CSRS) geographic; the 1-2 m realisation ambiguity is carried as horizontal sigma.
SIGMA_H_M = 2.0
DLS_NOTE = "Township Canada client not implemented yet (TOWNSHIP_CANADA_API_KEY unused)"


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
) -> dict[str, Any]:
    today = today or date.today()
    out = lot.work / "site.json"
    lock = Lock(lot.lock)
    fp = fingerprint([lot.project_yaml], {"step": STEP}, root=lot.root)
    if not lock.is_stale(STEP, fp, [out]):
        return json.loads(out.read_text())
    lock.invalidate(STEP)

    cfg = ProjectConfig.load(lot.project_yaml)
    provenance: dict[str, Any] = {}
    site: dict[str, Any] = {"name": cfg.name, "crs": WORKING_CRS, "provenance": provenance}

    hit = client.find_address(cfg.address)
    lon, lat = (float(hit["longitude"]), float(hit["latitude"]))
    row = pick_parcel(client.parcels_at(lon, lat), cfg.parcel_id)
    point = transform_geometry(
        shape({"type": "Point", "coordinates": [lon, lat]}), NAD83_CSRS_GEOGRAPHIC
    )
    site["address"] = {"matched": hit["address"], "geometry": mapping(point)}
    provenance["address"] = _prov(
        "City of Calgary Parcel Address (9zvu-p8uz)", "exact address match", today.isoformat()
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

    site["dls"] = {"status": "unknown", "reason": DLS_NOTE}

    text = json.dumps(site, indent=2)
    atomic_write(out, text)
    lock.record(STEP, fp, [out])
    return json.loads(text)
