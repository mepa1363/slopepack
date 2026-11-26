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

    return HrdemClient(httpx.Client(transport=httpx.MockTransport(handler)))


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
