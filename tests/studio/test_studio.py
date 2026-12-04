"""Exact-answer safety and persistence tests for the local Studio service."""

import http.client
import json
import threading
from functools import partial
from pathlib import Path

import httpx
import pytest

from slopepack.project import LotPaths, ProjectConfig
from slopepack.studio import delivery, engine
from slopepack.studio.core import Cancelled, Jobs, Projects, Transaction
from slopepack.studio.server import make_server


def test_registry_reopens_cli_lot_and_hides_symlinks(tmp_path):
    root = tmp_path / "lots"
    cli = LotPaths(root / "legacy")
    cli.ensure()
    ProjectConfig(name="Existing project", address="Synthetic fixture").save(cli.project_yaml)
    (root / "alias").symlink_to(cli.root, target_is_directory=True)
    registry = Projects(root)
    (project,) = registry.list()
    assert project["name"] == "Existing project"
    assert Projects(root).get(project["id"]).root == cli.root
    with pytest.raises(KeyError):
        registry.get("../legacy")


def test_transaction_recovers_exact_accepted_artifacts(tmp_path):
    lot = LotPaths(tmp_path / "lot")
    lot.ensure()
    (lot.work / "site.json").write_text("accepted")
    with pytest.raises(Cancelled), Transaction(lot):
        (lot.work / "site.json").write_text("candidate")
        (lot.pack / "new").write_text("new")
        raise Cancelled
    assert (lot.work / "site.json").read_text() == "accepted"
    assert not (lot.pack / "new").exists()


def test_loopback_session_origin_and_safe_paths(tmp_path):
    with make_server(tmp_path / "lots", port=0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            headers = {"X-Studio-Session": server.session}
            with httpx.Client(base_url=origin, trust_env=False) as client:
                denied = client.get("/api/v1/projects")
                assert denied.status_code == 403
                assert denied.json() == {
                    "code": "session",
                    "message": "This Studio page isn't connected to the running launcher. "
                    "Open Studio again from the launcher.",
                    "retryable": False,
                }
                assert client.get("/api/v1/projects", headers=headers).json() == []
                wrong_host = client.get(
                    "/api/v1/projects", headers={**headers, "Host": "evil.test"}
                )
                assert wrong_host.status_code == 403
                assert wrong_host.json()["code"] == "host"
                assert (
                    wrong_host.json()["message"]
                    == "Open Studio at the 127.0.0.1 address the launcher opened."
                )
                data = {"address": "123 Synthetic Avenue SW"}
                no_origin = client.post("/api/v1/projects", headers=headers, json=data)
                assert no_origin.status_code == 403
                assert no_origin.json()["code"] == "origin"
                assert (
                    no_origin.json()["message"]
                    == "Changes are accepted only from the Studio page the launcher opened."
                )
                headers["Origin"] = origin
                response = client.post("/api/v1/projects", headers=headers, json=data)
                assert response.status_code == 201
                project_id = response.json()["id"]
                assert (
                    client.get(
                        f"/api/v1/projects/{project_id}/artifacts/%2e%2e", headers=headers
                    ).status_code
                    == 404
                )
        finally:
            server.shutdown()
            thread.join()


def test_yard_assets_route_serves_manifest_and_refuses_parent_path(tmp_path):
    manifest = Path(__file__).resolve().parents[2] / "assets" / "manifest.json"
    missing = {
        "code": "missing",
        "message": "This project or artifact is unavailable.",
    }
    with make_server(tmp_path / "lots", port=0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            with httpx.Client(base_url=origin, trust_env=False) as client:
                served = client.get("/yard-assets/manifest.json")
                assert served.status_code == 200
                assert served.content == manifest.read_bytes()
                posted = client.post("/yard-assets/manifest.json")
                assert posted.status_code == 404
                assert posted.json() == missing
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/yard-assets/../pyproject.toml")
            refused = conn.getresponse()
            body = refused.read()
            conn.close()
            assert refused.status == 404
            assert json.loads(body) == missing
        finally:
            server.shutdown()
            thread.join()


def test_draft_round_trips_projected_geometry_and_rejects_overlap(tmp_path):
    from slopepack.options import load_options
    from slopepack.studio.design import Draft, write_options

    ring = [
        (705002.125, 5659022.25),
        (705012, 5659022),
        (705012, 5659030),
        (705002, 5659030),
        (705002.125, 5659022.25),
    ]
    terrace = {
        "id": "a" * 32,
        "kind": "terrace",
        "option": "A",
        "material": "lawn",
        "level_m": 999.5,
        "geometry_projected": {"type": "Polygon", "coordinates": [ring]},
    }
    draft = {"options": {"A": "Patio"}, "features": [terrace]}
    gpkg = tmp_path / "options.gpkg"
    assert write_options(gpkg, Draft.model_validate(draft))[1] == {"A-T1": "a" * 32}
    assert list(load_options(gpkg).terraces[0].geometry.exterior.coords) == ring
    previous = gpkg.read_bytes()
    draft["features"].append({**terrace, "id": "b" * 32})
    from slopepack.studio.core import StudioError

    with pytest.raises(StudioError, match="overlap"):
        write_options(gpkg, Draft.model_validate(draft))
    assert gpkg.read_bytes() == previous


def test_job_cancel_restart_and_retry_keeps_accepted_outputs(tmp_path):
    from slopepack.studio.core import CreateProject, Jobs, studio_dir, write_json

    projects = Projects(tmp_path)
    lot = projects.create(CreateProject(address="123 Synthetic Avenue SW"))
    artifact = lot.work / "site.json"
    artifact.write_text("accepted")
    jobs = Jobs(projects)
    entered, continue_job = threading.Event(), threading.Event()

    def interrupted(job):
        with Transaction(lot):
            artifact.write_text("candidate")
            entered.set()
            assert continue_job.wait(timeout=5)
            job.checkpoint()
        return {}

    cancelled = jobs.start(lot, "build", interrupted)
    assert entered.wait(timeout=5)
    cancelled.cancel()
    continue_job.set()
    jobs.pool.shutdown()
    assert cancelled.read()["state"] == "cancelled"
    assert artifact.read_text() == "accepted"

    crashed = Transaction(lot)
    crashed.__enter__()
    artifact.write_text("interrupted")
    (lot.root / "project.json").write_text("partial calibration")
    write_json(
        studio_dir(lot) / "jobs" / "fake-job.json",
        {
            "id": "fake-job",
            "state": "running",
            "step": "clip",
            "steps": [],
        },
    )
    restarted = Jobs(Projects(tmp_path))
    assert artifact.read_text() == "accepted"
    assert not (lot.root / "project.json").exists()
    assert restarted.all["fake-job"].read()["state"] == "interrupted"
    retry = restarted.start(lot, "build", lambda _job: {"accepted": artifact.read_text()})
    restarted.pool.shutdown()
    assert retry.read()["state"] == "succeeded"
    assert retry.read()["result"] == {"accepted": "accepted"}


def test_legacy_design_round_trip_and_external_write_conflict(tmp_path):
    from shapely.geometry import box
    from tests.synthetic import feature, write_options

    from slopepack.studio.core import StudioError
    from slopepack.studio.design import Draft, draft_state, save_draft

    projects = Projects(tmp_path)
    lot = LotPaths(tmp_path / "cli-lot")
    lot.ensure()
    ProjectConfig(name="CLI lot", address="Synthetic").save(lot.project_yaml)
    projects.record(lot)
    gpkg = lot.root / "options.gpkg"
    geometry = box(705001, 5659022, 705012, 5659030)
    write_options(gpkg, terraces=[feature(geometry, option="A", level_m=999.5, surface="lawn")])
    snapshot = draft_state(lot)
    assert snapshot["draft"]["features"][0]["level_m"] == 999.5
    assert snapshot["draft"]["features"][0]["id"] == draft_state(lot)["draft"]["features"][0]["id"]
    draft = Draft.model_validate(snapshot["draft"])
    draft.options["A"] = "Original except name"
    saved = save_draft(lot, 0, draft, "edit", snapshot["source_options_sha"])
    write_options(gpkg, terraces=[feature(geometry, option="A", level_m=1000, surface="lawn")])
    accepted = gpkg.read_bytes()
    with pytest.raises(StudioError, match="outside Studio"):
        save_draft(lot, 1, draft, "edit", saved["source_options_sha"])
    imported = save_draft(lot, 1, None, "import", None)
    assert imported["draft"]["features"][0]["level_m"] == 1000
    assert gpkg.read_bytes() == accepted


def test_import_preserves_studio_ids_and_refuses_removed_protection(tmp_path):
    from shapely.geometry import box, mapping

    from slopepack.studio.core import StudioError
    from slopepack.studio.design import Draft, draft_state, save_draft, write_options

    lot = LotPaths(tmp_path / "lot")
    lot.ensure()
    ProjectConfig(name="CLI lot", address="Synthetic").save(lot.project_yaml)
    design = Draft.model_validate(
        {
            "options": {"A": "Patio"},
            "features": [
                {
                    "id": "1" * 32,
                    "kind": "terrace",
                    "option": "A",
                    "material": "patio",
                    "level_m": 1000,
                    "geometry_projected": mapping(box(705001, 5659022, 705012, 5659030)),
                },
                {
                    "id": "2" * 32,
                    "kind": "keep",
                    "material": "tree",
                    "geometry_projected": mapping(box(705004, 5659024, 705005, 5659025)),
                },
            ],
        }
    )
    options = lot.root / "options.gpkg"
    write_options(options, design)
    imported = save_draft(lot, 0, None, "import", None)
    assert [part["id"] for part in imported["draft"]["features"]] == ["1" * 32, "2" * 32]
    edited = design.model_copy(update={"features": design.features[:1]})
    with pytest.raises(StudioError, match="Keep accepted protected areas"):
        save_draft(lot, 1, edited, "edit", imported["source_options_sha"])
    write_options(options, edited)
    with pytest.raises(StudioError, match="Keep accepted protected areas"):
        save_draft(lot, 1, None, "import", None)
    assert draft_state(lot)["draft"] == imported["draft"]


def test_paired_city_projection_accepts_real_format_and_rejects_wrong_crs(tmp_path):
    from io import BytesIO

    from pyproj import CRS
    from tests.test_city20 import CITY_PRJ

    from slopepack.studio.capture import store_upload, upload
    from slopepack.studio.core import CreateProject, StudioError

    lot = Projects(tmp_path).create(CreateProject(parcel_id="123"))
    name = "DEM_LIDAR_2022-2024_20cm_S0000000.prj"
    payload = CITY_PRJ.encode()
    record = store_upload(lot, "projection", name, len(payload), BytesIO(payload))
    assert upload(lot, "projection", record["id"]).read_bytes() == payload
    wrong = CRS.from_epsg(4326).to_wkt().encode()
    with pytest.raises(StudioError, match="EPSG:3776"):
        store_upload(lot, "projection", name, len(wrong), BytesIO(wrong))


def test_launch_reports_port_in_use(tmp_path, monkeypatch):
    import socket

    from slopepack.studio import server
    from slopepack.studio.core import StudioError

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "studio.html").write_text("<!doctype html>")
    monkeypatch.setattr(server, "DIST", dist)
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        with pytest.raises(StudioError) as caught:
            server.launch(tmp_path / "lots", port, open_browser=False)
    assert caught.value.code == "port_in_use"
    assert str(caught.value) == (
        f"Port {port} is in use, probably by another Studio launcher. "
        "Close that window and open Studio again, or use --port."
    )


# --- Prepare for Studio (adopt a command-line lot) ---------------------------------------------


def _run_job(projects, lot, kind, task):
    jobs = Jobs(projects)
    job = jobs.start(lot, kind, task)
    jobs.pool.shutdown()
    return job.read()


def _deliver(lot, expected):
    return partial(
        delivery.generate,
        lot,
        expected=expected,
        slots=[],
        formats=["dxf"],
        selected=None,
        contractor="",
        note="",
        acknowledged=False,
    )


def test_cli_lot_needs_adopt_and_adopt_runs_offline(cli_library, monkeypatch):
    projects, cli = cli_library
    (described,) = projects.list()
    assert described["needs_adopt"] is True
    assert described["ready"] is True
    assert described["revision"] == 0

    failed = _run_job(projects, cli, "package", _deliver(cli, 0))
    assert failed["state"] == "failed"
    assert failed["error"]["code"] == "stale_surface"

    def offline(*_args, **_kwargs):
        raise AssertionError("adopt must not use the network")

    monkeypatch.setattr(engine, "CalgaryClient", offline)
    monkeypatch.setattr(engine, "HrdemClient", offline)
    monkeypatch.setattr(httpx.Client, "send", offline)
    adopted = _run_job(projects, cli, "adopt", partial(engine.adopt, cli, expected=0))
    assert adopted["state"] == "succeeded", adopted.get("error")
    assert [step["name"] for step in adopted["steps"]] == [
        "Derive terrain",
        "Prepare site viewer",
    ]

    current = engine.state(cli)
    assert current["revision"] == 1
    assert current["surface"] == "base"
    assert current["preview_id"] == adopted["result"]["preview_id"]
    assert current["surface_fingerprint"] == engine.accepted_surface(cli, False)
    unknown = {"status": "unknown", "reason": "fixture has no Township Canada key"}
    assert current["dls"] == unknown
    assert adopted["result"]["dls"] == unknown
    (after,) = projects.list()
    assert after["needs_adopt"] is False

    delivered = _run_job(projects, cli, "package", _deliver(cli, 1))
    assert delivered["state"] == "succeeded", delivered.get("error")
    assert delivered["result"]["formats"] == ["dxf"]


def _tamper_dem(lot):
    (lot.work / "dem.tif").write_bytes(b"tampered")


def _delete_raw_dem(lot):
    sources = json.loads((lot.work / "dem_sources.json").read_text())
    (lot.root / sources["selected"]["raw_file"]).unlink()


def _malformed_sources(lot):
    (lot.work / "dem_sources.json").write_text("{not json")


def _no_selected_source(lot):
    (lot.work / "dem_sources.json").write_text("{}")


def _change_datum(lot):
    path = lot.work / "dem_sources.json"
    sources = json.loads(path.read_text())
    sources["vertical_datum"] = "CGVD28"
    path.write_text(json.dumps(sources))


@pytest.mark.parametrize(
    "damage",
    [_tamper_dem, _delete_raw_dem, _malformed_sources, _no_selected_source, _change_datum],
)
def test_adopt_refuses_stale_clip(cli_library, damage):
    projects, cli = cli_library
    damage(cli)
    stale = _run_job(projects, cli, "adopt", partial(engine.adopt, cli, expected=0))
    assert stale["state"] == "failed"
    assert stale["error"]["code"] == "stale_clip"
    assert "Run slopepack clip" in stale["error"]["message"]
    assert engine.state(cli) == {}


def test_adopt_refreshes_engine_checks_and_keeps_them_unconfirmed(cli_library):
    from shapely.geometry import box
    from tests.synthetic import feature, write_options

    from slopepack.studio.design import checks

    projects, cli = cli_library
    write_options(
        cli.root / "options.gpkg",
        terraces=[
            feature(
                box(705001, 5659022, 705012, 5659030), option="A", level_m=1000.1, surface="lawn"
            )
        ],
    )
    adopted = _run_job(projects, cli, "adopt", partial(engine.adopt, cli, expected=0))
    assert adopted["state"] == "succeeded", adopted.get("error")
    assert [step["name"] for step in adopted["steps"]] == [
        "Derive terrain",
        "Refresh engine checks",
        "Prepare site viewer",
    ]
    assert checks(cli)["status"] == "missing"
    refused = _run_job(
        projects,
        cli,
        "package",
        partial(
            delivery.generate,
            cli,
            expected=1,
            slots=["A"],
            formats=["dxf"],
            selected=None,
            contractor="",
            note="",
            acknowledged=True,
        ),
    )
    assert refused["state"] == "failed"
    assert refused["error"]["code"] == "stale_checks"


def test_adopt_refuses_wrong_revision(cli_library):
    from slopepack.studio.core import StudioError

    _projects, cli = cli_library
    with pytest.raises(StudioError) as caught:
        engine.adopt(cli, None, expected=5)
    assert caught.value.code == "stale_revision"


def test_delivery_current_flag_follows_checks_surface_and_revision(cli_library):
    projects, cli = cli_library
    adopted = _run_job(projects, cli, "adopt", partial(engine.adopt, cli, expected=0))
    assert adopted["state"] == "succeeded", adopted.get("error")
    assert delivery.deliveries(cli) == []
    made = _run_job(projects, cli, "package", _deliver(cli, 1))
    assert made["state"] == "succeeded", made.get("error")
    (item,) = delivery.deliveries(cli)
    assert item["current"] is True
    assert "current" not in json.loads(
        (delivery.studio_dir(cli) / "deliveries" / item["id"] / "manifest.json").read_text()
    )
    assert "check_fingerprint" in item

    base = engine.state(cli)
    engine.save_state(cli, {**base, "check_fingerprint": "changed-rules-or-geometry"})
    assert delivery.deliveries(cli)[0]["current"] is False
    engine.save_state(cli, base)
    assert delivery.deliveries(cli)[0]["current"] is True
    engine.save_state(cli, {**base, "revision": base["revision"] + 1})
    assert delivery.deliveries(cli)[0]["current"] is False
    engine.save_state(cli, base)


def test_legacy_manifest_without_check_fingerprint_is_listed_but_not_current(cli_library):
    projects, cli = cli_library
    _run_job(projects, cli, "adopt", partial(engine.adopt, cli, expected=0))
    _run_job(projects, cli, "package", _deliver(cli, 1))
    (item,) = delivery.deliveries(cli)
    path = delivery.studio_dir(cli) / "deliveries" / item["id"] / "manifest.json"
    manifest = json.loads(path.read_text())
    del manifest["check_fingerprint"]
    path.write_text(json.dumps(manifest))
    (legacy,) = delivery.deliveries(cli)
    assert legacy["id"] == item["id"]
    assert legacy["current"] is False
