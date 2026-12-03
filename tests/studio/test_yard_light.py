"""SURF-light: the Light verb in the Yard app (M7, M9) against the real Studio server.

Forced WebGL 2 (`?renderer=webgl`); strict mode (`CI`) fails a missing build instead of
skipping. The engine is the real Studio over a synthetic flat parcel. Nothing here can reach
an image service: the key variable is removed, and every request goes to the Studio's origin.

What this does not show, and why: the price dialog needs picture passes drawn from the
viewport's camera (ADR 0029 D17, not built), so in the app Make it real says so and sends
nothing. The dialog and the budget gate are covered by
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


def test_the_look_toggle_is_stylized_by_default_and_never_breaks_the_page(studio):  # noqa: F811
    page, server, _tmp = studio
    errors, _requests = _open_light(page, server)
    box = page.get_by_label("Realistic look")
    expect(box).not_to_be_checked()
    box.click()  # not check(): the failed load puts the box back at once
    # The viewport offers no renderer yet, so the realistic assets cannot load.
    # The page says so and stays stylized.
    expect(
        page.get_by_text("The realistic look did not load. Staying with the stylized look.")
    ).to_be_visible(timeout=30_000)
    expect(box).not_to_be_checked()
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
    # Pictures left, but the viewport cannot draw the passes yet: said plainly, still nothing sent.
    page.unroute("**/make-real")
    page.route(
        "**/make-real",
        lambda route: route.fulfill(
            json={"available": True, "pictures_left": 9, "price_microusd": 50000, "reason": None}
        ),
    )
    page.get_by_role("button", name="Make it real…").click()
    expect(page.locator("[data-refusal]")).to_contain_text("depth and object passes")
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
