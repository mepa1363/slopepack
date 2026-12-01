"""Studio's build acquires building heights when the catalogue offers a DSM, and never fails
because it does not (ADR 0022). No network: a recorded catalogue stands in for HRDEM."""

import json
from unittest.mock import Mock

import httpx
import pytest
from tests.surface_pair import Catalogue

from slopepack.steps.derive import derive
from slopepack.studio import engine
from slopepack.studio.core import ENGINE_FILES, Job, studio_dir


def test_the_bundle_is_part_of_the_rollback_set() -> None:
    # A failed rebuild must restore the bundle that matches the restored ground.
    assert "observations" in ENGINE_FILES


def test_heights_are_acquired_into_the_lot_and_replayed_offline(city_lot) -> None:
    lot, serve = city_lot
    result = engine.acquire_structures(lot, serve())
    assert result["status"] == "available"
    assert result["project"] == "NRCAN-Pair_utm11_2020-1m"
    assert result["acquired"] == "2020-10-08"
    assert (lot.root / "observations" / "observations.json").is_file()
    offline = Mock(spec=Catalogue)
    again = engine.acquire_structures(lot, offline)
    assert again == result
    offline.search.assert_not_called()


def test_no_covering_project_is_recorded_not_raised(city_lot) -> None:
    lot, _ = city_lot
    result = engine.acquire_structures(lot, Catalogue([]))
    assert result["status"] == "unavailable"
    assert "no HRDEM coverage" in result["reason"]
    assert not (lot.root / "observations").exists()


def test_a_catalogue_without_a_dsm_is_recorded_with_its_reason(city_lot) -> None:
    from dataclasses import replace

    lot, serve = city_lot
    catalogue = serve()
    catalogue.items = [replace(catalogue.items[0], dsm_href=None)]
    result = engine.acquire_structures(lot, catalogue)
    assert result["status"] == "unavailable" and "DSM" in result["reason"]


def test_a_network_failure_is_recorded_as_retryable(city_lot) -> None:
    lot, _ = city_lot

    class Offline(Catalogue):
        def search(self, bbox):
            raise httpx.ConnectError("no route")

    result = engine.acquire_structures(lot, Offline([]))
    assert result["status"] == "unavailable" and result["retryable"] is True
    assert "could not be reached" in result["reason"]


def test_a_recorded_accuracy_that_differs_from_the_cached_bundle_re_acquires(
    city_lot, monkeypatch
) -> None:
    from slopepack.sources import hrdem

    lot, serve = city_lot
    first = engine.acquire_structures(lot, serve())
    assert first["vertical_accuracy_m"] is None
    monkeypatch.setitem(
        hrdem.PROJECT_VERTICAL_ACCURACY_M, first["project"], (0.25, "project metadata RMSE")
    )
    second = engine.acquire_structures(lot, serve())
    assert second["status"] == "available" and second["vertical_accuracy_m"] == 0.25


@pytest.mark.parametrize("damage", ["garbage", "missing"])
def test_a_damaged_bundle_is_replaced(city_lot, damage) -> None:
    lot, serve = city_lot
    engine.acquire_structures(lot, serve())
    receipt = lot.root / "observations" / "observations.json"
    if damage == "garbage":
        receipt.write_text("{not json")
    else:
        receipt.unlink()
    assert engine.acquire_structures(lot, serve())["status"] == "available"


def test_a_gdal_read_failure_is_retryable(city_lot) -> None:
    from rasterio.errors import RasterioIOError

    lot, _ = city_lot

    class Broken(Catalogue):
        def search(self, bbox):
            raise RasterioIOError("HTTP error 503")

    result = engine.acquire_structures(lot, Broken([]))
    assert result["status"] == "unavailable" and result["retryable"] is True


def test_a_bundle_for_an_older_ground_is_replaced(city_lot) -> None:
    lot, serve = city_lot
    engine.acquire_structures(lot, serve())
    path = lot.root / "observations" / "observations.json"
    doc = json.loads(path.read_text())
    doc["accepted_ground"] = "0" * 64
    path.write_text(json.dumps(doc))
    result = engine.acquire_structures(lot, serve())
    assert result["status"] == "available"
    assert json.loads(path.read_text())["accepted_ground"] != "0" * 64


def test_a_stale_bundle_is_removed_when_no_replacement_exists(city_lot) -> None:
    lot, serve = city_lot
    engine.acquire_structures(lot, serve())
    path = lot.root / "observations" / "observations.json"
    doc = json.loads(path.read_text())
    doc["accepted_ground"] = "0" * 64
    path.write_text(json.dumps(doc))
    result = engine.acquire_structures(lot, Catalogue([]))
    assert result["status"] == "unavailable"
    assert not (lot.root / "observations").exists()  # a stale bundle would break the next pack


@pytest.mark.parametrize("offered", [True, False])
def test_build_continues_and_records_dsm_state(city_lot, monkeypatch, offered) -> None:
    if not engine.VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lot, serve = city_lot
    catalogue = serve() if offered else Catalogue([])
    derive(lot)
    monkeypatch.setattr(engine, "HrdemClient", lambda http: catalogue)
    monkeypatch.setattr(engine, "_select", lambda *a, **k: {"dls": None})
    monkeypatch.setattr(engine, "dem", lambda *a, **k: {})
    monkeypatch.setattr(engine, "clip", lambda *a, **k: {})
    monkeypatch.setattr(engine, "derive", lambda *a, **k: {})
    studio_dir(lot).mkdir(exist_ok=True)
    job = Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []})
    result = engine.build(lot, job, 0, None, None)
    state = engine.state(lot)
    assert result["dsm"] == state["dsm"]
    assert state["revision"] == 1 and state["preview_id"]
    assert state["dsm"]["status"] == ("available" if offered else "unavailable")
    names = [step["name"] for step in job.read()["steps"]]
    assert "Acquire building heights" in names and "Prepare site viewer" in names
    pack = json.loads(
        (studio_dir(lot) / "previews" / state["preview_id"] / "pack.json").read_bytes()
    )
    assert ("structures" in pack) is offered
