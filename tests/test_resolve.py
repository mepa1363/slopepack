import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from slopepack.project import LotPaths, ProjectConfig
from slopepack.sources.calgary import (
    AddressNotFoundError,
    AmbiguousParcelError,
    CalgaryClient,
    NoFootprintError,
    ParcelNotFoundError,
)
from slopepack.steps.resolve import resolve

FIX = Path(__file__).parent / "fixtures" / "calgary"
ADDRESS = "123 EXAMPLE ST SW"


def _load(name: str) -> list[dict]:
    return json.loads((FIX / name).read_text())


def _client(
    parcels: list[dict] | None = None,
    addresses: list[dict] | None = None,
    buildings: list[dict] | None = None,
) -> CalgaryClient:
    addr = _load("address_example.json") if addresses is None else addresses
    parc = _load("parcel_at_point.json") if parcels is None else parcels
    bldg = _load("buildings_in_bbox.json") if buildings is None else buildings
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        path = request.url.path
        if "9zvu-p8uz" in path:
            return httpx.Response(200, json=addr)
        if "4bsw-nn7w" in path:
            return httpx.Response(200, json=parc)
        if "uc4c-6kbd" in path:
            return httpx.Response(200, json=bldg)
        return httpx.Response(404)

    return CalgaryClient(httpx.Client(transport=httpx.MockTransport(handler)))


def _lot(tmp_path: Path) -> LotPaths:
    lp = LotPaths(tmp_path / "lot-001")
    lp.ensure()
    ProjectConfig(name="lot-001", address=ADDRESS).save(lp.project_yaml)
    return lp


def test_resolve_writes_site_json(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26))
    out = json.loads((lp.work / "site.json").read_text())
    assert out == json.loads(json.dumps(site))
    assert out["crs"] == "EPSG:2955"
    assert out["parcel"]["roll_number"] == "000000001"


def test_parcel_area_matches_city_land_size(tmp_path: Path) -> None:
    from shapely.geometry import shape

    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26))
    area = shape(site["parcel"]["geometry"]).area
    assert area == pytest.approx(614.2, rel=0.02)  # City land_size_sm, grid vs ground scale


def test_geometry_is_in_working_crs(tmp_path: Path) -> None:
    from shapely.geometry import shape

    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26))
    c = shape(site["parcel"]["geometry"]).centroid
    assert 700_000 < c.x < 715_000
    assert 5_650_000 < c.y < 5_670_000


def test_footprints_are_only_those_on_the_parcel(tmp_path: Path) -> None:
    from shapely.geometry import shape

    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26))
    parcel = shape(site["parcel"]["geometry"])
    # fixture bbox also returns 5 buildings; only 2 are mostly on this parcel
    assert len(site["footprints"]) == 2
    for f in site["footprints"]:
        g = shape(f["geometry"])
        assert g.intersection(parcel).area / g.area >= 0.5


def test_every_layer_has_provenance(tmp_path: Path) -> None:
    from slopepack.provenance import Provenance

    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26))
    for key in ("address", "parcel", "footprints"):
        prov = Provenance.model_validate(site["provenance"][key])
        assert prov.dims == 2 and prov.vdatum is None
        assert prov.sigma_h_m is not None and prov.sigma_h_m >= 1.25  # carries CRS ambiguity
    assert site["provenance"]["footprints"]["status"] == "measured"
    assert "roof" in site["provenance"]["footprints"]["method"].lower()


def test_dls_unknown_without_key(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26))
    assert site["dls"]["status"] == "unknown"
    assert "TOWNSHIP_CANADA_API_KEY not set" in site["dls"]["reason"]
    assert "dls" not in site["provenance"]


def test_unknown_address_fails_loudly(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    with pytest.raises(AddressNotFoundError):
        resolve(lp, _client(addresses=[]), today=date(2026, 11, 26))


def test_multiple_parcels_require_parcel_id(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    two = _load("parcel_at_point.json") * 2
    two[1] = {**two[1], "cpid": "999", "roll_number": "000000002"}
    with pytest.raises(AmbiguousParcelError, match="--parcel-id"):
        resolve(lp, _client(parcels=two), today=date(2026, 11, 26))
    cfg = ProjectConfig.load(lp.project_yaml)
    cfg.parcel_id = "999"
    cfg.save(lp.project_yaml)
    site = resolve(lp, _client(parcels=two), today=date(2026, 11, 26))
    assert site["parcel"]["cpid"] == "999"
    assert site["address"]["matched"] == ADDRESS


def test_parcel_id_not_at_address_fails(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    cfg = ProjectConfig.load(lp.project_yaml)
    cfg.parcel_id = "not-here"
    cfg.save(lp.project_yaml)
    with pytest.raises(ParcelNotFoundError):
        resolve(lp, _client(), today=date(2026, 11, 26))


def test_no_footprints_fails_loudly(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    with pytest.raises(NoFootprintError):
        resolve(lp, _client(buildings=[]), today=date(2026, 11, 26))


def test_address_points_far_apart_are_ambiguous(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    a = _load("address_example.json")[0]
    b = json.loads(json.dumps(a))
    b["point"]["coordinates"][0] += 0.001
    with pytest.raises(AmbiguousParcelError):
        resolve(lp, _client(addresses=[a, b]), today=date(2026, 11, 26))


def test_truncated_result_fails() -> None:
    rows = _load("address_example.json") * 500
    with pytest.raises(ValueError, match="truncated"):
        _client(addresses=rows).find_address("x")


def test_quote_in_address_is_escaped() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["$where"])
        return httpx.Response(200, json=_load("address_example.json"))

    CalgaryClient(httpx.Client(transport=httpx.MockTransport(handler))).find_address("5 O'Brien St")
    assert seen == ["address='5 O''BRIEN ST'"]


def test_cli_resolve_http_error_exits_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    import slopepack.cli as cli

    lp = _lot(tmp_path)

    def boom(*_: object, **__: object) -> None:
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(cli, "resolve_step", boom)
    result = CliRunner().invoke(cli.app, ["resolve", "--lot", str(lp.root)])
    assert result.exit_code == 1
    assert "resolve failed" in result.output


def test_skips_when_unchanged(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    first = resolve(lp, _client(), today=date(2026, 11, 26))

    def boom(_: httpx.Request) -> httpx.Response:
        raise AssertionError("network used on a skipped step")

    dead = CalgaryClient(httpx.Client(transport=httpx.MockTransport(boom)))
    again = resolve(lp, dead, today=date(2026, 11, 27))
    assert again == first


@pytest.mark.parametrize(
    "typed",
    [
        "123 Example St SW, Calgary, AB, T2T 1A1",
        "  123  example st sw ,Calgary",
        "123 EXAMPLE ST SW",
    ],
)
def test_full_mailing_address_is_reduced_to_the_street_part(typed: str) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["$where"])
        return httpx.Response(200, json=_load("address_example.json"))

    CalgaryClient(httpx.Client(transport=httpx.MockTransport(handler))).find_address(typed)
    assert seen == ["address='123 EXAMPLE ST SW'"]


TOWNSHIP_FIX = Path(__file__).parent / "fixtures" / "township" / "section_response.json"


def _township(lp: LotPaths, dx_deg: float = 0.0, dy_deg: float = 0.0, calls=None):
    """Township client whose answer is the recorded section, shifted so it holds the address."""
    from shapely.geometry import shape

    from slopepack.sources.township import TownshipClient

    addr = _load("address_example.json")[0]
    lon, lat = float(addr["longitude"]), float(addr["latitude"])
    doc = json.loads(TOWNSHIP_FIX.read_text())
    grid = next(f for f in doc["features"] if f["properties"]["shape"] == "grid")
    c = shape(grid["geometry"]).centroid
    sx, sy = lon - c.x + dx_deg, lat - c.y + dy_deg

    def move(o):
        if isinstance(o, list) and o and isinstance(o[0], float):
            return [o[0] + sx, o[1] + sy]
        return [move(v) for v in o] if isinstance(o, list) else o

    for f in doc["features"]:
        f["geometry"]["coordinates"] = move(f["geometry"]["coordinates"])

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return httpx.Response(200, json=doc)

    return TownshipClient(httpx.Client(transport=httpx.MockTransport(handler)), "k")


def test_dls_known_with_provenance(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    site = resolve(lp, _client(), today=date(2026, 11, 26), township=_township(lp))
    assert site["dls"] == {"status": "known", "legal_location": "15-24-1-W5", "unit": "Section"}
    from slopepack.provenance import Provenance

    prov = Provenance.model_validate(site["provenance"]["dls"])
    assert prov.dims == 2 and prov.sigma_h_m is not None


def test_dls_near_section_boundary_is_unknown(tmp_path: Path) -> None:
    from shapely.geometry import shape

    lp = _lot(tmp_path)
    t = _township(lp)
    # find the section edge nearest the address and move the section so the edge is ~1 m away
    probe = resolve(_lot(tmp_path / "p"), _client(), today=date(2026, 11, 26), township=t)
    assert probe["dls"]["status"] == "known"
    addr = _load("address_example.json")[0]["point"]["coordinates"]
    grid = next(
        f
        for f in t.http.get("https://developer.townshipcanada.com/search/coordinates").json()[
            "features"
        ]
        if f["properties"]["shape"] == "grid"
    )
    poly = shape(grid["geometry"])
    from shapely.geometry import Point
    from shapely.ops import nearest_points

    edge = nearest_points(poly.boundary, Point(addr))[0]
    lp2 = _lot(tmp_path / "q")
    t2 = _township(lp2, dx_deg=(addr[0] - edge.x) * 1.0 + 0.00001, dy_deg=(addr[1] - edge.y) * 1.0)
    site = resolve(lp2, _client(), today=date(2026, 11, 26), township=t2)
    assert site["dls"]["status"] == "unknown"
    assert "boundary" in site["dls"]["reason"]


def test_dls_section_not_containing_point_fails(tmp_path: Path) -> None:
    from slopepack.sources.township import DlsError

    lp = _lot(tmp_path)
    with pytest.raises(DlsError, match="does not contain"):
        resolve(lp, _client(), today=date(2026, 11, 26), township=_township(lp, dx_deg=1.0))


def test_dls_none_is_unknown_with_reason(tmp_path: Path) -> None:
    from slopepack.sources.township import TownshipClient

    lp = _lot(tmp_path)
    empty = TownshipClient(
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"features": []}))
        ),
        "k",
    )
    site = resolve(lp, _client(), today=date(2026, 11, 26), township=empty)
    assert site["dls"]["status"] == "unknown" and "no DLS section" in site["dls"]["reason"]


def test_adding_a_key_reruns_resolve(tmp_path: Path) -> None:
    lp = _lot(tmp_path)
    first = resolve(lp, _client(), today=date(2026, 11, 26))
    assert first["dls"]["status"] == "unknown"
    again = resolve(lp, _client(), today=date(2026, 11, 26), township=_township(lp))
    assert again["dls"]["status"] == "known"
