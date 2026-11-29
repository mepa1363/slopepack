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


def test_updated_confirmed_candidate_replaces_cached_parcel(tmp_path: Path) -> None:
    from shapely.geometry import mapping, shape

    lot = _lot(tmp_path)
    client = _client()
    hit, row = _load("address_example.json")[0], _load("parcel_at_point.json")[0]
    original = resolve(lot, client, candidate=(hit, row))
    refreshed = {**row, "multipolygon": mapping(shape(row["multipolygon"]).buffer(0.00001))}
    updated = resolve(lot, client, candidate=(hit, refreshed))
    assert original["parcel"]["cpid"] == updated["parcel"]["cpid"]
    assert shape(updated["parcel"]["geometry"]).area > shape(original["parcel"]["geometry"]).area
    assert json.loads((lot.work / "site.json").read_text()) == json.loads(json.dumps(updated))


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


def _section_client(box_2955: tuple[float, float, float, float], calls=None):
    """Township client answering with a synthetic square section given in EPSG:2955 metres."""
    from shapely.geometry import box, mapping

    from slopepack.geodesy import NAD83_CSRS_GEOGRAPHIC, WORKING_CRS, reproject_geometry
    from slopepack.sources.township import TownshipClient

    ring = reproject_geometry(box(*box_2955), WORKING_CRS, NAD83_CSRS_GEOGRAPHIC)
    doc = {
        "features": [
            {
                "geometry": {"type": "MultiPolygon", "coordinates": [mapping(ring)["coordinates"]]},
                "properties": {"shape": "grid", "unit": "Section", "legal_location": "1-2-3-W5"},
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return httpx.Response(200, json=doc)

    return TownshipClient(httpx.Client(transport=httpx.MockTransport(handler)), "k")


def _parcel_geom(lp: LotPaths):
    from shapely.geometry import shape

    return shape(json.loads((lp.work / "site.json").read_text())["parcel"]["geometry"])


def _resolved_lot(tmp_path: Path):
    lp = _lot(tmp_path)
    resolve(lp, _client(), today=date(2026, 11, 26))
    p = _parcel_geom(lp)
    lp.lock.unlink()  # force a rerun with the Township client
    return lp, p


def _dls(lp: LotPaths, section) -> dict:
    return resolve(lp, _client(), today=date(2026, 11, 26), township=section)["dls"]


@pytest.mark.parametrize(
    ("margin_m", "status"),
    [(20.0, "known"), (3.0, "known"), (1.0, "unknown")],
)
def test_dls_clearance_around_the_parcel(tmp_path: Path, margin_m: float, status: str) -> None:
    lp, p = _resolved_lot(tmp_path)
    minx, miny, maxx, maxy = p.bounds
    m = margin_m
    dls = _dls(lp, _section_client((minx - m, miny - m, maxx + m, maxy + m)))
    assert dls["status"] == status
    if status == "known":
        assert dls["legal_location"] == "1-2-3-W5"
    else:
        assert "boundary" in dls["reason"] and dls["candidate"] == "1-2-3-W5"


def test_dls_known_has_provenance(tmp_path: Path) -> None:
    from slopepack.provenance import Provenance

    lp, p = _resolved_lot(tmp_path)
    minx, miny, maxx, maxy = p.bounds
    site = resolve(
        lp,
        _client(),
        today=date(2026, 11, 26),
        township=_section_client((minx - 20, miny - 20, maxx + 20, maxy + 20)),
    )
    prov = Provenance.model_validate(site["provenance"]["dls"])
    assert prov.dims == 2 and prov.sigma_h_m == 2.0 and prov.status.value == "measured"
    assert "Township Canada" in prov.source


def test_dls_centroid_one_metre_outside_is_unknown_fifty_metres_is_an_error(tmp_path: Path) -> None:
    from slopepack.sources.township import DlsError

    lp, p = _resolved_lot(tmp_path)
    c = p.centroid
    assert (
        _dls(lp, _section_client((c.x - 200, c.y - 100, c.x - 1.0, c.y + 100)))["status"]
        == "unknown"
    )
    lp.lock.unlink()
    with pytest.raises(DlsError, match="does not contain"):
        _dls(lp, _section_client((c.x - 200, c.y - 100, c.x - 50.0, c.y + 100)))


def test_dls_queries_the_parcel_centroid(tmp_path: Path) -> None:
    from slopepack.geodesy import NAD83_CSRS_GEOGRAPHIC, WORKING_CRS, reproject_geometry

    lp, p = _resolved_lot(tmp_path)
    minx, miny, maxx, maxy = p.bounds
    calls: list[httpx.Request] = []
    _dls(lp, _section_client((minx - 20, miny - 20, maxx + 20, maxy + 20), calls))
    lon, lat = (float(v) for v in calls[0].url.params["location"].split(","))
    want = reproject_geometry(p.centroid, WORKING_CRS, NAD83_CSRS_GEOGRAPHIC)
    assert (lon, lat) == pytest.approx((want.x, want.y), abs=1e-9)


def test_dls_none_is_unknown_with_reason(tmp_path: Path) -> None:
    from slopepack.sources.township import TownshipClient

    lp = _lot(tmp_path)
    empty = TownshipClient(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))), "k"
    )
    site = resolve(lp, _client(), today=date(2026, 11, 26), township=empty)
    assert site["dls"]["status"] == "unknown" and "no DLS section" in site["dls"]["reason"]


def test_adding_then_removing_the_key_reruns_resolve(tmp_path: Path) -> None:
    lp, p = _resolved_lot(tmp_path)
    minx, miny, maxx, maxy = p.bounds
    sec = _section_client((minx - 20, miny - 20, maxx + 20, maxy + 20))
    assert _dls(lp, sec)["status"] == "known"
    # removing the key records `unknown` again rather than keeping an unverifiable cached answer
    assert resolve(lp, _client(), today=date(2026, 11, 26))["dls"]["status"] == "unknown"
