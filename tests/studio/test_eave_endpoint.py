"""Studio stores a homeowner's confirmed eave height and re-prepares the preview (P1b).

No network: a recorded catalogue stands in for HRDEM. The accuracy is recorded for the test
project, so the heights are `inferred` (otherwise they are `unknown` and nothing can be confirmed).
"""

import hashlib
import json
from datetime import date

import pytest
from pydantic import ValidationError
from tests.conftest import box

from slopepack.pack_structures import EAVE_FILE, write_eave_confirmation
from slopepack.sources import hrdem
from slopepack.steps.clip import clip
from slopepack.steps.derive import derive
from slopepack.studio import engine
from slopepack.studio.core import Job, StudioError, studio_dir
from slopepack.studio.server import EaveRequest

DAY = date(2026, 12, 1)
HOUSE = hashlib.sha256(b"100.0|705015.0|5659015.0").hexdigest()[:16]  # the fixture's house
PROJECT = "NRCAN-Pair_utm11_2020-1m"


def make_built(city_lot, monkeypatch, *, far_house: bool = False):
    """A lot with a Studio preview whose heights are inferred, at revision 1.

    far_house adds a second footprint outside the height raster: its building is `unknown`.
    """
    if not engine.VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lot, serve = city_lot
    if far_house:
        path = lot.work / "site.json"
        site = json.loads(path.read_text())
        site["footprints"].append(
            {
                "kind": "house",
                "area_m2": 100.0,
                "geometry": box((705_200, 5_659_200, 705_210, 5_659_210)),
            }
        )
        path.write_text(json.dumps(site))
        clip(lot)  # the accepted clip is bound to site.json
    monkeypatch.setitem(hrdem.PROJECT_VERTICAL_ACCURACY_M, PROJECT, (0.3, "test record"))
    catalogue = serve(epsg=2955)
    derive(lot)
    monkeypatch.setattr(engine, "HrdemClient", lambda http: catalogue)
    monkeypatch.setattr(engine, "_select", lambda *a, **k: {"dls": None})
    monkeypatch.setattr(engine, "dem", lambda *a, **k: {})
    monkeypatch.setattr(engine, "clip", lambda *a, **k: {})
    monkeypatch.setattr(engine, "derive", lambda *a, **k: {})
    studio_dir(lot).mkdir(exist_ok=True)
    engine.build(lot, job(lot), 0, None, None)
    return lot


@pytest.fixture
def built(city_lot, monkeypatch):
    return make_built(city_lot, monkeypatch)


@pytest.fixture
def built_with_far_house(city_lot, monkeypatch):
    return make_built(city_lot, monkeypatch, far_house=True)


def job(lot) -> Job:
    return Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []})


def preview(lot) -> dict:
    state = engine.state(lot)
    path = studio_dir(lot) / "previews" / state["preview_id"] / "pack.json"
    return json.loads(path.read_bytes())


def test_confirming_an_eave_updates_the_pack_state_and_revision(built) -> None:
    lot = built
    before = engine.state(lot)["preview_id"]
    result = engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    state = engine.state(lot)
    assert state["revision"] == 2 and state["preview_id"] == result["preview_id"] != before
    (house,) = preview(lot)["structures"]["buildings"]
    assert house["eave"]["value_m"] == 6.25
    assert house["eave"]["status"] == "user-confirmed"
    assert house["eave"]["sigma_v_m"] == 0.1
    assert house["eave"]["confirmed"] == "2026-12-01"
    assert house["eave"]["estimate_m"] == 6.0
    assert json.loads((lot.root / EAVE_FILE).read_text())["confirmations"] == {
        HOUSE: {"height_m": 6.25, "confirmed": "2026-12-01"}
    }


def test_clearing_returns_to_the_estimate(built) -> None:
    lot = built
    engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    engine.confirm_eave(lot, job(lot), 2, 0, None, today=DAY)
    assert engine.state(lot)["revision"] == 3
    assert preview(lot)["structures"]["buildings"][0]["eave"] is None
    assert not (lot.root / EAVE_FILE).exists()


def test_a_stale_revision_changes_nothing(built) -> None:
    lot = built
    with pytest.raises(StudioError) as err:
        engine.confirm_eave(lot, job(lot), 0, 0, 6.25, today=DAY)
    assert err.value.code == "stale_revision"
    assert not (lot.root / EAVE_FILE).exists()


def test_a_footprint_without_an_estimate_is_refused_with_a_reason(built) -> None:
    lot = built
    with pytest.raises(StudioError) as err:
        engine.confirm_eave(lot, job(lot), 1, 3, 6.25, today=DAY)
    assert err.value.code == "no_heights"
    assert "no height estimate" in str(err.value)
    assert not (lot.root / EAVE_FILE).exists()


def test_unknown_heights_cannot_be_confirmed(city_lot, monkeypatch) -> None:
    if not engine.VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lot, serve = city_lot  # no recorded accuracy for the project: heights are unknown
    catalogue = serve(epsg=2955)
    derive(lot)
    for name, value in (
        ("HrdemClient", lambda http: catalogue),
        ("_select", lambda *a, **k: {"dls": None}),
    ):
        monkeypatch.setattr(engine, name, value)
    for name in ("dem", "clip", "derive"):
        monkeypatch.setattr(engine, name, lambda *a, **k: {})
    studio_dir(lot).mkdir(exist_ok=True)
    engine.build(lot, job(lot), 0, None, None)
    with pytest.raises(StudioError) as err:
        engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    assert err.value.code == "no_heights" and "unknown" in str(err.value)
    assert not (lot.root / EAVE_FILE).exists()
    # ... but a stale confirmation can still be removed when heights are unknown
    write_eave_confirmation(lot.root, "0123456789abcdef", 6.0, DAY)
    engine.confirm_eave(lot, job(lot), 1, None, None, today=DAY)
    assert not (lot.root / EAVE_FILE).exists()
    assert engine.state(lot)["revision"] == 2


def test_a_failed_preview_rolls_the_confirmation_back(built, monkeypatch) -> None:
    lot = built

    def fail(*args, **kwargs):
        raise ValueError("preview failed")

    monkeypatch.setattr(engine, "preview_pack", fail)
    with pytest.raises(ValueError, match="preview failed"):
        engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    assert not (lot.root / EAVE_FILE).exists()
    assert engine.state(lot)["revision"] == 1


@pytest.mark.parametrize("height", [1.49, 15.01, 0, -2])
def test_the_request_refuses_an_implausible_height(height) -> None:
    with pytest.raises(ValidationError):
        EaveRequest.model_validate({"expected_revision": 1, "footprint": 0, "height_m": height})


def test_the_request_accepts_the_range_ends_and_null() -> None:
    for height in (1.5, 15.0, None):
        request = EaveRequest.model_validate(
            {"expected_revision": 1, "footprint": 0, "height_m": height}
        )
        assert request.height_m == height


def test_a_stale_confirmation_is_listed_and_can_be_cleared_with_no_footprint(built) -> None:
    lot = built
    write_eave_confirmation(lot.root, "0123456789abcdef", 6.0, DAY)  # matches no building
    engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)  # any rebuild reads the file
    section = preview(lot)["structures"]
    assert section["unapplied_eaves"] == [{"height_m": 6.0, "confirmed": "2026-12-01"}]
    assert section["buildings"][0]["eave"]["value_m"] == 6.25
    engine.confirm_eave(lot, job(lot), 2, None, None, today=DAY)
    section = preview(lot)["structures"]
    assert section["unapplied_eaves"] == [] and section["buildings"][0]["eave"] is None
    assert not (lot.root / EAVE_FILE).exists()


def test_clearing_one_building_leaves_the_others(built) -> None:
    lot = built
    write_eave_confirmation(lot.root, "0123456789abcdef", 6.0, DAY)
    engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    engine.confirm_eave(lot, job(lot), 2, 0, None, today=DAY)
    assert list(json.loads((lot.root / EAVE_FILE).read_text())["confirmations"]) == [
        "0123456789abcdef"
    ]


def test_a_fused_surface_has_its_own_error_code(built) -> None:
    lot = built
    engine.save_state(lot, {**engine.state(lot), "surface": "fused"})
    with pytest.raises(StudioError) as err:
        engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    assert err.value.code == "fused_surface" and "scan-refined" in str(err.value)
    with pytest.raises(StudioError) as cleared:  # clearing would rebuild the wrong surface too
        engine.confirm_eave(lot, job(lot), 1, None, None, today=DAY)
    assert cleared.value.code == "fused_surface"
    assert not (lot.root / EAVE_FILE).exists()


def test_a_project_without_a_preview_has_its_own_error_code(built) -> None:
    lot = built
    state = {k: v for k, v in engine.state(lot).items() if k != "preview_id"}
    engine.save_state(lot, state)
    with pytest.raises(StudioError) as err:
        engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=DAY)
    assert err.value.code == "no_preview" and "no site preview" in str(err.value)


def test_a_height_needs_its_footprint() -> None:
    with pytest.raises(ValidationError):
        EaveRequest.model_validate({"expected_revision": 1, "height_m": 6.0})
    clear = EaveRequest.model_validate({"expected_revision": 1, "height_m": None})
    assert clear.footprint is None
