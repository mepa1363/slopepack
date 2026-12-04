"""SURF-light: the Light verb in the Yard app (M7, M9) against the real Studio server.

Forced WebGL 2 (`?renderer=webgl`); strict mode (`CI`) fails a missing build instead of
skipping. The engine is the real Studio over a synthetic flat parcel. Nothing here can reach
an image service: the key variable is removed, and every request goes to the Studio's origin.

Make it real draws its passes from the viewport's camera (ADR 0029 M7 D17): with nothing built in
view it says so and sends nothing; with a deck in view the engine receives 1024 x 768 depth and
object passes and answers with the price. The budget gate is also covered by
`viewer/tests/yard/light-make-real.test.ts` with a fake engine. The design drawn over a photo
needs matched points on the 3D ground, which the app does not offer yet.
"""

import base64

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401

pytestmark = pytest.mark.viewer

JPEG_NO_EXIF_SCRIPT = """async () => {
  const c = document.createElement('canvas'); c.width = 64; c.height = 48;
  c.getContext('2d').fillRect(0, 0, 64, 48);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg'));
  const buf = new Uint8Array(await blob.arrayBuffer());
  let s = ''; for (const b of buf) s += String.fromCharCode(b);
  return btoa(s);
}"""


def _open_light(page, server):
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    requests: list[str] = []
    page.on("request", lambda r: requests.append(r.url))
    page.goto(f"{server.origin}/?ui=yard&renderer=webgl")
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    page.keyboard.press("5")
    expect(page.get_by_role("heading", name="Make it real")).to_be_visible()
    return errors, requests


def _altitude(page) -> float:
    return float(page.locator("output[data-sun-altitude]").get_attribute("data-sun-altitude"))


def test_the_time_bar_moves_the_sun_and_a_winter_dawn_has_none(studio, monkeypatch):  # noqa: F811
    page, server, _tmp = studio
    errors, requests = _open_light(page, server)
    expect(page.locator("output[data-sun-altitude]")).to_be_visible()
    page.get_by_label("Time of day").fill(str(13 * 60 + 30))
    page.wait_for_function(
        "() => { const o = document.querySelector('output[data-sun-altitude]');"
        " const a = Number(o.dataset.sunAltitude); return a > 61.5 && a < 63; }"
    )
    noon = _altitude(page)
    # The viewport's own sun (the one that casts the shadow) is the one the readout follows.
    canvas_alt = float(
        page.locator("canvas.yard-viewport-canvas").get_attribute("data-sun-altitude")
    )
    assert abs(canvas_alt - noon) < 0.06
    page.get_by_label("Time of day").fill(str(16 * 60))
    page.wait_for_function(
        "(n) => Number(document.querySelector('output[data-sun-altitude]')"
        ".dataset.sunAltitude) < n - 5",
        arg=noon,
    )
    page.wait_for_function(
        "(n) => Number(document.querySelector('canvas.yard-viewport-canvas')"
        ".dataset.sunAltitude) < n - 5",
        arg=noon,
    )
    page.get_by_label("Date").select_option("2026-12-21")
    page.get_by_label("Time of day").fill(str(6 * 60))
    expect(page.get_by_text("The sun is below the horizon.")).to_be_visible()
    assert errors == []
    assert all(u.startswith(server.origin) for u in requests)


def test_the_look_toggle_is_stylized_by_default_and_switches_to_realistic(studio):  # noqa: F811
    page, server, _tmp = studio
    errors, _requests = _open_light(page, server)
    box = page.get_by_label("Realistic look")
    expect(box).not_to_be_checked()
    box.click()  # not check(): the failed load puts the box back at once
    # The viewport publishes its renderer, so the realistic assets load (lazy) and the box stays on.
    expect(box).to_be_checked(timeout=60_000)
    expect(
        page.get_by_text("The realistic look did not load. Staying with the stylized look.")
    ).to_have_count(0)
    assert errors == []


def test_make_it_real_sends_nothing_when_it_cannot_make_a_picture(studio, monkeypatch):  # noqa: F811
    monkeypatch.delenv("FAL_KEY", raising=False)
    page, server, _tmp = studio
    _errors, requests = _open_light(page, server)
    page.get_by_role("button", name="Make it real…").click()
    expect(page.locator("[data-refusal]")).to_contain_text("Make it real is off")
    assert [u for u in requests if "make-real/prepare" in u or "make-real/run" in u] == []
    # Budget exhausted: refused with no prepare and no run.
    page.route(
        "**/make-real",
        lambda route: route.fulfill(
            json={"available": True, "pictures_left": 0, "price_microusd": 50000, "reason": None}
        ),
    )
    page.get_by_role("button", name="Make it real…").click()
    expect(page.locator("[data-refusal]")).to_contain_text("no pictures left")
    assert [u for u in requests if "make-real/prepare" in u or "make-real/run" in u] == []
    # Pictures left, but nothing is built in view: said plainly, still nothing sent.
    page.unroute("**/make-real")
    page.route(
        "**/make-real",
        lambda route: route.fulfill(
            json={"available": True, "pictures_left": 9, "price_microusd": 50000, "reason": None}
        ),
    )
    page.get_by_role("button", name="Make it real…").click()
    expect(page.locator("[data-refusal]")).to_contain_text("No deck, pergola")
    assert [u for u in requests if "make-real/prepare" in u or "make-real/run" in u] == []
    assert all(u.startswith(server.origin) for u in requests)


def test_a_photo_is_read_and_the_pose_stays_unknown_without_matched_points(studio):  # noqa: F811
    page, server, _tmp = studio
    errors, _requests = _open_light(page, server)
    jpeg = base64.b64decode(page.evaluate(JPEG_NO_EXIF_SCRIPT))
    page.locator("input[type=file]").set_input_files(
        {"name": "yard.jpg", "mimeType": "image/jpeg", "buffer": jpeg}
    )
    status = page.locator("[data-pose-status]")
    expect(status).to_have_attribute("data-pose-status", "unknown", timeout=15_000)
    expect(page.locator("[data-focal]")).to_contain_text("does not say what lens")
    expect(page.locator(".light-photo path")).to_have_count(0)
    expect(page.get_by_text("Illustrative")).to_have_count(0)
    assert errors == []


def test_make_it_real_sends_the_passes_of_a_placed_deck_and_shows_the_price(studio):  # noqa: F811
    page, server, _tmp = studio
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server.origin}/?ui=yard&renderer=webgl")
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    canvas = page.locator("canvas.yard-viewport-canvas")
    expect(canvas).to_have_attribute("data-backend", "webgl2", timeout=30_000)
    page.get_by_role("button", name="Start from nothing").click()
    page.keyboard.press("2")
    page.get_by_role("button", name="Deck", exact=False).first.click()
    box = canvas.bounding_box()
    assert box is not None
    x0, y0 = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move(x0 + 40, y0 + 30, steps=4)
    page.mouse.up()
    page.get_by_role("button", name="Place deck").click()
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()
    page.keyboard.press("5")
    page.route(
        "**/make-real",
        lambda route: route.fulfill(
            json={"available": True, "pictures_left": 9, "price_microusd": 50000, "reason": None}
        ),
    )
    bodies: list[dict] = []
    page.on(
        "request",
        lambda r: bodies.append(r.post_data_json) if r.url.endswith("make-real/prepare") else None,
    )
    page.get_by_role("button", name="Make it real…").click()
    expect(page.locator("[data-price]")).to_contain_text("$0.05", timeout=60_000)
    assert len(bodies) == 1
    body = bodies[0]
    assert len(base64.b64decode(body["depth_f32"])) == 1024 * 768 * 4
    assert len(base64.b64decode(body["ids_u32"])) == 1024 * 768 * 4
    assert [o["kind"] for o in body["objects"]] == ["deck"]
    assert body["objects"][0]["code"] == 1
    assert body["option"] == "A"
    assert errors == []


def test_five_matched_spots_are_sent_and_a_flat_lot_stays_unknown(studio):  # noqa: F811
    page, server, _tmp = studio
    errors, _requests = _open_light(page, server)
    page.get_by_role("button", name="Start from nothing").click()
    page.get_by_role("button", name="New option").click()  # an option to match against
    jpeg = base64.b64decode(page.evaluate(JPEG_NO_EXIF_SCRIPT))
    page.locator("input[type=file]").set_input_files(
        {"name": "yard.jpg", "mimeType": "image/jpeg", "buffer": jpeg}
    )
    view = page.locator("[data-photo-view]")
    expect(view).to_be_visible(timeout=15_000)
    match = page.get_by_role("button", name="Match the photo")
    expect(match).to_be_disabled()
    canvas = page.locator("canvas.yard-viewport-canvas")
    box = canvas.bounding_box()
    assert box is not None
    bodies: list[dict] = []
    page.on(
        "request",
        lambda r: bodies.append(r.post_data_json) if r.url.endswith("/pose") else None,
    )
    # candidate spots on the canvas itself (panels sit over its edges); a tap that misses the
    # ground leaves the photo point waiting, so the next candidate is tried
    candidates = page.evaluate(
        """() => { const out = []; const c = document.querySelector('canvas.yard-viewport-canvas');
        for (let y = 0.95; y > 0.45; y -= 0.03) for (let x = 0.3; x < 0.7; x += 0.05) {
          const px = innerWidth * x, py = innerHeight * y;
          if (document.elementFromPoint(px, py) === c) out.push([px, py]); }
        return out; }"""
    )
    used = 0
    for i in range(5):
        svg = view.locator("svg").bounding_box()
        assert svg is not None
        page.mouse.click(svg["x"] + svg["width"] * (0.2 + 0.15 * i), svg["y"] + svg["height"] * 0.5)
        while view.get_attribute("data-pairs") == str(i):
            assert used < len(candidates), "no tap landed on the ground"
            px, py = candidates[used]
            used += 1
            page.mouse.click(px, py)
            page.wait_for_timeout(150)
    expect(match).to_be_enabled()
    match.click()
    expect(page.locator("[data-reason]")).to_be_visible(timeout=30_000)
    expect(view).to_have_attribute("data-pose-status", "unknown")
    expect(page.locator("[data-photo-line]")).to_have_count(0)
    assert len(bodies) == 1 and len(bodies[0]["pairs"]) == 5
    assert bodies[0]["option"] == "A"
    # absolute heights (pick + the pack origin's height), not heights above the origin
    heights = [pair["point"][2] for pair in bodies[0]["pairs"]]
    assert all(900 < z < 1300 for z in heights), heights
    assert max(heights) - min(heights) < 0.5  # a flat lot
    assert errors == []
