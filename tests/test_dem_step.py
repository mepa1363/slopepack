import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from slopepack.geodesy import DatumMismatchError, VerticalDatum, declared_vertical_datum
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
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)))
    )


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
    rep = dem(lot, client, project="NRCAN-Test_1_utm11_2011-1m", today=TODAY)
    assert rep["selected"]["id"] == "NRCAN-Test_1_utm11_2011-1m"


def test_unknown_project_choice_fails(lot, tmp_path: Path) -> None:
    a = tmp_path / "a.tif"
    make_ramp_cog(a)
    with pytest.raises(DemSelectionError, match="not among"):
        dem(lot, _client(_payload(str(a))), project="nope", today=TODAY)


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

    dead = HrdemClient(httpx.Client(transport=httpx.MockTransport(boom)))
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
