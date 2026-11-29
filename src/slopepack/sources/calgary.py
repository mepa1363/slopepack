"""City of Calgary open data (Socrata): address points, parcels, building roof outlines.

All network access goes through the injected ``httpx.Client``. See docs/adr/0001.
"""

from typing import Any

import httpx
from shapely.geometry import Polygon, shape
from shapely.geometry.base import BaseGeometry

BASE = "https://data.calgary.ca/resource"
ADDRESS_DS = "9zvu-p8uz"
PARCEL_DS = "4bsw-nn7w"  # Current Year Property Assessments (Parcel): no cadastre dataset exists
BUILDING_DS = "uc4c-6kbd"  # DAS Building Roof Outline: rooflines, not foundations
BBOX_PAD_DEG = 0.00005  # about 5 m
LIMIT = 500
MIN_ON_PARCEL = 0.5  # keep a building only if at least this share of it is on the parcel
AMBIGUOUS_ADDRESS_DEG = 0.00001  # about 1 m


class CalgaryLookupError(Exception):
    """Base class for expected lookup failures against City data."""


class AddressNotFoundError(CalgaryLookupError):
    """No address point matches."""


class AmbiguousParcelError(CalgaryLookupError):
    """More than one parcel matches; the caller must pick one."""


class ParcelNotFoundError(CalgaryLookupError):
    """No parcel matches."""


class NoFootprintError(CalgaryLookupError):
    """No building roof outline on the parcel."""


class CalgaryClient:
    def __init__(self, http: httpx.Client) -> None:
        self.http = http

    def _get(self, dataset: str, where: str, select: str | None = None) -> list[dict[str, Any]]:
        params = {"$where": where, "$limit": str(LIMIT)}
        if select:
            params["$select"] = select
        r = self.http.get(f"{BASE}/{dataset}.json", params=params)
        r.raise_for_status()
        rows = r.json()
        if not isinstance(rows, list):
            raise ValueError(f"unexpected Socrata response for {dataset}: {str(rows)[:200]}")
        if len(rows) >= LIMIT:
            raise ValueError(f"{dataset}: result truncated at {LIMIT} rows; narrow the query")
        return rows

    def address_points(self, address: str) -> list[dict[str, Any]]:
        street = address.split(",")[0]  # drop city, province, postal code
        norm = " ".join(street.upper().split()).replace("'", "''")
        return self._get(ADDRESS_DS, f"address='{norm}'")

    def parcel_by_id(self, parcel_id: str) -> list[dict[str, Any]]:
        escaped = parcel_id.replace("'", "''")
        return self._get(PARCEL_DS, f"cpid='{escaped}' OR roll_number='{escaped}'")

    def find_address(self, address: str) -> dict[str, Any]:
        rows = self.address_points(address)
        if not rows:
            raise AddressNotFoundError(f"no City of Calgary address point matches {address!r}")
        first = shape(rows[0]["point"])
        for r in rows[1:]:
            if first.distance(shape(r["point"])) > AMBIGUOUS_ADDRESS_DEG:
                raise AmbiguousParcelError(
                    f"{len(rows)} address points match {address!r} at different locations"
                )
        return rows[0]

    def parcels_at(self, lon: float, lat: float) -> list[dict[str, Any]]:
        return self._get(PARCEL_DS, f"intersects(multipolygon, 'POINT({lon} {lat})')")

    def buildings_near(self, parcel: BaseGeometry) -> list[dict[str, Any]]:
        x0, y0, x1, y1 = parcel.bounds
        p = BBOX_PAD_DEG
        box = Polygon([(x0 - p, y0 - p), (x1 + p, y0 - p), (x1 + p, y1 + p), (x0 - p, y1 + p)])
        rows = self._get(BUILDING_DS, f"intersects(multipolygon, '{box.wkt}')")
        kept = []
        for r in rows:
            g = shape(r["multipolygon"])
            if g.area > 0 and g.intersection(parcel).area / g.area >= MIN_ON_PARCEL:
                kept.append(r)
        return kept


def pick_parcel(rows: list[dict[str, Any]], parcel_id: str | None) -> dict[str, Any]:
    if parcel_id is not None:
        rows = [r for r in rows if parcel_id in (r.get("cpid"), r.get("roll_number"))]
    if not rows:
        raise ParcelNotFoundError("no parcel found")
    if len(rows) > 1:
        ids = ", ".join(f"{r.get('cpid')}/{r.get('roll_number')}" for r in rows)
        raise AmbiguousParcelError(f"{len(rows)} parcels match ({ids}); rerun with --parcel-id")
    return rows[0]
