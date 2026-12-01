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

from slopepack.geodesy import DatumMismatchError
from slopepack.qa_calibration import content_sha256
from slopepack.steps.dem import DemSelectionError
from slopepack.steps.surfaces import acquire_surfaces, read_surfaces
from tests.conftest import FOOTPRINT
from tests.surface_pair import ROOF_M, Catalogue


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


def test_the_newest_project_is_skipped_when_it_covers_only_part_of_the_lot(
    city_lot, tmp_path, monkeypatch
) -> None:
    lot, serve = city_lot
    catalogue = serve()
    older = catalogue.items[0]  # 2020, served hrefs
    newer = replace(
        older,
        id="NRCAN-Newer_utm11_2023-1m",
        acquired="2023-06-01",
        dtm_href="https://example.org/newer-dtm.tif",
        dsm_href="https://example.org/newer-dsm.tif",
    )
    catalogue.items = [older, newer]
    asked: list[str] = []

    def coverage(href, *args, **kwargs):
        asked.append(href)
        return 0.5 if "newer" in href else 1.0

    monkeypatch.setattr("slopepack.steps.surfaces.coverage_fraction", coverage)
    assert acquire_surfaces(lot, catalogue, tmp_path / "bundle").project == older.id
    assert asked[0].startswith("https://example.org/newer")  # the newest was tried first


def test_selection_stops_at_the_first_covering_project(city_lot, tmp_path, monkeypatch) -> None:
    lot, serve = city_lot
    catalogue = serve()
    first = catalogue.items[0]
    other = replace(first, id="NRCAN-Old_utm11_2012-1m", acquired="2012-01-01")
    catalogue.items = [other, first]
    asked: list[str] = []
    monkeypatch.setattr(
        "slopepack.steps.surfaces.coverage_fraction",
        lambda href, *a, **k: asked.append(href) or 1.0,
    )
    acquire_surfaces(lot, catalogue, tmp_path / "bundle")
    assert len(asked) == 2  # DTM and DSM of the newest project only


def test_a_date_tie_goes_to_the_finer_grid_then_the_id(city_lot, tmp_path, monkeypatch) -> None:
    lot, serve = city_lot
    catalogue = serve()
    fine = catalogue.items[0]
    coarse = replace(
        fine, id="NRCAN-Coarse_utm11_2020-2m", resolution_m=2.0,
        dtm_href="https://example.org/coarse-dtm.tif", dsm_href="https://example.org/coarse-dsm.tif",
    )  # fmt: skip
    catalogue.items = [coarse, fine]
    assert acquire_surfaces(lot, catalogue, tmp_path / "a").project == fine.id
    twin = replace(fine, id="NRCAN-A-twin_utm11_2020-1m")  # same date and grid, earlier id
    catalogue.items = [fine, twin]
    assert acquire_surfaces(lot, catalogue, tmp_path / "b").project == twin.id


def test_a_cached_bundle_is_refused_when_the_accuracy_in_force_differs(
    city_lot, tmp_path, monkeypatch
) -> None:
    from slopepack.steps.surfaces import VerticalAccuracy

    lot, serve = city_lot
    output = tmp_path / "bundle"
    receipt = acquire_surfaces(lot, serve(), output)  # no figure recorded
    assert acquire_surfaces(lot, None, output) == receipt  # nothing new in force: reuse
    with pytest.raises(ValueError, match="different vertical accuracy"):
        acquire_surfaces(lot, None, output, vertical_accuracy=VerticalAccuracy(0.3, "RMSE note"))
    monkeypatch.setitem(
        __import__("slopepack.sources.hrdem", fromlist=["x"]).PROJECT_VERTICAL_ACCURACY_M,
        receipt.project,
        (0.25, "project metadata RMSE"),
    )
    with pytest.raises(ValueError, match="different vertical accuracy"):
        acquire_surfaces(lot, None, output)
    again = tmp_path / "again"
    figure = VerticalAccuracy(0.2, "RMSE note")
    kept = acquire_surfaces(lot, serve(), again, vertical_accuracy=figure)
    assert acquire_surfaces(lot, None, again, vertical_accuracy=figure) == kept
    with pytest.raises(ValueError, match="different vertical accuracy"):
        acquire_surfaces(lot, None, again, vertical_accuracy=VerticalAccuracy(0.4, "RMSE note"))
