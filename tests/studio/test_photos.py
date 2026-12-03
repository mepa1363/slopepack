"""Studio photo store and overlay lines (ADR 0026): private, always illustrative."""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from tests.pose_helpers import POINTS, project
from tests.test_exif import build_jpeg

from slopepack.project import LotPaths
from slopepack.studio import delivery, photos
from slopepack.studio.core import StudioError, studio_dir
from slopepack.studio.server import make_server

OFFSET = (705_000.0, 5_659_000.0, 1_100.0)  # EPSG:2955 easting, northing, CGVD2013 height
W, H, F = 1600, 1200, 1400.0


def world(p) -> tuple[float, float, float]:
    return (p[0] + OFFSET[0], p[1] + OFFSET[1], p[2] + OFFSET[2])


def pairs(count: int = 6) -> list[dict]:
    return [
        {"u": project(p)[0], "v": project(p)[1], "point": list(world(p))} for p in POINTS[:count]
    ]


def ring(x0, y0, x1, y1) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def draft() -> dict:
    deck = ring(*(OFFSET[0] + 1, OFFSET[1] + 1, OFFSET[0] + 3, OFFSET[1] + 3))
    pad = ring(*(OFFSET[0] + 4, OFFSET[1] + 1, OFFSET[0] + 5, OFFSET[1] + 2))
    return {
        "objects": [
            {
                "id": "d" * 32,
                "kind": "deck",
                "option": "A",
                "geometry_projected": {"type": "Polygon", "coordinates": [deck]},
            },
            {
                "id": "e" * 32,
                "kind": "deck",
                "option": "B",
                "geometry_projected": {"type": "Polygon", "coordinates": [deck]},
            },
        ],  # fmt: skip
        "stamps": [
            {
                "id": "5" * 32,
                "kind": "terrace",
                "option": "A",
                "geometry_projected": {"type": "Polygon", "coordinates": [pad]},
                "params": {"level_m": {"value": OFFSET[2] + 0.5, "source": "user-set"}},
            },
        ],  # fmt: skip
        # one run of 10 cells (1 m) in a 0.1 m row: x 705001..705002, y 5659001.0..5659001.1
        "paint": {"cell_m": 0.1, "classes": ["lawn"], "runs": [[56_590_010, 7_050_010, 10, 0]]},
    }


def flat_ground(_x: float, _y: float) -> float:
    return OFFSET[2]


def jpeg(**kw) -> bytes:
    return build_jpeg(**{"f35": 26, **kw})


def known_focal_jpeg() -> bytes:
    # 14 mm lens, 1000 px/cm on the sensor: 14 * 1000 / 10 = 1400 px
    return build_jpeg(w=W, h=H, focal=(1400, 100), plane_res=(1000, 1), unit=3)


def test_a_photo_is_stored_privately_under_its_hash(lot: LotPaths) -> None:
    studio_dir(lot).mkdir(exist_ok=True)
    data = jpeg()
    stored = photos.store_photo(lot, data)
    digest = hashlib.sha256(data).hexdigest()
    path = studio_dir(lot) / "photos" / f"{digest}.jpg"
    assert stored["id"] == digest and path.read_bytes() == data
    assert (stored["width_px"], stored["height_px"], stored["ultra_wide"]) == (4032, 3024, False)
    assert stored["focal_px"] == pytest.approx(3028.66, abs=0.01)
    assert photos.store_photo(lot, data)["id"] == digest  # the same bytes, the same photo


def test_a_photo_never_reaches_a_delivery(lot: LotPaths) -> None:
    studio_dir(lot).mkdir(exist_ok=True)
    stored = photos.store_photo(lot, jpeg())
    outside = [
        p
        for p in lot.root.rglob("*")
        if p.is_file() and studio_dir(lot) not in p.parents and stored["id"] in p.name
    ]
    assert outside == []  # nothing in the engine folders (work, pack, options) holds the photo
    assert photos.PHOTO_DIR == "photos" and not (lot.work / "photos").exists()
    assert not any("photo" in name for name in delivery.PUBLIC_FILES)
    assert not any("photo" in f for files in delivery.FORMAT_FILES.values() for f in files)


@pytest.mark.parametrize("data", [b"\x89PNG\r\n\x1a\n" + bytes(40), b"", jpeg()[:30]])
def test_a_non_jpeg_or_truncated_photo_is_refused(lot: LotPaths, data) -> None:
    studio_dir(lot).mkdir(exist_ok=True)
    with pytest.raises(StudioError) as err:
        photos.store_photo(lot, data)
    assert err.value.code == "file_type"
    assert not list((studio_dir(lot) / "photos").glob("*"))


def solved(**kw) -> dict:
    """A 1600 x 1200 photo whose EXIF gives a focal length of exactly 1400 px."""
    args = {"pairs": pairs(), "draft": draft(), "option": "A", "ground": flat_ground, **kw}
    return photos.compute_pose(
        known_focal_jpeg(), args["pairs"], args["draft"], args["option"], args["ground"]
    )


def expect(point_local) -> tuple[float, float]:
    return project(point_local)


def by_id(result: dict) -> dict[str, list[list[list[float]]]]:
    out: dict[str, list] = {}
    for line in result["lines"]:
        out.setdefault(line["id"], []).append(line["points"])
    return out


def test_an_inferred_pose_projects_the_options_outlines_at_the_ground() -> None:
    result = solved()
    assert result["status"] == "inferred" and result["label"] == "illustrative"
    assert result["fit_rms_px"] < 1e-4 and result["held_out_px"] < 1e-3
    lines = by_id(result)
    (deck,) = lines["d" * 32]  # option A only: the option B deck is not drawn
    assert "e" * 32 not in lines
    assert deck[0] == pytest.approx(expect((1, 1, 0)), abs=1e-3)
    assert deck[0] == pytest.approx(deck[-1], abs=1e-9)  # a closed ring
    for corner in [(3, 1, 0), (3, 3, 0), (1, 3, 0)]:
        assert any(
            pytest.approx(expect(corner), abs=1e-3) == pt for pt in deck
        )  # the corners are on the line
    (pad,) = lines["5" * 32]  # a stamp is drawn at its own level, 0.5 m above the local ground
    assert pad[0] == pytest.approx(expect((4, 1, 0.5)), abs=1e-3)
    (paint,) = lines["paint:lawn"]
    for corner in [(1, 1, 0), (2, 1, 0), (2, 1.1, 0), (1, 1.1, 0)]:
        assert any(pytest.approx(expect(corner), abs=1e-3) == pt for pt in paint)
    kinds = {line["id"]: line["kind"] for line in result["lines"]}
    assert kinds == {"d" * 32: "object", "5" * 32: "stamp", "paint:lawn": "paint"}


def test_a_line_that_passes_behind_the_camera_is_split() -> None:
    fence = {
        "id": "f" * 32,
        "kind": "fence",
        "option": "A",
        "geometry_projected": {
            "type": "LineString",
            # in front of the camera, then 30 m back past the eye (y = -12), then in front again
            "coordinates": [
                [OFFSET[0] + 3, OFFSET[1] + 0],
                [OFFSET[0] + 3, OFFSET[1] - 30],
                [OFFSET[0] + 4, OFFSET[1] + 0],
            ],
        },
    }
    result = solved(draft={"objects": [fence], "stamps": [], "paint": None})
    assert result["status"] == "inferred"
    pieces = by_id(result)["f" * 32]
    assert len(pieces) == 2 and all(len(piece) >= 2 for piece in pieces)


def test_unknown_gives_a_reason_and_no_lines() -> None:
    result = solved(pairs=pairs(4))
    assert result["status"] == "unknown" and result["label"] == "illustrative"
    assert result["lines"] == [] and "at least 5" in result["reason"]


def test_ground_that_is_unknown_is_not_drawn() -> None:
    result = solved(ground=lambda x, y: float("nan"))
    assert result["status"] == "inferred"
    assert "d" * 32 not in by_id(result) and "paint:lawn" not in by_id(result)
    assert "5" * 32 in by_id(result)  # a stamp has its own level


def test_a_photo_without_a_focal_length_solves_seven_parameters() -> None:
    result = photos.compute_pose(
        build_jpeg(w=W, h=H, exif=False), pairs(), draft(), "A", flat_ground
    )
    assert result["status"] == "inferred" and result["params"] == 7


def test_a_pair_behind_the_camera_is_unknown_and_json_safe() -> None:
    behind = pairs()
    behind[0] = {**behind[0], "point": [OFFSET[0] + 3, OFFSET[1] - 40, OFFSET[2] + 4.5]}
    result = solved(pairs=behind)
    assert result["status"] == "unknown" and result["lines"] == []
    json.dumps(result, allow_nan=False)


def test_the_response_says_what_is_not_drawn() -> None:
    assert solved()["omitted"] == ["features", "plants"]
    assert solved(pairs=pairs(4))["omitted"] == ["features", "plants"]


def test_a_stale_temporary_file_does_not_block_a_store(lot: LotPaths) -> None:
    studio_dir(lot).mkdir(exist_ok=True)
    data = jpeg()
    digest = hashlib.sha256(data).hexdigest()
    folder = studio_dir(lot) / "photos"
    (folder / f"{digest}.tmp").mkdir(parents=True)  # what a fixed temporary name would collide on
    assert photos.store_photo(lot, data)["id"] == digest
    assert not [p for p in folder.iterdir() if p.suffix != ".jpg" and p.is_file()]


def test_the_same_photo_stored_at_once_is_stored_once(lot: LotPaths) -> None:
    studio_dir(lot).mkdir(exist_ok=True)
    data = jpeg()
    with ThreadPoolExecutor(8) as pool:
        ids = {r["id"] for r in pool.map(lambda _: photos.store_photo(lot, data), range(16))}
    assert len(ids) == 1
    assert [p.name for p in (studio_dir(lot) / "photos").iterdir()] == [f"{ids.pop()}.jpg"]


def test_routes_store_serve_and_pose_a_photo(tmp_path: Path) -> None:
    with make_server(tmp_path / "lots", port=0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            headers = {"X-Studio-Session": server.session, "Origin": origin}
            with httpx.Client(
                base_url=origin, trust_env=False, headers=headers, timeout=120
            ) as client:
                project_id = client.post("/api/v1/projects", json={"address": "1 A St"}).json()[
                    "id"
                ]
                base = f"/api/v1/projects/{project_id}/photos"
                data = known_focal_jpeg()
                created = client.post(base, content=data, headers={"Content-Type": "image/jpeg"})
                assert created.status_code == 201
                digest = created.json()["id"]
                assert digest == hashlib.sha256(data).hexdigest()
                got = client.get(f"{base}/{digest}.jpg")
                assert got.status_code == 200 and got.content == data
                assert got.headers["content-type"] == "image/jpeg"
                wrong = client.post(
                    base, content=b"not a jpeg", headers={"Content-Type": "image/jpeg"}
                )
                assert wrong.status_code == 422 and wrong.json()["code"] == "file_type"
                not_jpeg = client.post(base, content=data, headers={"Content-Type": "image/png"})
                assert not_jpeg.status_code == 400
                too_few = {"option": "A", "pairs": pairs(4)}
                posed = client.post(f"{base}/{digest}/pose", json=too_few)
                assert posed.status_code == 200
                body = posed.json()
                assert body["status"] == "unknown" and body["lines"] == []
                assert body["label"] == "illustrative"
                behind = pairs()
                behind[0]["point"] = [OFFSET[0] + 3, OFFSET[1] - 40, OFFSET[2] + 4.5]
                posed = client.post(f"{base}/{digest}/pose", json={"option": "A", "pairs": behind})
                assert posed.status_code == 200 and posed.json()["status"] == "unknown"
                assert posed.json()["omitted"] == ["features", "plants"]
                assert client.get(f"{base}/{'0' * 64}.jpg").status_code == 404
                assert client.get(f"{base}/..%2f{digest}.jpg").status_code == 404
        finally:
            server.shutdown()
            thread.join()
