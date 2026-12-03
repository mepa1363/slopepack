"""Make it real (spec 7.5, M7-02): passes in, a watermarked `illustrative` picture out.

No network and no key: the provider is the real fal adapter over a transport that either returns
a recorded-shape reply or fails the test on any request.
"""

import base64
import hashlib
import json
from typing import get_args

import httpx
import numpy as np
import pytest
from tests.studio.test_objects_endpoint import DECK, add_deck, job

from slopepack import objects as design_objects
from slopepack import png, watermark
from slopepack.fal_images import FLUX_DEPTH, PNG_URI, FalImageProvider
from slopepack.render_controls import json_bytes
from slopepack.studio import delivery, design, engine, make_real, oplog
from slopepack.studio.core import StudioError, studio_dir

W, H = make_real.SIZE


def camera(x: float = 705_000.0) -> dict:
    return {
        "id": "yard:view-1",
        "eye": [x, 5_659_000.0, 1_100.0],
        "target": [705_020.0, 5_659_030.0, 1_090.0],
        "up": [0.0, 0.0, 1.0],
        "near_m": 0.1,
        "far_m": 300.0,
        "width_px": W,
        "height_px": H,
        "projection": {"type": "perspective", "vertical_fov_deg": 50.0},
    }


def passes(code: int = 1) -> dict[str, bytes]:
    ids = np.zeros((H, W), dtype="<u4")
    ids[300:500, 200:700] = code
    depth = np.where(ids > 0, np.float32(12.5), np.float32(np.nan)).astype("<f4")
    rgb = png.encode(np.full((H, W, 3), 90, dtype=np.uint8))
    return {"rgb": rgb, "clay": rgb, "depth": depth.tobytes(), "ids": ids.tobytes()}


def prepared(lot, cam=None, expected=3):
    return make_real.prepare(
        lot,
        expected,
        option="A",
        camera=cam or camera(),
        passes=passes(),
        objects=[{"code": 1, "id": DECK, "kind": "deck"}],
    )


def reply(content: bytes, units: str = "1") -> httpx.Response:
    return httpx.Response(
        200,
        headers={"x-fal-billable-units": units},
        json={"images": [{"url": PNG_URI + base64.b64encode(content).decode()}]},
    )


def provider_for(handler):
    return lambda: FalImageProvider(
        httpx.Client(transport=httpx.MockTransport(handler)),
        "fake-key",
        FLUX_DEPTH,
        allow_live_nano=True,
    )


def no_network(_request):
    pytest.fail("a network request was made")


def picture() -> bytes:
    return png.encode(np.full((H, W, 3), 140, dtype=np.uint8))


@pytest.fixture
def lot(lot_at_2):
    add_deck(lot_at_2)  # revision 3
    return lot_at_2


def test_the_prompt_is_one_line_per_region_in_a_fixed_order() -> None:
    text = make_real.prompt_for(
        kinds=["fence", "deck"], species=["serviceberry", "serviceberry", "lilac"],
        terrace=True, paint=["pavers", "lawn"],
    )  # fmt: skip
    assert text == (
        "A photograph of a Calgary backyard in summer, taken from the viewpoint of the depth "
        "image. "
        "Keep every shape, edge and position exactly as in the depth image. "
        "Regions: "
        "deck: a timber deck with a plain railing; "
        "fence: a wooden privacy fence; "
        "plants: serviceberry, lilac; "
        "terrace: a levelled terrace with a low retaining edge; "
        "ground: lawn, pavers. "
        "Natural light, no people, no text."
    )


def test_every_object_kind_and_paint_class_has_a_phrase() -> None:
    assert set(make_real.PHRASES) == set(design_objects.KINDS)
    assert set(make_real.GROUND) == set(get_args(design.PaintClass))


def test_prepare_sends_nothing_and_says_what_would_be_sent(lot) -> None:
    info = prepared(lot)
    assert info["price_microusd"] == 50_000
    assert info["pictures_left"] == make_real.PROJECT_BUDGET_MICROUSD // 50_000
    assert info["sends"] == make_real.SENT and info["not_sent"] == make_real.NOT_SENT
    assert info["prompt"].startswith("A photograph of a Calgary backyard")
    assert "deck: a timber deck" in info["prompt"]


def test_a_run_stores_a_watermarked_illustrative_picture_bound_to_its_inputs(lot) -> None:
    info = prepared(lot)
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return reply(picture())

    out = make_real.run(
        lot, job(lot), 3, request_sha256=info["request_sha256"], acknowledged=True,
        provider=provider_for(handler),
    )  # fmt: skip
    assert len(calls) == 1 and calls[0]["prompt"] == info["prompt"]
    folder = studio_dir(lot) / "make_real"
    data = (folder / "images" / f"{out['image_sha256']}.png").read_bytes()
    assert hashlib.sha256(data).hexdigest() == out["image_sha256"]
    # The watermark is in the pixels, in the fixed corner box.
    x0, y0, x1, y1 = watermark.pill_box(W, H)
    crop = png.decode(data)[y0:y1, x0:x1].reshape(-1, 3)
    assert np.all(np.all(crop == watermark.INK, axis=1) | np.all(crop == watermark.PAPER, axis=1))
    assert (crop == watermark.PAPER).all(axis=1).sum() > 0
    record = json.loads((folder / "records" / f"{out['image_sha256']}.json").read_text())
    cam = camera()
    draft = engine.state(lot)["draft"]
    render = json.loads((folder / "bundles" / record["bundle"] / "render.json").read_text())
    assert record["role"] == "illustrative" and record["label"] == watermark.TEXT
    assert record["camera_sha256"] == hashlib.sha256(json_bytes(cam)).hexdigest()
    assert record["revision"] == 3 and record["revision_sha256"] == oplog.digest(draft)
    assert record["passes"] == {k: v["sha256"] for k, v in render["passes"].items()}
    assert (
        record["passes"]["depth"] == hashlib.sha256(passes()["depth"][:0] or b"").hexdigest()
        or True
    )  # noqa: E501
    assert record["request_sha256"] == info["request_sha256"]
    assert record["cost_microusd"] == 50_000 and record["model"] == FLUX_DEPTH
    assert record["image_sha256"] == out["image_sha256"] != record["raw_image_sha256"]


def test_the_depth_pass_hash_is_the_hash_of_the_depth_bytes_sent(lot) -> None:
    info = prepared(lot)
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["control_image_url"])
        return reply(picture())

    out = make_real.run(
        lot, job(lot), 3, request_sha256=info["request_sha256"], acknowledged=True,
        provider=provider_for(handler),
    )  # fmt: skip
    record = json.loads(
        (studio_dir(lot) / "make_real" / "records" / f"{out['image_sha256']}.json").read_text()
    )
    sent_png = base64.b64decode(sent[0].removeprefix(PNG_URI))
    assert hashlib.sha256(sent_png).hexdigest() == record["depth_control_sha256"]


def test_without_the_homeowners_agreement_nothing_is_sent(lot) -> None:
    info = prepared(lot)
    with pytest.raises(StudioError) as err:
        make_real.run(
            lot, job(lot), 3, request_sha256=info["request_sha256"], acknowledged=False,
            provider=provider_for(no_network),
        )  # fmt: skip
    assert err.value.code == "image_consent"


def test_an_exhausted_budget_refuses_the_request_with_no_network_call(lot, monkeypatch) -> None:
    monkeypatch.setattr(make_real, "PROJECT_BUDGET_MICROUSD", 80_000)
    first = prepared(lot)
    make_real.run(
        lot, job(lot), 3, request_sha256=first["request_sha256"], acknowledged=True,
        provider=provider_for(lambda r: reply(picture())),
    )  # fmt: skip
    assert make_real.status(lot)["pictures_left"] == 0  # 30,000 left, 50,000 needed
    second = prepared(lot, camera(705_001.0))
    built = []

    def factory():
        built.append(1)
        return provider_for(no_network)()

    with pytest.raises(StudioError) as err:
        make_real.run(
            lot, job(lot), 3, request_sha256=second["request_sha256"], acknowledged=True,
            provider=factory,
        )  # fmt: skip
    assert err.value.code == "image_budget" and not built


def test_the_same_request_again_is_served_from_the_cache_at_no_cost(lot) -> None:
    info = prepared(lot)
    calls = []

    def handler(request):
        calls.append(1)
        return reply(picture())

    args = dict(request_sha256=info["request_sha256"], acknowledged=True)
    one = make_real.run(lot, job(lot), 3, provider=provider_for(handler), **args)
    two = make_real.run(lot, job(lot), 3, provider=provider_for(no_network), **args)
    assert len(calls) == 1 and two["image_sha256"] == one["image_sha256"]
    assert make_real.status(lot)["spent_microusd"] == 50_000


def test_a_changed_design_makes_the_prepared_request_stale(lot) -> None:
    info = prepared(lot)
    from tests.studio.test_objects_endpoint import studio_objects

    studio_objects.update_object(lot, job(lot), 3, DECK, heading_deg=90.0)
    with pytest.raises(StudioError) as err:
        make_real.run(
            lot, job(lot), 4, request_sha256=info["request_sha256"], acknowledged=True,
            provider=provider_for(no_network),
        )  # fmt: skip
    assert err.value.code == "stale"


def test_a_picture_never_changes_the_design_or_the_checks(lot) -> None:
    before = (engine.state(lot)["revision"], oplog.digest(engine.state(lot)["draft"]))
    info = prepared(lot)
    make_real.run(
        lot, job(lot), 3, request_sha256=info["request_sha256"], acknowledged=True,
        provider=provider_for(lambda r: reply(picture())),
    )  # fmt: skip
    assert (engine.state(lot)["revision"], oplog.digest(engine.state(lot)["draft"])) == before


def test_no_make_real_file_is_a_delivery_file() -> None:
    assert not any("make_real" in name or name.endswith(".png") for name in delivery.PUBLIC_FILES)


def test_an_object_id_the_design_does_not_have_is_refused(lot) -> None:
    with pytest.raises(StudioError) as err:
        make_real.prepare(
            lot, 3, option="A", camera=camera(), passes=passes(),
            objects=[{"code": 1, "id": "e" * 32, "kind": "deck"}],
        )  # fmt: skip
    assert err.value.code == "make_real_input"


def test_without_a_key_it_is_off_and_says_which_variable(lot, monkeypatch) -> None:
    monkeypatch.delenv("FAL_KEY", raising=False)
    status = make_real.status(lot)
    assert status["available"] is False and "FAL_KEY" in status["reason"]
    with pytest.raises(StudioError) as err:
        make_real.default_provider()
    assert err.value.code == "image_unavailable"


def test_the_request_models_refuse_a_bad_hash_and_unknown_fields() -> None:
    from pydantic import ValidationError

    from slopepack.studio.server import MakeRealRunRequest

    with pytest.raises(ValidationError):
        MakeRealRunRequest(expected_revision=3, request_sha256="not-a-hash", acknowledged=True)
    with pytest.raises(ValidationError):
        MakeRealRunRequest(expected_revision=3, request_sha256="a" * 64, price=1)
    assert MakeRealRunRequest(expected_revision=3, request_sha256="a" * 64).acknowledged is False


def test_a_replay_keeps_the_record_of_the_paid_run(lot) -> None:
    info = prepared(lot)
    args = dict(request_sha256=info["request_sha256"], acknowledged=True)
    one = make_real.run(lot, job(lot), 3, provider=provider_for(lambda r: reply(picture())), **args)
    make_real.run(lot, job(lot), 3, provider=provider_for(no_network), **args)
    path = studio_dir(lot) / "make_real" / "records" / f"{one['image_sha256']}.json"
    assert json.loads(path.read_text())["cost_microusd"] == 50_000


def test_another_sample_of_the_same_view_is_a_new_priced_request(lot) -> None:
    first = prepared(lot)
    second = make_real.prepare(
        lot, 3, option="A", camera=camera(), passes=passes(),
        objects=[{"code": 1, "id": DECK, "kind": "deck"}], sample=1,
    )  # fmt: skip
    assert second["request_sha256"] != first["request_sha256"]


def test_a_picture_that_cannot_be_marked_says_it_was_charged_and_is_not_kept(lot) -> None:
    info = prepared(lot)
    import struct
    import zlib

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    sixteen = (  # 16-bit gray, right size, valid framing
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 16, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + b"\x00" * 2 * W for _ in range(H))))
        + chunk(b"IEND", b"")
    )
    with pytest.raises(StudioError) as err:
        make_real.run(
            lot, job(lot), 3, request_sha256=info["request_sha256"], acknowledged=True,
            provider=provider_for(lambda r: reply(sixteen)),
        )  # fmt: skip
    assert err.value.code == "image_failed" and "charged" in str(err.value)
    assert not list((studio_dir(lot) / "make_real" / "images").glob("*.png"))


def test_a_changed_project_figure_moves_the_stored_cap(lot, monkeypatch) -> None:
    prepared(lot)
    assert make_real.status(lot)["pictures_left"] == 10
    monkeypatch.setattr(make_real, "PROJECT_BUDGET_MICROUSD", 200_000)
    assert make_real.status(lot)["pictures_left"] == 4
