import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from slopepack.geodesy import DatumMismatchError, VerticalDatum, declared_vertical_datum
from slopepack.project import ProjectConfig
from slopepack.sources.hrdem import HrdemClient
from slopepack.steps.dem import DemSelectionError, dem
from tests.conftest import make_ramp_cog

FIX = Path(__file__).parent / "fixtures" / "sources" / "stac_search_calgary_centre.json"


def _payload(*hrefs: str) -> dict:
    base = json.loads(FIX.read_text())
    feat = base["features"][0]
    feats = []
    for i, href in enumerate(hrefs):
        f = json.loads(json.dumps(feat))
        f["id"] = f"NRCAN-Test_{i}_utm11_201{i}-1m"
        f["properties"]["datetime"] = f"201{i}-06-01T12:00:00Z"
        f["assets"]["dtm"]["href"] = href
        feats.append(f)
    return {**base, "features": feats}


def _client(payload: dict) -> HrdemClient:
    return HrdemClient(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload))),
        allow_local_hrefs=True,
    )


def _choose(lot, project: str) -> None:
    cfg = ProjectConfig.load(lot.project_yaml)
    cfg.dem.project = project
    cfg.save(lot.project_yaml)


TODAY = date(2026, 11, 26)


def test_check_reports_coverage_and_year_without_writing(lot, tmp_path: Path) -> None:
    tif = tmp_path / "a.tif"
    make_ramp_cog(tif)
    report = dem(lot, _client(_payload(str(tif))), check=True, today=TODAY)
    (row,) = report["items"]
    assert row["coverage"] == 1.0
    assert row["acquired"] == "2010-06-01"
    assert not (lot.raw / "dem").exists()
    assert not (lot.work / "dem_sources.json").exists()


def test_download_writes_raster_and_sources_json(lot, tmp_path: Path) -> None:
    tif = tmp_path / "a.tif"
    make_ramp_cog(tif)
    rep = dem(lot, _client(_payload(str(tif))), today=TODAY)
    sel = rep["selected"]
    raw = lot.raw / "dem" / f"{sel['id']}-dtm.tif"
    assert raw.exists()
    on_disk = json.loads((lot.work / "dem_sources.json").read_text())
    assert on_disk["selected"]["id"] == sel["id"]
    assert on_disk["selected"]["acquired"] == "2010-06-01"
    assert on_disk["vertical_datum"] == "CGVD2013"
    assert "collection" in on_disk["vertical_datum_source"]
    assert on_disk["selected"]["raw_file"] == f"raw/dem/{sel['id']}-dtm.tif"
    assert on_disk["retrieved"] == "2026-11-26"


def test_multiple_projects_need_explicit_choice(lot, tmp_path: Path) -> None:
    a, b = tmp_path / "a.tif", tmp_path / "b.tif"
    make_ramp_cog(a)
    make_ramp_cog(b)
    client = _client(_payload(str(a), str(b)))
    with pytest.raises(DemSelectionError, match="--project"):
        dem(lot, client, today=TODAY)
    _choose(lot, "NRCAN-Test_1_utm11_2011-1m")
    rep = dem(lot, client, today=TODAY)
    assert rep["selected"]["id"] == "NRCAN-Test_1_utm11_2011-1m"
    # a plain rerun reuses the saved choice and does not search again
    assert dem(lot, client, today=TODAY) == rep


def test_switching_project_removes_the_old_raster(lot, tmp_path: Path) -> None:
    a, b = tmp_path / "a.tif", tmp_path / "b.tif"
    make_ramp_cog(a)
    make_ramp_cog(b)
    client = _client(_payload(str(a), str(b)))
    _choose(lot, "NRCAN-Test_0_utm11_2010-1m")
    dem(lot, client, today=TODAY)
    _choose(lot, "NRCAN-Test_1_utm11_2011-1m")
    dem(lot, client, today=TODAY)
    assert [p.name for p in (lot.raw / "dem").glob("*-dtm.tif")] == [
        "NRCAN-Test_1_utm11_2011-1m-dtm.tif"
    ]


def test_zero_coverage_item_does_not_force_a_choice(lot, tmp_path: Path) -> None:
    good, far = tmp_path / "good.tif", tmp_path / "far.tif"
    make_ramp_cog(good)
    make_ramp_cog(far, hole=True, hole_all=True)
    rep = dem(lot, _client(_payload(str(good), str(far))), today=TODAY)
    assert rep["selected"]["id"] == "NRCAN-Test_0_utm11_2010-1m"
    assert {r["coverage"] for r in rep["items"]} == {0.0, 1.0}


def test_unknown_project_choice_fails(lot, tmp_path: Path) -> None:
    a = tmp_path / "a.tif"
    make_ramp_cog(a)
    _choose(lot, "nope")
    with pytest.raises(DemSelectionError, match="not among"):
        dem(lot, _client(_payload(str(a))), today=TODAY)


def test_partial_coverage_refused(lot, tmp_path: Path) -> None:
    a = tmp_path / "a.tif"
    make_ramp_cog(a, hole=True)  # left half is nodata; parcel straddles the middle
    with pytest.raises(DemSelectionError, match="coverage"):
        dem(lot, _client(_payload(str(a))), today=TODAY)


def test_no_items_fails(lot) -> None:
    with pytest.raises(DemSelectionError, match="no HRDEM"):
        dem(lot, _client({"features": []}), today=TODAY)


def test_skips_when_unchanged(lot, tmp_path: Path) -> None:
    a = tmp_path / "a.tif"
    make_ramp_cog(a)
    first = dem(lot, _client(_payload(str(a))), today=TODAY)

    def boom(_: httpx.Request) -> httpx.Response:
        raise AssertionError("network used on a skipped step")

    dead = HrdemClient(httpx.Client(transport=httpx.MockTransport(boom)), allow_local_hrefs=True)
    assert dem(lot, dead, today=date(2026, 12, 1)) == first


def test_missing_site_json_fails_loudly(lot) -> None:
    (lot.work / "site.json").unlink()
    with pytest.raises(FileNotFoundError, match="resolve"):
        dem(lot, _client({"features": []}), today=TODAY)


def test_declared_vertical_datum_from_compound_crs() -> None:
    assert declared_vertical_datum("EPSG:3979") is None
    assert declared_vertical_datum("EPSG:3979+6647") is VerticalDatum.CGVD2013
    assert declared_vertical_datum("EPSG:3979+5713") is VerticalDatum.CGVD28
    with pytest.raises(DatumMismatchError):
        from slopepack.geodesy import require_single_datum

        require_single_datum([str(declared_vertical_datum("EPSG:3979+5713"))])


def test_corrupt_sources_json_is_stale_not_a_crash(lot, tmp_path: Path) -> None:
    a = tmp_path / "a.tif"
    make_ramp_cog(a)
    client = _client(_payload(str(a)))
    dem(lot, client, today=TODAY)
    (lot.work / "dem_sources.json").write_text("{}")
    assert dem(lot, client, today=TODAY)["selected"]["raw_file"].startswith("raw/dem/")


def test_unsafe_item_id_and_non_https_href_refused() -> None:
    from slopepack.sources.hrdem import HrdemClient as C

    payload = json.loads(FIX.read_text())
    bad_id = json.loads(json.dumps(payload))
    bad_id["features"][0]["id"] = "../evil-1m"
    with pytest.raises(ValueError, match="unsafe"):
        _client_plain(bad_id).search((0, 0, 1, 1))
    local = json.loads(json.dumps(payload))
    local["features"][0]["assets"]["dtm"]["href"] = "/etc/passwd"
    with pytest.raises(ValueError, match="https"):
        _client_plain(local).search((0, 0, 1, 1))
    assert C is HrdemClient


def _client_plain(payload: dict) -> HrdemClient:
    return HrdemClient(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)))
    )


def test_missing_datetime_falls_back_then_fails() -> None:
    payload = json.loads(FIX.read_text())
    f = payload["features"][0]
    f["properties"]["datetime"] = None
    f["properties"]["start_datetime"] = "2019-05-01T00:00:00Z"
    assert _client_plain(payload).search((0, 0, 1, 1))[0].acquired == "2019-05-01"
    del f["properties"]["start_datetime"]
    with pytest.raises(ValueError, match="acquisition date"):
        _client_plain(payload).search((0, 0, 1, 1))


def test_truncated_search_refused() -> None:
    payload = json.loads(FIX.read_text()) | {"numberMatched": 99}
    with pytest.raises(ValueError, match="truncated"):
        _client_plain(payload).search((0, 0, 1, 1))
