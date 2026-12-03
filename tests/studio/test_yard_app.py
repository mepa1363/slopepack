"""APP-01: `?ui=yard` mounts the Yard app lazily; the contractor Studio is unchanged without it.

Forced WebGL 2 (`?renderer=webgl`). Strict mode (`CI`) fails a missing build instead of skipping.
"""

import re

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401

pytestmark = pytest.mark.viewer

LIGHT_PLACEHOLDER = "Light settings arrive here."


def _open_yard(page, server, extra=""):
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server.origin}/?ui=yard&renderer=webgl{extra}")
    expect(page.locator(".yard-app")).to_be_visible()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)  # site and design loaded
    return errors


def test_the_yard_app_mounts_with_six_verbs_a_webgl_canvas_and_the_example_layer(studio):  # noqa: F811
    page, server, _tmp = studio
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    errors = _open_yard(page, server)
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    canvas = page.locator("canvas.yard-viewport-canvas")
    expect(canvas).to_have_attribute("data-backend", "webgl2", timeout=30_000)
    expect(canvas).to_have_attribute("data-ground", "ready")
    expect(canvas).to_have_attribute(
        "data-layers", re.compile(r"(^|,)light(,|$)")
    )  # other surfaces add layers
    page.wait_for_function(
        "() => Number(document.querySelector('canvas.yard-viewport-canvas').dataset.frames) >= 1"
    )
    expect(page.get_by_role("navigation", name="Workspaces")).to_have_count(0)
    assert errors == []


def test_pressing_5_opens_the_light_surface_panel(studio):  # noqa: F811
    page, server, _tmp = studio
    _open_yard(page, server)
    page.keyboard.press("5")
    expect(page.get_by_role("button", name="Light")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text(LIGHT_PLACEHOLDER)).to_be_visible()
    page.keyboard.press("1")  # Shape has no surface yet: the honest placeholder
    expect(page.get_by_text("This part of the yard is not ready yet.")).to_be_visible()


def test_without_ui_yard_studio_is_the_contractor_ui_and_never_loads_the_app(studio):  # noqa: F811
    page, server, _tmp = studio
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("navigation", name="Workspaces")).to_be_visible()
    expect(page.locator(".yard-app")).to_have_count(0)
    assert [u for u in requested if "mount" in u] == []


def _tabs(page, expected):
    """The option tabs read as "A Option A"; retries until they match."""
    links = page.locator(".yard-option a")
    expect(links).to_have_text(
        [re.compile(r"^" + t[0] + r"\s*" + re.escape(t[1:]) + r"$") for t in expected]
    )


def _saved(page):
    expect(page.locator(".yard-save")).to_have_attribute("data-status", "saved", timeout=15_000)


def test_a_new_project_offers_starters_and_the_chosen_one_survives_a_reload(studio):  # noqa: F811
    page, server, _tmp = studio
    _open_yard(page, server)
    card = page.get_by_role("region", name="Ideas to start from")
    expect(card).to_be_visible(timeout=15_000)
    expect(card.get_by_role("button", name="Use this idea")).to_have_count(3)
    card.get_by_role("button", name="Use this idea").first.click()
    expect(card).to_have_count(0)
    _tabs(page, ["ALevel patio by the house"])
    _saved(page)
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    _tabs(page, ["ALevel patio by the house"])
    expect(page.get_by_role("region", name="Ideas to start from")).to_have_count(0)
    # one undo takes the whole starter back, and that is saved too
    page.keyboard.press("z")
    expect(page.get_by_role("region", name="Ideas to start from")).to_be_visible(timeout=15_000)
    _saved(page)
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    _tabs(page, [])  # a new project has no option until one is made


def test_options_can_be_created_and_switched_and_survive_a_reload(studio):  # noqa: F811
    page, server, _tmp = studio
    _open_yard(page, server)
    page.get_by_role("button", name="Start from nothing").click()
    _tabs(page, [])
    page.get_by_role("button", name="New option").click()
    page.get_by_role("button", name="New option").click()
    _tabs(page, ["AOption A", "BOption B"])
    expect(page.locator(".yard-option a[aria-current=page]")).to_have_text(
        re.compile(r"^B\s*Option B$")
    )
    _saved(page)
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    _tabs(page, ["AOption A", "BOption B"])
    page.locator(".yard-option a").first.click()
    expect(page.locator(".yard-option a[aria-current=page]")).to_have_text(
        re.compile(r"^A\s*Option A$")
    )


def _canvas(page):
    canvas = page.locator("canvas.yard-viewport-canvas")
    expect(canvas).to_have_attribute("data-camera-rig", "ready", timeout=30_000)
    expect(canvas).to_have_attribute("data-ground", "ready")
    return canvas


def test_the_viewport_draws_the_terrain_and_orbit_moves_the_camera(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open_yard(page, server)
    canvas = _canvas(page)
    page.wait_for_function(
        "() => Number(document.querySelector('canvas.yard-viewport-canvas').dataset.frames) >= 2"
    )
    before = canvas.get_attribute("data-camera-pose")
    box = canvas.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 140, y + 40, steps=8)
    page.mouse.up()
    page.wait_for_function(
        "(was) => document.querySelector('canvas.yard-viewport-canvas').dataset.cameraPose !== was",
        arg=before,
    )
    assert errors == []


def test_the_sun_time_changes_the_sun_and_the_ground_pick_reads_the_terrain(studio):  # noqa: F811
    page, server, _tmp = studio
    _open_yard(page, server)
    canvas = _canvas(page)
    page.keyboard.press("5")
    four_pm = float(canvas.get_attribute("data-sun-altitude"))
    page.get_by_label("Time of day").fill("720")
    page.wait_for_function(
        "(was) => document.querySelector('canvas.yard-viewport-canvas')"
        ".dataset.sunAltitude !== was",
        arg=f"{four_pm:.1f}",
    )
    noon = float(canvas.get_attribute("data-sun-altitude"))
    assert noon > four_pm > 0  # solstice: the sun is higher at noon than at four

    page.get_by_role("button", name="Pick a spot on the ground").click()
    box = canvas.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    picked = page.locator("output[data-h]")
    expect(picked).to_be_visible()
    east, north = (
        float(picked.get_attribute("data-east")),
        float(picked.get_attribute("data-north")),
    )
    assert 100_000 < east < 1_000_000 and 0 < north < 10_000_000  # projected EPSG:2955 metres
    assert (
        abs(float(picked.get_attribute("data-h"))) < 50
    )  # metres above the pack origin: the lot's ground


def test_journey_open_orbit_sun_edit_undo_redo_reload(studio):  # noqa: F811
    """The whole loop of the spec's first acceptance journey, on forced WebGL 2."""
    page, server, _tmp = studio
    errors = _open_yard(page, server)
    canvas = _canvas(page)
    page.get_by_role("button", name="Start from nothing").click()
    # orbit
    before = canvas.get_attribute("data-camera-pose")
    box = canvas.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 120, y + 30, steps=8)
    page.mouse.up()
    page.wait_for_function(
        "(was) => document.querySelector('canvas.yard-viewport-canvas').dataset.cameraPose !== was",
        arg=before,
    )
    # sun
    page.keyboard.press("5")
    page.get_by_label("Time of day").fill("600")
    expect(canvas).to_have_attribute("data-sun-altitude", re.compile(r"^-?\d+\.\d$"))
    # edit, undo, redo
    page.get_by_role("button", name="New option").click()
    page.get_by_role("button", name="New option").click()
    _tabs(page, ["AOption A", "BOption B"])
    page.keyboard.press("z")
    _tabs(page, ["AOption A"])
    page.keyboard.press("Shift+Z")
    _tabs(page, ["AOption A", "BOption B"])
    _saved(page)
    # reload: the same options, the same active tab, no errors
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    _tabs(page, ["AOption A", "BOption B"])
    page.keyboard.press("z")  # the reloaded history is the server's: undo still works
    _tabs(page, ["AOption A"])
    assert errors == []
