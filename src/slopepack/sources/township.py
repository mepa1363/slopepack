"""Township Canada Search API: DLS section containing a point.

``GET /search/coordinates?location=<lon>,<lat>&survey_system=DLS&unit=Section`` with an
``X-API-Key`` header. The key is never written to logs or error messages.
"""

from dataclasses import dataclass
from typing import Any

import httpx

BASE_URL = "https://developer.townshipcanada.com"
UNIT = "Section"


class DlsError(RuntimeError):
    """Township Canada returned an error or an unexpected answer."""


class DlsAuthError(DlsError):
    """The API key was rejected."""


class DlsRateLimitError(DlsError):
    """Too many requests, or the plan's allowance is used up."""


@dataclass(frozen=True)
class DlsSection:
    legal_location: str  # e.g. "15-24-1-W5": section-township-range-meridian
    boundary: dict[str, Any]  # GeoJSON (lon/lat) of the section


class TownshipClient:
    def __init__(self, http: httpx.Client, api_key: str, base_url: str = BASE_URL) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("Township Canada base URL must be https")
        self.http = http
        self.api_key = api_key
        self.base_url = base_url

    def section_at(self, lon: float, lat: float) -> DlsSection | None:
        """The DLS section at a point, or None if the service has no section there."""
        r = self.http.get(
            f"{self.base_url}/search/coordinates",
            params={"location": f"{lon},{lat}", "survey_system": "DLS", "unit": UNIT},
            headers={"X-API-Key": self.api_key},
        )
        if r.status_code in (401, 403):
            raise DlsAuthError(f"Township Canada rejected the API key (HTTP {r.status_code})")
        if r.status_code == 429:
            raise DlsRateLimitError("Township Canada rate limit or plan allowance reached")
        if r.status_code >= 400:
            raise DlsError(f"Township Canada returned HTTP {r.status_code}")
        # Probed 2026-11-26: a point with no DLS section (e.g. Vancouver) answers 200 with `{}`.
        # A 404 is undocumented, so it is treated as an error, not as "no section".
        features = r.json().get("features", [])
        if not features:
            return None
        grid = next((f for f in features if f["properties"].get("shape") == "grid"), None)
        if grid is None:
            raise DlsError("Township Canada response has no section boundary")
        props = grid["properties"]
        if props.get("unit") != UNIT or not props.get("legal_location"):
            raise DlsError(f"unexpected unit in Township Canada response: {props.get('unit')!r}")
        return DlsSection(props["legal_location"], grid["geometry"])
