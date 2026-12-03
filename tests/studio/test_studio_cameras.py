"""M2-13: Studio's 3D view uses the Orbit / Plan / Walk rig (camera-controls) with a switch.

Plan: the terrain's bounding box fits the canvas with a 5 % margin, north up, corners within 1 px.
"""

import json

import pytest
from playwright.sync_api import expect, sync_playwright
from tests.conftest import make_ramp_cog
from tests.studio.test_accessibility import DIST, _built_site, _serve, studio  # noqa: F401

pytestmark = pytest.mark.viewer


@pytest.fixture
def studio_ramp(tmp_path, monkeypatch):
    """The synthetic lot with its sloped ground kept (the shared fixture flattens it)."""
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    with _serve(tmp_path / "lots", monkeypatch, tile) as server, sync_playwright() as runtime:
        page = _built_site(runtime, server, "")
        yield page
        page.context.browser.close()


def _ready(page):
    """The canvas with the lazy camera rig loaded (before then the switch is inert)."""
    canvas = page.locator("canvas.three-map[data-frames]")
    expect(canvas).to_have_attribute("data-camera-rig", "ready", timeout=30_000)
    return canvas


def _settled(page):
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.cameraSettled === 'true'"
    )


def _expected_corners(box, width, height, margin=0.05):
    bw, bh = box["maxX"] - box["minX"], box["maxZ"] - box["minZ"]
    scale = min(width * (1 - 2 * margin) / bw, height * (1 - 2 * margin) / bh)
    cx, cy = width / 2, height / 2
    # north up: z = -north, so the smallest z (north) is at the top
    return [
        [cx - bw * scale / 2, cy - bh * scale / 2],
        [cx + bw * scale / 2, cy - bh * scale / 2],
        [cx + bw * scale / 2, cy + bh * scale / 2],
        [cx - bw * scale / 2, cy + bh * scale / 2],
    ]


def test_the_switch_offers_three_cameras_and_orbit_is_the_default(studio):  # noqa: F811
    page, _server, _tmp = studio
    _ready(page)
    group = page.get_by_role("group", name="Camera")
    for name in ("Look around", "From above", "Walk"):
        expect(group.get_by_role("button", name=name)).to_be_visible()
    expect(group.get_by_role("button", name="Look around")).to_have_attribute(
        "aria-pressed", "true"
    )


def test_from_above_fits_the_terrain_box_with_a_five_percent_margin_north_up(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _ready(page)
    page.get_by_role("group", name="Camera").get_by_role("button", name="From above").click()
    expect(canvas).to_have_attribute("data-camera", "plan")
    # The 400 ms transition ends with the exact frame: wait for the corners to settle.
    page.wait_for_function(
        """() => { const c = document.querySelector('canvas.three-map');
                   return c.dataset.cameraSettled === 'true' && c.dataset.planCorners; }"""
    )
    box = json.loads(canvas.get_attribute("data-plan-box"))
    corners = json.loads(canvas.get_attribute("data-plan-corners"))
    size = page.evaluate(
        "() => { const c = document.querySelector('canvas.three-map');"
        " return [c.clientWidth, c.clientHeight]; }"
    )
    for got, want in zip(corners, _expected_corners(box, *size), strict=True):
        assert abs(got[0] - want[0]) <= 1 and abs(got[1] - want[1]) <= 1, (got, want)


def test_walk_puts_the_eye_one_point_six_metres_above_the_ground(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _ready(page)
    page.get_by_role("group", name="Camera").get_by_role("button", name="Walk").click()
    expect(canvas).to_have_attribute("data-camera", "walk")
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.cameraSettled === 'true'"
    )
    clearance = float(canvas.get_attribute("data-eye-above-ground"))
    assert abs(clearance - 1.6) <= 0.01, clearance


def test_a_pointer_drag_orbits_the_camera(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _ready(page)
    before = canvas.get_attribute("data-camera-pose")
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 120, box["y"] + box["height"] / 2 + 40, steps=8)
    page.mouse.up()
    page.wait_for_function(
        "(b) => document.querySelector('canvas.three-map').dataset.cameraPose !== b", arg=before
    )


def test_walk_keeps_the_eye_at_one_point_six_over_a_sloped_ground_at_one_and_two_times(
    studio_ramp,
):
    page = studio_ramp
    canvas = _ready(page)
    page.get_by_role("group", name="Camera").get_by_role("button", name="Walk").click()
    expect(canvas).to_have_attribute("data-camera", "walk")
    _settled(page)
    y1 = float(canvas.get_attribute("data-camera-pose").split(",")[1])
    assert abs(float(canvas.get_attribute("data-eye-above-ground")) - 1.6) <= 0.01
    page.locator(".exaggeration-select").select_option("2")
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.exaggeration === '2'"
    )
    page.wait_for_timeout(300)
    assert abs(float(canvas.get_attribute("data-eye-above-ground")) - 1.6) <= 0.01
    y2 = float(canvas.get_attribute("data-camera-pose").split(",")[1])
    # drawn ground doubles, the 1.6 m does not: y2 - 1.6 == 2 * (y1 - 1.6)
    assert abs((y2 - 1.6) - 2 * (y1 - 1.6)) <= 0.02, (y1, y2)


def test_w_walks_north_and_the_eye_follows_the_ground(studio_ramp):
    page = studio_ramp
    canvas = _ready(page)
    page.get_by_role("group", name="Camera").get_by_role("button", name="Walk").click()
    _settled(page)
    before = [float(v) for v in canvas.get_attribute("data-camera-pose").split(",")]
    page.mouse.move(
        *(lambda b: (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2))(canvas.bounding_box())
    )
    # A frame moves the walker at most 0.14 m (dt is capped at 0.1 s) and the post pipeline
    # makes frames slow on software GL: hold W until it has moved, not for a fixed time.
    page.keyboard.down("w")
    page.wait_for_function(
        "(z) => +document.querySelector('canvas.three-map')"
        ".dataset.cameraPose.split(',')[2] < z - 0.6",
        arg=before[2],
        timeout=60_000,
    )
    page.keyboard.up("w")
    page.wait_for_timeout(300)
    after = [float(v) for v in canvas.get_attribute("data-camera-pose").split(",")]
    assert after[2] < before[2] - 0.5, (before, after)  # z = -north: it moved north
    assert abs(float(canvas.get_attribute("data-eye-above-ground")) - 1.6) <= 0.05
