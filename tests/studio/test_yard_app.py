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
    expect(page.locator(".yard-verb")).to_have_count(6)  # the design has loaded
    return errors


def test_the_yard_app_mounts_with_six_verbs_a_webgl_canvas_and_the_example_layer(studio):  # noqa: F811
    page, server, _tmp = studio
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    errors = _open_yard(page, server)
    expect(page.locator(".yard-verb")).to_have_count(6)
    canvas = page.locator("canvas.yard-viewport-canvas")
    expect(canvas).to_have_attribute("data-backend", "webgl2", timeout=30_000)
    expect(canvas).to_have_attribute("data-layers", "light")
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
    expect(links).to_have_text([re.compile(r"^" + t[0] + r"\s*" + re.escape(t[1:]) + r"$") for t in expected])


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
    expect(page.locator(".yard-verb")).to_have_count(6)
    _tabs(page, ["ALevel patio by the house"])
    expect(page.get_by_role("region", name="Ideas to start from")).to_have_count(0)
    # one undo takes the whole starter back, and that is saved too
    page.keyboard.press("z")
    expect(page.get_by_role("region", name="Ideas to start from")).to_be_visible(timeout=15_000)
    _saved(page)
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6)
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
    expect(page.locator(".yard-verb")).to_have_count(6)
    _tabs(page, ["AOption A", "BOption B"])
    page.locator(".yard-option a").first.click()
    expect(page.locator(".yard-option a[aria-current=page]")).to_have_text(
        re.compile(r"^A\s*Option A$")
    )
