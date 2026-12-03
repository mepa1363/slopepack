"""M2-13: Studio's 3D view uses the Orbit / Plan / Walk rig (camera-controls) with a switch.

Plan: the terrain's bounding box fits the canvas with a 5 % margin, north up, corners within 1 px.
"""

import json

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401  (the shared synthetic-lot fixture)

pytestmark = pytest.mark.viewer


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
    canvas = page.locator("canvas.three-map[data-frames]")
    expect(canvas).to_have_attribute("data-camera", "orbit", timeout=20_000)
    group = page.get_by_role("group", name="Camera")
    for name in ("Look around", "From above", "Walk"):
        expect(group.get_by_role("button", name=name)).to_be_visible()
    expect(group.get_by_role("button", name="Look around")).to_have_attribute(
        "aria-pressed", "true"
    )


def test_from_above_fits_the_terrain_box_with_a_five_percent_margin_north_up(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = page.locator("canvas.three-map[data-frames]")
    expect(canvas).to_have_attribute("data-camera", "orbit", timeout=20_000)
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
    canvas = page.locator("canvas.three-map[data-frames]")
    expect(canvas).to_have_attribute("data-camera", "orbit", timeout=20_000)
    page.get_by_role("group", name="Camera").get_by_role("button", name="Walk").click()
    expect(canvas).to_have_attribute("data-camera", "walk")
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.cameraSettled === 'true'"
    )
    clearance = float(canvas.get_attribute("data-eye-above-ground"))
    assert abs(clearance - 1.6) <= 0.01, clearance


def test_a_pointer_drag_orbits_the_camera(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = page.locator("canvas.three-map[data-frames]")
    expect(canvas).to_have_attribute("data-camera", "orbit", timeout=20_000)
    before = canvas.get_attribute("data-camera-pose")
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 120, box["y"] + box["height"] / 2 + 40, steps=8)
    page.mouse.up()
    page.wait_for_function(
        "(b) => document.querySelector('canvas.three-map').dataset.cameraPose !== b", arg=before
    )
