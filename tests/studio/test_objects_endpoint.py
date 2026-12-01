"""Studio adds, moves, turns and deletes design objects; the engine recomputes the checks."""

import json
from datetime import date

import pytest
from pydantic import ValidationError
from shapely.geometry import shape

from slopepack import gdalcli
from slopepack.options import load_options
from slopepack.studio import design, engine
from slopepack.studio import objects as studio_objects
from slopepack.studio.core import Job, StudioError, studio_dir
from slopepack.studio.server import ObjectAddRequest, ObjectUpdateRequest

DAY = date(2026, 12, 1)
DECK, FENCE = "d" * 32, "f" * 32
PROJECT = "NRCAN-Pair_utm11_2020-1m"


def job(lot) -> Job:
    return Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []})


def add_deck(lot, expected=2, x=705_025.0, y=5_659_030.0, **kw):
    return studio_objects.add_object(
        lot, job(lot), expected, kind="deck", option="A", x=x, y=y, object_id=DECK,
        today=DAY, **kw,
    )  # fmt: skip


def draft_objects(lot) -> list[dict]:
    return engine.state(lot)["draft"]["objects"]


def checked_objects(lot) -> list[dict]:
    state = engine.state(lot)
    pack = studio_dir(lot) / "previews" / state["check_preview_id"] / "pack.json"
    (option,) = json.loads(pack.read_bytes())["checks"]["options"]
    return option["objects"]


def test_adding_a_deck_by_a_point_stores_an_engine_footprint_and_checks_it(lot_at_2) -> None:
    lot = lot_at_2
    result = add_deck(lot)
    state = engine.state(lot)
    assert state["revision"] == 3 and result["check_revision"] == 3
    (deck,) = draft_objects(lot)
    assert (deck["kind"], deck["option"], deck["heading_deg"], deck["status"]) == (
        "deck", "A", 0.0, "designed",
    )  # fmt: skip
    footprint = shape(deck["geometry_projected"])
    assert footprint.area == pytest.approx(17.28)
    assert (footprint.centroid.x, footprint.centroid.y) == pytest.approx((705_025.0, 5_659_030.0))
    assert deck["params"]["top_m_above_ground"] == {"value": 0.6, "source": "default"}
    assert (
        deck["provenance"]["source"] == "studio" and deck["provenance"]["acquired"] == "2026-12-01"
    )
    assert deck["provenance"]["sigma_v_m"] > 0  # the ground sigma under it, from the engine
    assert [o.studio_id for o in load_options(lot.root / "options.gpkg").objects] == [DECK]
    assert design.checks(lot)["status"] == "current"
    (checked,) = checked_objects(lot)
    assert checked["id"] == DECK and checked["footprint_area_m2"]["value"] == pytest.approx(17.28)
    names = {c["name"]: c["status"] for c in checked["checks"]}
    # 2.6 m inside the east line is within 2 sigma (4 m) of the City outline: not decided
    assert names["inside_lot"] == "unknown" and names["deck_min_setback"] == "unknown"
    assert state["undo"][-1]["objects"] == []  # the edit is one undo step


def test_moving_an_object_moves_its_footprint_and_recomputes_the_checks(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    studio_objects.update_object(lot, job(lot), 3, DECK, x=705_036.0, y=5_659_030.0, today=DAY)
    (deck,) = draft_objects(lot)
    assert shape(deck["geometry_projected"]).centroid.x == pytest.approx(705_036.0)
    assert shape(deck["geometry_projected"]).area == pytest.approx(17.28)
    assert engine.state(lot)["revision"] == 4
    inside = {c["name"]: c["status"] for c in checked_objects(lot)[0]["checks"]}["inside_lot"]
    assert (
        inside == "fail"
    )  # 6 m past the parcel line, beyond 2 sigma: placed, and the engine says so


def test_turning_an_object_changes_its_heading_and_footprint(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    studio_objects.update_object(lot, job(lot), 3, DECK, heading_deg=90.0, today=DAY)
    (deck,) = draft_objects(lot)
    x0, y0, x1, y1 = shape(deck["geometry_projected"]).bounds
    assert deck["heading_deg"] == 90.0
    assert (round(x1 - x0, 6), round(y1 - y0, 6)) == (4.8, 3.6)


def test_a_fence_is_dragged_from_a_start_to_an_end_point(lot_at_2) -> None:
    lot = lot_at_2
    studio_objects.add_object(
        lot, job(lot), 2, kind="fence", option="A", x=705_010.0, y=5_659_030.0,
        end=(705_013.0, 5_659_034.0), object_id=FENCE, today=DAY,
    )  # fmt: skip
    (fence,) = draft_objects(lot)
    assert fence["geometry_projected"]["type"] == "LineString"
    assert shape(fence["geometry_projected"]).length == pytest.approx(5.0)
    assert fence["params"] == {"height_m": {"value": 1.8, "source": "default"}}
    assert checked_objects(lot)[0]["length_m"]["value"] == pytest.approx(5.0)


def test_deleting_an_object_removes_it_and_the_last_one_removes_the_design(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    studio_objects.remove_object(lot, job(lot), 3, DECK)
    assert draft_objects(lot) == [] and engine.state(lot)["revision"] == 4
    assert not (lot.root / "options.gpkg").exists()  # nothing left to check
    assert not (lot.work / "checks.json").exists()
    assert design.checks(lot)["status"] == "missing"
    add_deck(lot, expected=4)  # and a new object brings the design back
    assert design.checks(lot)["status"] == "current"


def test_deleting_one_of_two_objects_keeps_the_other_checked(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    studio_objects.add_object(
        lot, job(lot), 3, kind="planting", option="A", x=705_025.0, y=5_659_035.0,
        object_id="b" * 32, today=DAY,
    )  # fmt: skip
    studio_objects.remove_object(lot, job(lot), 4, DECK)
    assert [o["id"] for o in checked_objects(lot)] == ["b" * 32]
    assert checked_objects(lot)[0]["soil_to_add_m3"]["value"] == pytest.approx(1.08)


def test_a_stale_revision_changes_nothing(lot_at_2) -> None:
    lot = lot_at_2
    with pytest.raises(StudioError) as err:
        add_deck(lot, expected=1)
    assert err.value.code == "stale_revision"
    assert draft_objects(lot) == [] and not (lot.root / "options.gpkg").exists()


def test_an_object_needs_an_option_that_exists(lot_at_2) -> None:
    lot = lot_at_2
    with pytest.raises(StudioError) as err:
        studio_objects.add_object(
            lot, job(lot), 2, kind="deck", option="B", x=705_025.0, y=5_659_030.0,
            object_id=DECK, today=DAY,
        )  # fmt: skip
    assert err.value.code == "no_option"


def test_an_unknown_object_is_refused(lot_at_2) -> None:
    lot = lot_at_2
    with pytest.raises(StudioError) as err:
        studio_objects.remove_object(lot, job(lot), 2, "e" * 32)
    assert err.value.code == "no_object"


def test_a_failed_check_rolls_the_whole_edit_back(lot_at_2, monkeypatch) -> None:
    lot = lot_at_2
    add_deck(lot)
    before = (lot.root / "options.gpkg").read_bytes()

    def boom(*a, **k):
        raise RuntimeError("check failed")

    monkeypatch.setattr(design, "check", boom)
    with pytest.raises(RuntimeError):
        studio_objects.update_object(lot, job(lot), 3, DECK, heading_deg=90.0, today=DAY)
    assert engine.state(lot)["revision"] == 3 and draft_objects(lot)[0]["heading_deg"] == 0.0
    assert (lot.root / "options.gpkg").read_bytes() == before
    assert design.checks(lot)["status"] == "current"


def test_a_fence_needs_a_length(lot_at_2) -> None:
    lot = lot_at_2
    with pytest.raises(StudioError, match="no length"):
        studio_objects.add_object(
            lot, job(lot), 2, kind="fence", option="A", x=705_010.0, y=5_659_030.0,
            end=(705_010.0, 5_659_030.0), object_id=FENCE, today=DAY,
        )  # fmt: skip


def test_the_requests_validate_their_input() -> None:
    ObjectAddRequest.model_validate(
        {"expected_revision": 2, "kind": "deck", "option": "A", "x": 705025.0, "y": 5659030.0}
    )
    for bad in (
        {"kind": "gazebo"},
        {"x": 5.0},  # not an EPSG:2955 coordinate
        {"end_x": 705026.0},  # an end needs both
        {"heading_deg": 360.0},
    ):
        body = {
            "expected_revision": 2,
            "kind": "deck",
            "option": "A",
            "x": 705025.0,
            "y": 5659030.0,
        }
        with pytest.raises(ValidationError):
            ObjectAddRequest.model_validate({**body, **bad})
    ObjectUpdateRequest.model_validate({"expected_revision": 3, "heading_deg": 90.0})
    with pytest.raises(ValidationError):
        ObjectUpdateRequest.model_validate({"expected_revision": 3})  # changes nothing
    with pytest.raises(ValidationError):
        ObjectUpdateRequest.model_validate({"expected_revision": 3, "x": 705025.0})  # needs y


def test_gdal_is_available() -> None:
    assert gdalcli.shutil.which("ogr2ogr")


def test_the_http_routes_add_move_and_delete_with_revision_checks(lot_at_2) -> None:
    import threading
    import time

    import httpx

    from slopepack.studio.server import make_server

    lot = lot_at_2
    with make_server(lot.root.parent, port=0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            headers = {"X-Studio-Session": server.session, "Origin": origin}
            with httpx.Client(base_url=origin, trust_env=False, headers=headers) as client:
                (project,) = client.get("/api/v1/projects").json()
                base = f"/api/v1/projects/{project['id']}"

                def finish(response) -> dict:
                    assert response.status_code == 202, response.text
                    path = f"/api/v1/jobs/{response.json()['id']}"
                    for _ in range(600):
                        data = client.get(path).json()
                        if data["state"] not in ("queued", "running"):
                            return data
                        time.sleep(0.2)
                    raise AssertionError("job did not finish")

                added = finish(client.post(f"{base}/objects", json={
                    "expected_revision": 2, "kind": "pergola", "option": "A",
                    "x": 705025.0, "y": 5659030.0}))  # fmt: skip
                assert added["state"] == "succeeded", added
                (placed,) = draft_objects(lot)
                url = f"{base}/objects/{placed['id']}"
                moved = finish(client.put(url, json={"expected_revision": 3, "heading_deg": 90.0}))
                assert (
                    moved["state"] == "succeeded" and draft_objects(lot)[0]["heading_deg"] == 90.0
                )
                stale = finish(client.request("DELETE", url, json={"expected_revision": 3}))
                assert stale["state"] == "failed" and stale["error"]["code"] == "stale_revision"
                gone = finish(client.request("DELETE", url, json={"expected_revision": 4}))
                assert gone["state"] == "succeeded" and draft_objects(lot) == []
                body = {"expected_revision": 5, "option": "A", "x": 1.0, "y": 1.0}
                bad = client.post(f"{base}/objects", json={**body, "kind": "gazebo"})
                assert bad.status_code == 422
        finally:
            server.shutdown()
            thread.join()


def test_deleting_the_last_object_refuses_an_options_file_edited_elsewhere(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    path = lot.root / "options.gpkg"
    edited = path.read_bytes() + b"\0"  # someone changed the file outside Studio
    path.write_bytes(edited)
    with pytest.raises(StudioError) as err:
        studio_objects.remove_object(lot, job(lot), 3, DECK)
    assert err.value.code == "external_options"
    assert path.read_bytes() == edited and draft_objects(lot)[0]["id"] == DECK
    assert engine.state(lot)["revision"] == 3


def test_deleting_the_last_object_refuses_unsaved_qgis_edits(lot_at_2) -> None:
    from slopepack.options import OptionsError

    lot = lot_at_2
    add_deck(lot)
    (lot.root / "options.gpkg-wal").write_bytes(b"unsaved")
    with pytest.raises(OptionsError, match="unsaved changes"):
        studio_objects.remove_object(lot, job(lot), 3, DECK)
    assert (lot.root / "options.gpkg").is_file() and engine.state(lot)["revision"] == 3


def test_a_place_far_outside_the_terrain_is_refused_before_any_sampling(
    lot_at_2, monkeypatch
) -> None:
    lot = lot_at_2

    def never(*a, **k):
        raise AssertionError("the ground was sampled for an object that is not near the terrain")

    monkeypatch.setattr(studio_objects, "sample_ground", never)
    with pytest.raises(StudioError) as err:
        studio_objects.add_object(
            lot, job(lot), 2, kind="deck", option="A", x=900_000.0, y=5_659_030.0,
            object_id=DECK, today=DAY,
        )  # fmt: skip
    assert err.value.code == "outside_terrain" and "terrain" in str(err.value)
    assert draft_objects(lot) == [] and engine.state(lot)["revision"] == 2


def test_moving_an_object_far_outside_the_terrain_is_refused_too(lot_at_2) -> None:
    lot = lot_at_2
    add_deck(lot)
    with pytest.raises(StudioError) as err:
        studio_objects.update_object(lot, job(lot), 3, DECK, x=900_000.0, y=5_659_030.0, today=DAY)
    assert err.value.code == "outside_terrain" and engine.state(lot)["revision"] == 3
