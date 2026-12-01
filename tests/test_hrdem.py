import json
from pathlib import Path

import httpx
import numpy as np
import pytest
import rasterio

from slopepack.sources.hrdem import (
    HrdemClient,
    HrdemItem,
    coverage_fraction,
    download_window,
)
from tests.conftest import NODATA, RAMP_BASE, RAMP_DX, RAMP_DY, make_ramp_cog

FIX = Path(__file__).parent / "fixtures" / "sources" / "stac_search_calgary_centre.json"


def _client(payload: dict, seen: list[httpx.Request] | None = None) -> HrdemClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, json=payload)

    return HrdemClient(httpx.Client(transport=httpx.MockTransport(handler)), allow_local_hrefs=True)


def test_search_parses_recorded_item() -> None:
    seen: list[httpx.Request] = []
    items = _client(json.loads(FIX.read_text()), seen).search((-114.08, 51.04, -114.07, 51.05))
    assert seen[0].url.params["collections"] == "hrdem-lidar"
    assert seen[0].url.params["bbox"] == "-114.08,51.04,-114.07,51.05"
    (item,) = items
    assert item.id == "NRCAN-Calgary_West_utm11_2020-1m"
    assert item.acquired == "2020-10-08"
    assert item.resolution_m == 1.0
    assert item.epsg == 3979
    assert item.dtm_href.endswith("-dtm.tif")


def test_search_empty() -> None:
    assert _client({"features": []}).search((0, 0, 1, 1)) == []


def test_coverage_full_and_partial(tmp_path: Path) -> None:
    full, holey = tmp_path / "full.tif", tmp_path / "holey.tif"
    west, north = make_ramp_cog(full)
    make_ramp_cog(holey, hole=True)
    # window entirely inside the right half of the raster
    b = (west + 250, north - 250, west + 260, north - 240)
    assert coverage_fraction(str(full), b) == 1.0
    assert coverage_fraction(str(holey), b) == 1.0
    # window entirely inside the nodata half
    left = (west + 10, north - 250, west + 20, north - 240)
    assert coverage_fraction(str(holey), left) == 0.0
    # window half outside the raster counts the outside as missing
    out = (west - 10, north - 250, west + 10, north - 240)
    assert coverage_fraction(str(full), out) == pytest.approx(0.5)


def test_download_window_exact_values(tmp_path: Path) -> None:
    src, dest = tmp_path / "src.tif", tmp_path / "out" / "win.tif"
    west, north = make_ramp_cog(src)
    b = (west + 50.0, north - 80.0, west + 70.0, north - 60.0)
    info = download_window(str(src), b, dest)
    with rasterio.open(dest) as d:
        assert d.crs.to_epsg() == 3979
        assert d.nodata == NODATA
        # window covers the request: first pixel is the ramp value at (col 50, row 60)
        assert d.bounds.left <= b[0] and d.bounds.right >= b[2]
        assert d.bounds.bottom <= b[1] and d.bounds.top >= b[3]
        col0, row0 = round(d.bounds.left - west), round(north - d.bounds.top)
        arr = d.read(1)
        assert arr[0, 0] == np.float32(RAMP_BASE + RAMP_DX * col0 + RAMP_DY * row0)
        assert arr[-1, -1] == np.float32(
            RAMP_BASE + RAMP_DX * (col0 + d.width - 1) + RAMP_DY * (row0 + d.height - 1)
        )
    assert info["coverage"] == 1.0
    assert not list(dest.parent.glob("*.tmp"))


def test_download_refuses_empty_window(tmp_path: Path) -> None:
    src = tmp_path / "src.tif"
    west, north = make_ramp_cog(src)
    with pytest.raises(ValueError, match="no valid"):
        download_window(
            str(src), (west - 500, north + 500, west - 400, north + 600), tmp_path / "o.tif"
        )


def test_item_dataclass_is_frozen() -> None:
    item = HrdemItem("a-1m", "2020-01-01", 1.0, 3979, "x.tif")
    with pytest.raises(AttributeError):
        item.id = "b"  # type: ignore[misc]


def test_compound_crs_other_datum_refused_and_cgvd2013_accepted(tmp_path: Path) -> None:
    from slopepack.geodesy import DatumMismatchError

    bad, good = tmp_path / "bad.tif", tmp_path / "good.tif"
    west, north = make_ramp_cog(bad, crs="EPSG:3979+5713")  # CGVD28
    make_ramp_cog(good, crs="EPSG:3979+6647")  # CGVD2013
    b = (west + 50.0, north - 80.0, west + 60.0, north - 70.0)
    with pytest.raises(DatumMismatchError):
        coverage_fraction(str(bad), b)
    assert coverage_fraction(str(good), b) == 1.0
    # the stored copy keeps a plain 2D CRS
    download_window(str(good), b, tmp_path / "o.tif")
    with rasterio.open(tmp_path / "o.tif") as d:
        assert d.crs.to_epsg() == 3979


def test_raster_without_nodata_refused(tmp_path: Path) -> None:
    p = tmp_path / "n.tif"
    west, north = make_ramp_cog(p)
    with rasterio.open(p, "r+") as d:
        d.nodata = None
    with pytest.raises(ValueError, match="nodata"):
        coverage_fraction(str(p), (west + 5, north - 15, west + 10, north - 10))


def test_epsg_mismatch_with_stac_refused(tmp_path: Path) -> None:
    p = tmp_path / "e.tif"
    west, north = make_ramp_cog(p)
    with pytest.raises(ValueError, match="STAC says"):
        coverage_fraction(str(p), (west + 5, north - 15, west + 10, north - 10), epsg=2955)


def test_oversized_window_refused(tmp_path: Path) -> None:
    p = tmp_path / "big.tif"
    west, north = make_ramp_cog(p)
    with pytest.raises(ValueError, match="exceeds"):
        coverage_fraction(str(p), (west, north - 1e6, west + 1e6, north))


def test_area_mask_counts_only_cells_inside(tmp_path: Path) -> None:
    from shapely.geometry import box

    p = tmp_path / "h.tif"
    west, north = make_ramp_cog(p, hole=True)
    # window straddles the nodata edge (col ~217) but the mask covers only the valid side
    b = (west + 200.0, north - 100.0, west + 240.0, north - 60.0)
    right = box(west + 230.0, north - 100.0, west + 240.0, north - 60.0)
    assert coverage_fraction(str(p), b) < 1.0
    assert coverage_fraction(str(p), b, area=right) == 1.0
    assert (
        coverage_fraction(str(p), b, area=box(west + 205, north - 100, west + 215, north - 60))
        == 0.0
    )


def test_height_datum_tag_overrides_no_assumption(tmp_path) -> None:
    from slopepack.geodesy import DatumMismatchError

    raster = tmp_path / "tagged.tif"
    make_ramp_cog(raster)
    with rasterio.open(raster, "r+") as source:
        source.update_tags(VERTICAL_DATUM="CGVD28")
        extent = tuple(source.bounds)
    with pytest.raises(DatumMismatchError, match="VERTICAL_DATUM"):
        download_window(str(raster), extent, tmp_path / "out.tif", epsg=3979)


def test_calgary_west_2020_guideline_sigma_and_source() -> None:
    from slopepack.sources import hrdem

    assert hrdem._GUIDELINE_SIGMA_M == 0.10  # 0.196 m at 95% divided by 1.96
    assert "guideline target, not measured" in hrdem._GUIDELINE_SOURCE
    assert round(0.196 / 1.96, 12) == hrdem._GUIDELINE_SIGMA_M
