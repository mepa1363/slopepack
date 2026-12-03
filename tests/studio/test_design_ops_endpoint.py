"""The design op-log API (M1-05): GET /design, POST /design/ops, 409 rebase, restart, undo."""

import json
import threading
from contextlib import contextmanager

import httpx
import pytest

from slopepack.canonical import canonical_json
from slopepack.studio import engine
from slopepack.studio.core import Projects, studio_dir
from slopepack.studio.server import make_server

SQUARE = {
    "type": "Polygon",
    "coordinates": [
        [
            [705002, 5659022],
            [705012, 5659022],
            [705012, 5659030],
            [705002, 5659030],
            [705002, 5659022],
        ]
    ],
}


def oid(n: int) -> str:
    return f"{n:032x}"


def create_a(n: int = 1) -> dict:
    return {"op": "set_option", "op_id": oid(n), "origin": "hand", "at": "2026-12-02",
            "action": "create", "slot": "A", "name": "Patio"}  # fmt: skip


def add_stamp(n: int, level: float = 1091.9, stamp: int = 0x50) -> dict:
    return {"op": "add", "op_id": oid(n), "origin": "hand", "at": "2026-12-02", "target": "stamp",
            "id": oid(stamp + n), "kind": "terrace", "option": "A", "geometry_projected": SQUARE,
            "values": {"level_m": {"v": level, "src": "default"}}}  # fmt: skip


@contextmanager
def studio(root):
    with make_server(root, port=0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        headers = {"X-Studio-Session": server.session, "Origin": origin}
        try:
            with httpx.Client(base_url=origin, headers=headers, trust_env=False) as client:
                yield client
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "lots"
    with studio(root) as client:
        project = client.post(
            "/api/v1/projects", json={"address": "123 Synthetic Avenue SW"}
        ).json()
    return root, project["id"]


def post(client, pid, ops, revision, **extra):
    return client.post(
        f"/api/v1/projects/{pid}/design/ops",
        json={"expected_revision": revision, "ops": ops, **extra},
    )


def test_two_clients_with_the_same_revision_the_second_gets_409(library) -> None:
    root, pid = library
    with studio(root) as client:
        first = post(client, pid, [create_a(1)], 0)
        assert first.status_code == 200
        assert first.json()["revision"] == 1 and first.json()["cursor"] == 1
        assert first.json()["engine_values"] == {} and first.json()["checks"]["status"] == "missing"
        second = post(client, pid, [create_a(2)], 0)
        assert second.status_code == 409
        assert second.json()["code"] == "stale_revision" and second.json()["current"] == 1


def test_a_new_server_on_the_same_root_returns_an_equal_design(library) -> None:
    root, pid = library
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
        post(client, pid, [add_stamp(2)], 1)
        before = client.get(f"/api/v1/projects/{pid}/design").json()
    with studio(root) as client:
        after = client.get(f"/api/v1/projects/{pid}/design").json()
    assert canonical_json(before) == canonical_json(after)
    assert before["cursor"] == 2 and [op["op_id"] for op in before["log"]] == [oid(1), oid(2)]
    assert before["draft"]["stamps"][0]["params"]["level_m"]["value"] == 1091.9
    assert before["base"]["stamps"] == [] and before["revision"] == 2


def test_base_cursor_truncates_the_log_before_appending(library) -> None:
    root, pid = library
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
        post(client, pid, [add_stamp(2)], 1)
        post(client, pid, [add_stamp(3)], 2)
        undo = post(client, pid, [add_stamp(4, level=1095.0)], 3, base_cursor=1)
        assert undo.status_code == 200 and undo.json()["cursor"] == 2
        design = client.get(f"/api/v1/projects/{pid}/design").json()
        assert [op["op_id"] for op in design["log"]] == [oid(1), oid(4)]
        assert [s["id"] for s in design["draft"]["stamps"]] == [oid(0x54)]
        # undo with no new op: base_cursor and an empty list
        back = post(client, pid, [], 4, base_cursor=0)
        assert back.status_code == 200 and back.json()["cursor"] == 0
        assert client.get(f"/api/v1/projects/{pid}/design").json()["draft"]["options"] == {}
        assert post(client, pid, [], 5, base_cursor=9).status_code == 422


def test_refused_ops_a_repeated_op_id_and_other_origins(library) -> None:
    root, pid = library
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
        refused = post(client, pid, [add_stamp(2), {**add_stamp(3), "option": "C"}], 1)
        assert refused.status_code == 422 and refused.json()["code"] == "no_option"
        assert client.get(f"/api/v1/projects/{pid}/design").json()["revision"] == 1  # atomic
        chat = post(client, pid, [{**add_stamp(4), "origin": "chat"}], 1)
        assert chat.status_code == 422 and chat.json()["code"] == "origin"
        again = post(client, pid, [create_a(1)], 1)  # the same op_id: already in the log
        assert again.status_code == 200 and again.json()["revision"] == 1
        assert again.json()["skipped"] == [oid(1)]


def test_a_file_that_is_not_the_committed_one_is_not_trusted(library) -> None:
    root, pid = library
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
        post(client, pid, [add_stamp(2)], 1)
        post(client, pid, [add_stamp(3)], 2)
    lot = Projects(root).get(pid)
    log = studio_dir(lot) / "design" / "oplog.jsonl"
    committed = log.read_text()
    # a crash after an undo-and-append wrote the file but before the state: [a, d, e]
    lines = committed.splitlines()
    log.write_text("\n".join([lines[0], json.dumps(add_stamp(8)), json.dumps(add_stamp(9))]) + "\n")
    with studio(root) as client:
        design = client.get(f"/api/v1/projects/{pid}/design").json()
        assert design["cursor"] == 0 and design["log"] == []  # restarted from the stored draft
        assert len(design["draft"]["stamps"]) == 2 and design["base"] == design["draft"]
        assert post(client, pid, [add_stamp(4)], 3).json()["cursor"] == 1


def test_a_legacy_writer_resets_the_log_and_redo_is_a_re_post(library) -> None:
    root, pid = library
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
        post(client, pid, [add_stamp(2)], 1)
        post(client, pid, [], 2, base_cursor=1)  # undo the stamp
        redo = post(client, pid, [add_stamp(2)], 3)  # redo: the dropped op posted again
        assert (
            redo.status_code == 200 and redo.json()["cursor"] == 2 and redo.json()["skipped"] == []
        )
        assert (
            post(client, pid, [{**add_stamp(2), "id": oid(0x99)}], 4).status_code == 422
        )  # id_reused
        assert client.get(f"/api/v1/projects/{pid}/design").json()["checks"]["status"] == "missing"
    lot = Projects(root).get(pid)
    current = engine.state(lot)  # what PUT /draft, /objects and /options do: replace the draft
    renamed = {**current["draft"], "options": {"A": "Renamed"}}
    engine.save_state(lot, {**current, "revision": 5, "draft": renamed})
    with studio(root) as client:
        design = client.get(f"/api/v1/projects/{pid}/design").json()
        assert design["cursor"] == 0 and design["log"] == []
        assert design["base"]["options"] == {"A": "Renamed"} and design["revision"] == 5
        again = post(client, pid, [add_stamp(5)], 5)
        assert again.status_code == 200 and again.json()["cursor"] == 1
        listing = client.get("/api/v1/projects").json()
        assert not any(key.startswith("oplog_") for key in listing[0])


def test_the_stored_state_records_the_log_commit_point(library) -> None:
    root, pid = library
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
    state = json.loads((studio_dir(Projects(root).get(pid)) / "state.json").read_text())
    assert state["oplog_count"] == 1 and state["revision"] == 1 and state["draft"]["version"] == 3


def test_an_issued_chat_batch_posts_over_http_and_an_unissued_one_does_not(library) -> None:
    from slopepack import design_ops
    from slopepack.studio import oplog

    root, pid = library
    lot = Projects(root).get(pid)
    chat = {"op": "batch", "op_id": oid(9), "origin": "chat", "at": "2026-12-02", "ops": [
        {"op": "update", "op_id": oid(10), "origin": "chat", "at": "2026-12-02", "id": oid(0x52),
         "values": {"level_m": {"v": 1095.0, "src": "text", "text": "1095"}}}]}  # fmt: skip
    with studio(root) as client:
        post(client, pid, [create_a(1)], 0)
        post(client, pid, [add_stamp(2)], 1)
        refused = post(client, pid, [chat], 2)
        assert refused.status_code == 422 and refused.json()["code"] == "origin"
        draft = client.get(f"/api/v1/projects/{pid}/design").json()["draft"]
        oplog.issue(lot, design_ops.validate(chat), draft)
        accepted = post(client, pid, [json.loads(json.dumps(chat))], 2)
        assert accepted.status_code == 200 and accepted.json()["revision"] == 3
        log = client.get(f"/api/v1/projects/{pid}/design").json()["log"]
        assert [op["origin"] for op in log] == ["hand", "hand", "chat"]
