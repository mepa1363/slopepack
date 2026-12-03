"""SURF-build: a deck and a hedge by pointer, no typed numbers; undo, redo, reload.

Forced WebGL 2 (`?renderer=webgl`); software GL is fine for behaviour. Strict mode (`CI`) fails a
missing build instead of skipping, and nothing here skips.
"""

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401

pytestmark = pytest.mark.viewer


def _drag(page, canvas, start, end):
    # a click on a panel button scrolls an ancestor of the canvas: scroll them back to the top
    canvas.evaluate("e => { for (let n = e; n; n = n.parentElement) n.scrollTop = 0; }")
    box = canvas.bounding_box()
    assert box is not None
    x0, y0 = box["x"] + box["width"] * start[0], box["y"] + box["height"] * start[1]
    x1, y1 = box["x"] + box["width"] * end[0], box["y"] + box["height"] * end[1]
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move((x0 + x1) / 2, (y0 + y1) / 2, steps=4)
    page.mouse.move(x1, y1, steps=4)
    page.mouse.up()


def test_place_a_deck_and_a_hedge_undo_redo_and_reload(studio):  # noqa: F811
    page, server, _tmp = studio
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    url = f"{server.origin}/?ui=yard&renderer=webgl"
    page.goto(url)
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    canvas = page.locator("canvas.yard-viewport-canvas")
    expect(canvas).to_have_attribute("data-backend", "webgl2", timeout=30_000)

    page.get_by_role("button", name="Start from nothing").click()  # the loading flow (APP-02)
    page.keyboard.press("2")
    page.get_by_role("button", name="Deck", exact=False).first.click()
    _drag(page, canvas, (0.55, 0.4), (0.6, 0.45))
    page.get_by_role("button", name="Place deck").click()
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()

    page.keyboard.press("3")
    page.get_by_role("button", name="Brandon cedar", exact=False).first.click()
    page.get_by_role("button", name="Hedge along a line").click()
    _drag(page, canvas, (0.55, 0.5), (0.7, 0.5))
    expect(page.get_by_text("Brandon cedar:", exact=False)).to_be_visible()

    page.keyboard.press("z")  # the hedge goes in one step
    expect(page.get_by_text("Brandon cedar:", exact=False)).to_have_count(0)
    page.keyboard.press("z")  # then the deck
    page.keyboard.press("2")
    expect(page.get_by_role("button", name="Deck, option A")).to_have_count(0)
    page.keyboard.press("Shift+Z")
    page.keyboard.press("Shift+Z")
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()
    page.keyboard.press("3")
    expect(page.get_by_text("Brandon cedar:", exact=False)).to_be_visible()

    page.wait_for_timeout(1500)  # the autosave debounce is 300 ms
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    page.keyboard.press("2")
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()
    page.keyboard.press("3")
    expect(page.get_by_text("Brandon cedar:", exact=False)).to_be_visible()
    assert errors == []


def test_two_options_built_with_no_typed_numbers(studio):  # noqa: F811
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
    _drag(page, canvas, (0.55, 0.4), (0.6, 0.45))
    page.get_by_role("button", name="Place deck").click()
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()

    page.get_by_role("button", name="New option").click()  # option B becomes the active one
    page.get_by_role("button", name="Start from nothing").click()
    page.get_by_role("button", name="Pergola", exact=False).first.click()
    _drag(page, canvas, (0.55, 0.5), (0.6, 0.55))
    page.get_by_role("button", name="Place pergola").click()
    expect(page.get_by_role("button", name="Pergola, option B")).to_be_visible()
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()

    page.wait_for_timeout(1500)  # the autosave debounce is 300 ms
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=30_000)
    page.keyboard.press("2")
    expect(page.get_by_role("button", name="Deck, option A")).to_be_visible()
    expect(page.get_by_role("button", name="Pergola, option B")).to_be_visible()
    assert errors == []
