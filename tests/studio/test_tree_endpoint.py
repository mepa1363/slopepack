"""Studio stores the homeowner's tree decisions and re-prepares the preview, like the eave."""

import json
from datetime import date

import pytest
from pydantic import ValidationError

from slopepack.pack_structures import TREES_FILE, tree_fingerprint
from slopepack.sources import hrdem
from slopepack.steps.derive import derive
from slopepack.studio import engine
from slopepack.studio.core import Job, StudioError, studio_dir
from slopepack.studio.server import TreeRequest

DAY = date(2026, 12, 1)
PROJECT = "NRCAN-Pair_utm11_2020-1m"
OUTSIDE = (705_031.5, 5_659_031.5, 5.0)
FP = tree_fingerprint(OUTSIDE[0], OUTSIDE[1])


@pytest.fixture
def built(city_lot, monkeypatch):
    if not engine.VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lot, serve = city_lot
    monkeypatch.setitem(hrdem.PROJECT_VERTICAL_ACCURACY_M, PROJECT, (0.3, "test record"))
    catalogue = serve(epsg=2955, tree=OUTSIDE)
    derive(lot)
    monkeypatch.setattr(engine, "HrdemClient", lambda http: catalogue)
    monkeypatch.setattr(engine, "_select", lambda *a, **k: {"dls": None})
    monkeypatch.setattr(engine, "dem", lambda *a, **k: {})
    monkeypatch.setattr(engine, "clip", lambda *a, **k: {})
    monkeypatch.setattr(engine, "derive", lambda *a, **k: {})
    studio_dir(lot).mkdir(exist_ok=True)
    engine.build(lot, job(lot), 0, None, None)
    return lot


def job(lot) -> Job:
    return Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []})


def trees(lot) -> list[dict]:
    path = studio_dir(lot) / "previews" / engine.state(lot)["preview_id"] / "pack.json"
    return json.loads(path.read_bytes())["structures"]["trees"]


def test_removing_then_restoring_a_tree_updates_the_preview_and_revision(built) -> None:
    lot = built
    (tree,) = trees(lot)
    assert tree["fingerprint"] == FP and tree["outside_parcel_m"] == 1.5
    engine.confirm_tree(lot, job(lot), 1, FP, "removed", today=DAY)
    assert engine.state(lot)["revision"] == 2
    assert trees(lot)[0]["status"] == "removed"
    assert (
        json.loads((lot.root / TREES_FILE).read_text())["decisions"][FP]["decided"] == "2026-12-01"
    )
    engine.confirm_tree(lot, job(lot), 2, FP, None, today=DAY)
    assert trees(lot)[0]["status"] == "inferred" and not (lot.root / TREES_FILE).exists()


def test_confirming_a_tree_is_stored_as_user_confirmed(built) -> None:
    lot = built
    engine.confirm_tree(lot, job(lot), 1, FP, "user-confirmed", today=DAY)
    assert trees(lot)[0]["status"] == "user-confirmed"


def test_a_stale_revision_changes_nothing(built) -> None:
    lot = built
    with pytest.raises(StudioError) as err:
        engine.confirm_tree(lot, job(lot), 0, FP, "removed", today=DAY)
    assert err.value.code == "stale_revision" and not (lot.root / TREES_FILE).exists()


def test_a_decision_on_a_tree_that_is_not_a_candidate_is_refused(built) -> None:
    lot = built
    with pytest.raises(StudioError) as err:
        engine.confirm_tree(lot, job(lot), 1, tree_fingerprint(1.0, 2.0), "removed", today=DAY)
    assert err.value.code == "no_tree" and not (lot.root / TREES_FILE).exists()


def test_a_failed_rebuild_rolls_the_decision_back(built, monkeypatch) -> None:
    lot = built

    def boom(*a, **k):
        raise RuntimeError("viewer build failed")

    monkeypatch.setattr(engine, "preview_pack", boom)
    with pytest.raises(RuntimeError):
        engine.confirm_tree(lot, job(lot), 1, FP, "removed", today=DAY)
    assert not (lot.root / TREES_FILE).exists() and engine.state(lot)["revision"] == 1


def test_clearing_with_no_fingerprint_removes_every_decision(built) -> None:
    lot = built
    (lot.root / TREES_FILE).write_text(
        json.dumps(
            {"version": 1, "decisions": {"0" * 16: {"status": "removed", "decided": "2026-01-01"}}}
        )
    )
    engine.confirm_tree(lot, job(lot), 1, None, None, clear_all=True, today=DAY)
    assert not (lot.root / TREES_FILE).exists()


def test_clearing_every_decision_must_be_asked_for_explicitly(built) -> None:
    lot = built
    engine.confirm_tree(lot, job(lot), 1, FP, "removed", today=DAY)
    with pytest.raises(StudioError) as err:
        engine.confirm_tree(lot, job(lot), 2, None, None, today=DAY)
    assert err.value.code == "invalid" and "clear_all" in str(err.value)
    assert (lot.root / TREES_FILE).exists() and engine.state(lot)["revision"] == 2


def test_the_request_needs_a_fingerprint_for_a_decision() -> None:
    TreeRequest.model_validate({"expected_revision": 1, "fingerprint": FP, "decision": "removed"})
    TreeRequest.model_validate({"expected_revision": 1, "fingerprint": FP, "decision": None})
    TreeRequest.model_validate({"expected_revision": 1, "clear_all": True})
    for bad in (
        {"fingerprint": None, "decision": None},  # clearing everything is never the default
        {"clear_all": True, "fingerprint": FP},
        {"clear_all": True, "decision": "removed"},
    ):
        with pytest.raises(ValidationError):
            TreeRequest.model_validate({"expected_revision": 1, **bad})
    for bad in (
        {"fingerprint": None, "decision": "removed"},
        {"fingerprint": "xyz", "decision": None},
    ):
        with pytest.raises(ValidationError):
            TreeRequest.model_validate({"expected_revision": 1, **bad})
