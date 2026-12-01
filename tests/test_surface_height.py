"""A lot whose ground is not HRDEM can still take heights from the federal pair (ADR 0022).

The pair is an independent observation: height = DSM minus DTM of ONE project, applied over the
lot's accepted ground. No network: the HRDEM windows are written by a recorded stand-in.
"""

import json
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from slopepack.geodesy import DatumMismatchError, get_transformer
from slopepack.qa_calibration import content_sha256
from slopepack.sources.hrdem import HrdemItem
from slopepack.steps.clip import clip
from slopepack.steps.dem import DemSelectionError
from slopepack.steps.surfaces import acquire_surfaces, read_surfaces
from tests.conftest import FOOTPRINT, NODATA, make_plane_lot

ROOF_M = 6.0
DSM_URL, DTM_URL = "https://example.org/pair-dsm.tif", "https://example.org/pair-dtm.tif"


def roof_cells(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """True where a cell centre in EPSG:2955 lies inside the synthetic roof."""
    x0, y0, x1, y1 = FOOTPRINT
    return (xs > x0) & (xs < x1) & (ys > y0) & (ys < y1)


def write_pair(
    folder: Path,
    epsg: int,
    offset: float,
    *,
    dsm_tag: str | None = None,
    nodata_dsm: bool = False,
) -> tuple[Path, Path]:
    """A 1 m DTM (plane + offset) and DSM (DTM plus a 6 m roof) around the lot, in ``epsg``."""
    to_native = get_transformer("EPSG:2955", f"EPSG:{epsg}")
    x0, y0, x1, y1 = to_native.transform_bounds(704_950, 5_658_950, 705_080, 5_659_090)
    west, north = float(int(x0)), float(int(y1) + 1)
    width, height = int(x1 - x0) + 2, int(y1 - y0) + 2
    cols, rows = np.meshgrid(np.arange(width) + 0.5, np.arange(height) + 0.5)
    back = get_transformer(f"EPSG:{epsg}", "EPSG:2955")
    xs, ys = back.transform(west + cols, north - rows)
    dtm = (1000.0 + 0.0 * (xs - 705_000) - 0.1 * (ys - 5_659_000) + offset).astype("float32")
    dsm = np.where(roof_cells(xs, ys), dtm + ROOF_M, dtm).astype("float32")
    if nodata_dsm:
        dsm[:] = NODATA
    paths = []
    for name, data in (("dtm", dtm), ("dsm", dsm)):
        path = folder / f"pair-{name}-{epsg}.tif"
        with rasterio.open(
            path, "w", driver="GTiff", width=width, height=height, count=1, dtype="float32",
            crs=f"EPSG:{epsg}", transform=from_origin(west, north, 1, 1), nodata=NODATA,
        ) as out:  # fmt: skip
            out.write(data, 1)
            if name == "dsm" and dsm_tag:
                out.update_tags(VERTICAL_DATUM=dsm_tag)
        paths.append(path)
    return paths[0], paths[1]


class Catalogue:
    """Stands in for HrdemClient: a search that returns recorded items."""

    def __init__(self, items: list[HrdemItem]) -> None:
        self.items = items
        self.boxes: list[tuple[float, float, float, float]] = []

    def search(self, bbox):
        self.boxes.append(bbox)
        return self.items

    def item(self, _):
        raise AssertionError("a non-HRDEM ground selects by search, not by the ground's own item")


@pytest.fixture
def city_lot(lot, tmp_path, monkeypatch):
    """A synthetic lot whose accepted ground is a City 20 cm style source, not HRDEM."""
    make_plane_lot(lot, a=0, b=-0.1)
    path = lot.work / "dem_sources.json"
    doc = json.loads(path.read_text())
    doc.update(kind="city20", collection="City of Calgary DEM 20 cm", licence="City terms")
    doc["selected"]["id"] = "CALGARY-DEM20-S0000000"
    path.write_text(json.dumps(doc))
    clip(lot)

    def serve(offset: float = 3.0, epsg: int = 3979, **fault):
        dtm, dsm = write_pair(tmp_path, epsg, offset, **fault)
        files = {DTM_URL: dtm, DSM_URL: dsm}

        def download(href, bounds, dest, *, epsg):
            from slopepack.sources.hrdem import download_window

            return download_window(str(files[href]), bounds, dest, epsg=epsg)

        monkeypatch.setattr("slopepack.steps.surfaces.download_window", download)
        monkeypatch.setattr("slopepack.steps.surfaces.coverage_fraction", lambda *a, **k: 1.0)
        item = HrdemItem("NRCAN-Pair_utm11_2020-1m", "2020-10-08", 1.0, epsg, DTM_URL, DSM_URL)
        return Catalogue([item])

    return lot, serve


def read(path: Path) -> np.ndarray:
    with rasterio.open(path) as src:
        return src.read(1, masked=True).astype("float64").filled(np.nan)


@pytest.mark.parametrize("epsg", [2955, 3979])
def test_city_ground_lot_gets_heights_not_a_refusal(city_lot, tmp_path, epsg) -> None:
    lot, serve = city_lot
    output = tmp_path / "bundle"
    receipt = acquire_surfaces(lot, serve(epsg=epsg), output)
    assert receipt.mode == "height-over-ground"
    assert receipt.project == "NRCAN-Pair_utm11_2020-1m"
    height = read(output / "height.tif")
    with rasterio.open(output / "height.tif") as src:
        xs, ys = src.xy(*np.indices(src.shape), offset="center")
    xs, ys = np.reshape(xs, height.shape), np.reshape(ys, height.shape)
    x0, y0, x1, y1 = FOOTPRINT
    deep = (xs > x0 + 2) & (xs < x1 - 2) & (ys > y0 + 2) & (ys < y1 - 2)
    far = ((xs < x0 - 2) | (xs > x1 + 2) | (ys < y0 - 2) | (ys > y1 + 2)) & np.isfinite(height)
    assert deep.any() and far.any()
    assert np.allclose(height[deep], ROOF_M, atol=1e-4)
    assert np.allclose(height[far], 0.0, atol=1e-4)
    assert receipt.paired_cells == int(np.isfinite(height).sum())
    # Offline replay: the bundle is bound to the accepted ground and needs no catalogue.
    assert acquire_surfaces(lot, None, output) == receipt
    assert read_surfaces(output, receipt.accepted_ground) == receipt


def test_the_pair_offset_cancels_and_the_ground_is_not_replaced(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    before = content_sha256(lot.work / "dem.tif")
    low = acquire_surfaces(lot, serve(offset=3.0), tmp_path / "low")
    high = acquire_surfaces(lot, serve(offset=250.0), tmp_path / "high")
    assert np.array_equal(
        read(tmp_path / "low/height.tif"), read(tmp_path / "high/height.tif"), equal_nan=True
    )
    dtm_low, dtm_high = read(tmp_path / "low/dtm.tif"), read(tmp_path / "high/dtm.tif")
    assert np.nanmax(np.abs(dtm_high - dtm_low - 247.0)) < 1e-3
    assert low.hashes["height.tif"] == high.hashes["height.tif"]
    assert content_sha256(lot.work / "dem.tif") == before  # the ground is never replaced


def test_receipt_leaves_accuracy_null_when_no_figure_exists(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    receipt = acquire_surfaces(lot, serve(), tmp_path / "bundle")
    assert receipt.vertical_accuracy_m is None
    assert receipt.vertical_accuracy_source is None


def test_receipt_records_a_recorded_accuracy_and_where_it_came_from(
    city_lot, tmp_path, monkeypatch
) -> None:
    lot, serve = city_lot
    monkeypatch.setitem(
        __import__("slopepack.sources.hrdem", fromlist=["x"]).PROJECT_VERTICAL_ACCURACY_M,
        "NRCAN-Pair_utm11_2020-1m",
        (0.3, "project metadata geodatabase, accuracy field (test record)"),
    )
    receipt = acquire_surfaces(lot, serve(), tmp_path / "bundle")
    assert receipt.vertical_accuracy_m == 0.3
    assert (
        receipt.vertical_accuracy_source
        == "project metadata geodatabase, accuracy field (test record)"
    )


def test_a_supplied_accuracy_needs_its_source(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    from slopepack.steps.surfaces import VerticalAccuracy

    receipt = acquire_surfaces(
        lot, serve(), tmp_path / "bundle", vertical_accuracy=VerticalAccuracy(0.2, "owner note")
    )
    assert (receipt.vertical_accuracy_m, receipt.vertical_accuracy_source) == (0.2, "owner note")
    with pytest.raises(ValueError, match="source"):
        VerticalAccuracy(0.2, "")
    with pytest.raises(ValueError, match="positive"):
        VerticalAccuracy(0.0, "note")


def test_the_search_uses_the_lot_in_geographic_nad83_csrs(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    catalogue = serve()
    acquire_surfaces(lot, catalogue, tmp_path / "bundle")
    (west, south, east, north) = catalogue.boxes[0]
    assert -114.5 < west < east < -113.5 and 50.5 < south < north < 51.5


def test_no_covering_project_is_a_selection_error_and_publishes_nothing(city_lot, tmp_path) -> None:
    lot, _ = city_lot
    output = tmp_path / "bundle"
    with pytest.raises(DemSelectionError, match="no HRDEM"):
        acquire_surfaces(lot, Catalogue([]), output)
    assert not output.exists()


def test_a_ground_only_project_has_no_heights(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    catalogue = serve()
    catalogue.items = [replace(catalogue.items[0], dsm_href=None)]
    with pytest.raises(DemSelectionError, match="DSM"):
        acquire_surfaces(lot, catalogue, tmp_path / "bundle")


def test_the_latest_complete_project_wins(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    catalogue = serve()
    older = replace(catalogue.items[0], id="NRCAN-Older_utm11_2012-1m", acquired="2012-08-01")
    catalogue.items = [older, catalogue.items[0]]
    assert acquire_surfaces(lot, catalogue, tmp_path / "bundle").project == (
        "NRCAN-Pair_utm11_2020-1m"
    )


def test_a_dsm_on_another_vertical_datum_is_refused(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    catalogue = serve(dsm_tag="CGVD28")
    output = tmp_path / "bundle"
    with pytest.raises(DatumMismatchError):
        acquire_surfaces(lot, catalogue, output)
    assert not output.exists()


def test_a_pair_with_no_common_coverage_does_not_publish(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    catalogue = serve(nodata_dsm=True)
    with pytest.raises(ValueError, match="no valid cells|common coverage"):
        acquire_surfaces(lot, catalogue, tmp_path / "bundle")
    assert not (tmp_path / "bundle").exists()


def test_a_project_that_does_not_cover_the_lot_is_not_chosen(
    city_lot, tmp_path, monkeypatch
) -> None:
    lot, serve = city_lot
    catalogue = serve()
    monkeypatch.setattr("slopepack.steps.surfaces.coverage_fraction", lambda *a, **k: 0.6)
    with pytest.raises(DemSelectionError, match="cover"):
        acquire_surfaces(lot, catalogue, tmp_path / "bundle")


def test_unknown_ground_kinds_are_still_refused(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    path = lot.work / "dem_sources.json"
    doc = json.loads(path.read_text())
    doc["kind"] = "mystery"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="source kind"):
        acquire_surfaces(lot, serve(), tmp_path / "bundle")


def test_a_stale_ground_revision_refuses_the_cached_bundle(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    output = tmp_path / "bundle"
    receipt = acquire_surfaces(lot, serve(), output)
    with pytest.raises(ValueError, match="different accepted ground"):
        read_surfaces(output, "0" * 64)
    assert receipt.accepted_ground != "0" * 64
    shutil.rmtree(output)
