"""M2-15: two-click measure in Studio's 3D view, with a TruthChip readout and a sigma per end."""

import json
import math
import re

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401
from tests.studio.test_studio_cameras import _ready, _settled, studio_ramp  # noqa: F401

pytestmark = pytest.mark.viewer


def _pack(tmp):
    return json.loads(next(tmp.rglob("pack.json")).read_text())


def _plan_click(page, canvas, fx, fy):
    """Click at a fraction of the terrain box in Plan (north up), return the page coordinates."""
    corners = json.loads(canvas.get_attribute("data-plan-corners"))
    (x0, y0), (x1, _), (_, y3) = corners[0], corners[1], corners[3]
    box = canvas.bounding_box()
    x, y = box["x"] + x0 + fx * (x1 - x0), box["y"] + y0 + fy * (y3 - y0)
    page.mouse.click(x, y)
    return x - box["x"], y - box["y"]


def _camera_still(page, canvas):
    last = None
    for _ in range(40):
        pose = canvas.get_attribute("data-camera-pose")
        if pose == last:
            return
        last = pose
        page.wait_for_timeout(300)
    raise AssertionError("the camera never came to rest")


def _measure(canvas):
    return json.loads(canvas.get_attribute("data-measure"))


def _to_plan(page):
    canvas = _ready(page)
    page.get_by_role("group", name="Camera").get_by_role("button", name="From above").click()
    _settled(page)
    page.wait_for_function("() => document.querySelector('canvas.three-map').dataset.planCorners")
    expect(canvas).to_have_attribute("data-ground", "ready")
    page.get_by_role("button", name="Measure").click()
    expect(canvas).to_have_attribute("data-measure-tool", "on")
    return canvas


def test_flat_ground_gives_exact_heights_a_zero_rise_and_the_provenance_sigma(studio):  # noqa: F811
    page, _server, tmp = studio
    canvas = _to_plan(page)
    px = _plan_click(page, canvas, 0.3, 0.3)
    py = _plan_click(page, canvas, 0.7, 0.6)
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.measureHud === 'ready'"
    )
    m = _measure(canvas)
    pack = _pack(tmp)
    sigma = pack["provenance"]["dem"][m["fromBasis"]]["sigma_v_m"]
    assert m["status"] == "ok"
    assert (
        abs(m["fromRelH"] - (1000.0 - pack["origin"]["h"])) < 1e-3
    )  # the flat DEM, relative to the origin
    assert abs(m["deltaHM"]) < 1e-6 and m["slopePct"] < 1e-6
    assert m["sigmaFromM"] == sigma
    assert m["sigmaDeltaHM"] == pytest.approx(math.sqrt(2) * sigma, abs=1e-12)
    assert (
        abs(m["horizontalM"] - math.hypot(m["b"]["x"] - m["a"]["x"], m["b"]["y"] - m["a"]["y"]))
        < 1e-9
    )
    for got, want in ((m["aScreen"], px), (m["bScreen"], py)):  # the dots sit under the clicks
        assert abs(got[0] - want[0]) < 1.5 and abs(got[1] - want[1]) < 1.5, (got, want)
    chips = page.locator(".massing-label.measure-readout .truth-chip")
    expect(chips).to_have_count(5)
    expect(chips.nth(3)).to_contain_text(f"0.00 ± {m['sigmaDeltaHM']:.2f} m")


def test_one_click_waits_for_a_second_and_escape_clears_everything(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _to_plan(page)
    _plan_click(page, canvas, 0.4, 0.4)
    expect(canvas).to_have_attribute("data-measure", re.compile(r"aScreen"))
    m = _measure(canvas)
    assert m["a"] and m["b"] is None
    expect(page.locator(".measure-readout")).to_have_text("Click a second point")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Measure")).to_have_attribute("aria-pressed", "false")
    expect(canvas).to_have_attribute("data-measure-tool", "off")
    expect(page.locator(".measure-readout .truth-chip")).to_have_count(0)


def test_the_same_pixel_twice_is_unknown_with_the_reason(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _to_plan(page)
    _plan_click(page, canvas, 0.5, 0.5)
    _plan_click(page, canvas, 0.5, 0.5)
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.measureHud === 'ready'"
    )
    chip = page.locator(".measure-readout .truth-chip")
    expect(chip).to_have_count(1)
    expect(chip).to_contain_text(
        "Not known: The two points are the same place, so there is no slope."
    )


def test_a_sloped_lot_reports_a_rise_that_matches_its_slope(studio_ramp):  # noqa: F811
    page = studio_ramp
    canvas = _to_plan(page)
    _plan_click(page, canvas, 0.2, 0.3)
    _plan_click(page, canvas, 0.8, 0.7)
    page.wait_for_function(
        "() => document.querySelector('canvas.three-map').dataset.measureHud === 'ready'"
    )
    m = _measure(canvas)
    assert m["status"] == "ok" and abs(m["deltaHM"]) > 0.5, m
    assert abs(m["deltaHM"] - (m["toRelH"] - m["fromRelH"])) < 1e-9
    assert abs(m["slopePct"] - abs(m["deltaHM"]) / m["horizontalM"] * 100) < 1e-6


def test_orbit_at_two_times_keeps_the_dots_under_the_clicks_and_the_heights_true(studio_ramp):  # noqa: F811
    page = studio_ramp
    canvas = _ready(page)
    expect(canvas).to_have_attribute("data-ground", "ready")
    page.get_by_role("button", name="Measure").click()
    box = canvas.bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def measure_at(factor):
        page.locator(".exaggeration-select").select_option(factor)
        page.wait_for_function(
            "(f) => document.querySelector('canvas.three-map').dataset.exaggeration === f",
            arg=factor,
        )
        _camera_still(page, canvas)  # the camera glides to its new height first
        page.keyboard.press(
            "Escape"
        )  # a fresh measurement: the last result must not be read as the new one
        page.get_by_role("button", name="Measure").click()
        page.mouse.click(cx - 80, cy + 40)
        page.mouse.click(cx + 80, cy + 40)
        page.wait_for_function(
            "() => (document.querySelector('canvas.three-map').dataset.measure ?? '')"
            ".includes('\"status\"')"
        )
        m = _measure(canvas)
        for got, want in ((m["aScreen"], (cx - 80, cy + 40)), (m["bScreen"], (cx + 80, cy + 40))):
            assert (
                abs(got[0] - (want[0] - box["x"])) < 1.5
                and abs(got[1] - (want[1] - box["y"])) < 1.5
            )
        return m

    one = measure_at("1")
    two = measure_at("2")
    # the same pixels hit different ground once stretched; each answer is a true height
    for m in (one, two):
        assert m["status"] == "ok" and abs(m["deltaHM"] - (m["toRelH"] - m["fromRelH"])) < 1e-9
    # never the doubled drawing height
    assert abs(two["deltaHM"]) < abs(one["deltaHM"]) * 2 + 1


def test_measure_is_unavailable_in_walk(studio):  # noqa: F811
    page, _server, _tmp = studio
    _ready(page)
    page.get_by_role("group", name="Camera").get_by_role("button", name="Walk").click()
    expect(page.get_by_role("button", name="Measure")).to_be_disabled()
