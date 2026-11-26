import json
from pathlib import Path

import httpx
import pytest
from shapely.geometry import Point, shape

from slopepack.env import get_secret
from slopepack.sources.township import (
    DlsAuthError,
    DlsError,
    DlsRateLimitError,
    TownshipClient,
)

FIX = Path(__file__).parent / "fixtures" / "township" / "section_response.json"
LON, LAT = -114.0579, 51.0454  # the point the fixture was recorded for (a public location)


def _client(handler) -> TownshipClient:
    return TownshipClient(httpx.Client(transport=httpx.MockTransport(handler)), "secret-key")


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=json.loads(FIX.read_text()))


def test_request_shape_and_parse() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return _ok(r)

    sec = _client(handler).section_at(LON, LAT)
    r = seen[0]
    assert r.url.host == "developer.townshipcanada.com"
    assert r.url.path == "/search/coordinates"
    assert r.headers["x-api-key"] == "secret-key"
    assert r.url.params["location"] == f"{LON},{LAT}"
    assert r.url.params["survey_system"] == "DLS"
    assert r.url.params["unit"] == "Section"
    assert sec is not None
    assert sec.legal_location == "15-24-1-W5"
    assert shape(sec.boundary).contains(Point(LON, LAT))


def test_no_features_means_none() -> None:
    assert (
        _client(lambda r: httpx.Response(200, json={"features": []})).section_at(LON, LAT) is None
    )


@pytest.mark.parametrize(
    ("status", "exc"),
    [
        (401, DlsAuthError),
        (403, DlsAuthError),
        (429, DlsRateLimitError),
        (500, DlsError),
        (404, DlsError),
    ],
)
def test_errors_fail_loudly(status: int, exc: type[Exception]) -> None:
    with pytest.raises(exc):
        _client(lambda r: httpx.Response(status, json={"message": "x"})).section_at(LON, LAT)


def test_error_message_never_contains_the_key() -> None:
    with pytest.raises(DlsAuthError) as e:
        _client(lambda r: httpx.Response(401, text="bad key secret-key")).section_at(LON, LAT)
    assert "secret-key" not in str(e.value)


def test_unit_must_be_the_one_requested() -> None:
    d = json.loads(FIX.read_text())
    for f in d["features"]:
        f["properties"]["unit"] = "Quarter Section"
    with pytest.raises(DlsError, match="unit"):
        _client(lambda r: httpx.Response(200, json=d)).section_at(LON, LAT)


def test_env_var_wins_then_dotenv(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text('# c\nOTHER=1\nMY_KEY="from-file"\n')
    assert get_secret("MY_KEY", env={}, dotenv=tmp_path / ".env") == "from-file"
    assert get_secret("MY_KEY", env={"MY_KEY": "from-env"}, dotenv=tmp_path / ".env") == "from-env"
    assert get_secret("MISSING", env={}, dotenv=tmp_path / ".env") is None
    assert get_secret("MY_KEY", env={}, dotenv=tmp_path / "nope") is None
    (tmp_path / ".env").write_text("export MY_KEY=abc\n")
    assert get_secret("MY_KEY", env={}, dotenv=tmp_path / ".env") == "abc"
    (tmp_path / ".env").write_text("MY_KEY=\n")
    assert get_secret("MY_KEY", env={}, dotenv=tmp_path / ".env") is None  # empty counts as unset
