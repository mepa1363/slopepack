"""SURF-paint: the Paint verb in the Yard app. Forced WebGL 2 (`?renderer=webgl`).

Strict mode makes a skip fail, so the journey runs against the real ground the app core publishes
(`ctx.ground`). The yard looks at a lot whose ground is a flat plane.
"""

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401

pytestmark = pytest.mark.viewer


def _open_paint(page, server):
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server.origin}/?ui=yard&renderer=webgl")
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=60_000)
    page.keyboard.press("4")
    expect(page.get_by_role("button", name="Paint")).to_have_attribute("aria-pressed", "true")
    return errors


_ADD_OPTION_A = """async () => {
  const id = JSON.parse(localStorage.getItem('sp-active')).id;
  const session = sessionStorage.getItem('slopepack-session') ?? '';
  const headers = { 'Content-Type': 'application/json', 'X-Studio-Session': session };
  const url = `/api/v1/projects/${id}/design`;
  const design = await (await fetch(url, { headers })).json();
  if ('A' in (design.draft.options ?? {})) return 'present';
  const op = {
    op: 'set_option', op_id: '0'.repeat(31) + '1', origin: 'hand', at: '2026-12-02',
    action: 'create', slot: 'A', name: 'Option A',
  };
  const body = JSON.stringify({ expected_revision: design.revision, ops: [op] });
  const reply = await fetch(url + '/ops', { method: 'POST', headers, body });
  return reply.status;
}"""


def _with_option_a(page, server):
    """A fresh project has no option and the app cannot add one yet; the design API can."""
    errors = _open_paint(page, server)
    assert page.evaluate(_ADD_OPTION_A) in ("present", 200)
    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=60_000)
    page.keyboard.press("4")
    return errors


def _ready(page):
    expect(page.get_by_text("The ground is still loading.")).to_have_count(0, timeout=30_000)


def _square(page, half=70):
    box = page.locator("canvas.yard-viewport-canvas").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    corners = [(-half, -half), (half, -half), (half, half), (-half, half), (-half, -half + 2)]
    page.mouse.move(cx + corners[0][0], cy + corners[0][1])
    page.mouse.down()
    for dx, dy in corners[1:]:
        page.mouse.move(cx + dx, cy + dy, steps=12)
    page.mouse.up()
    return cx, cy


def test_the_paint_panel_offers_the_pen_and_the_brush(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open_paint(page, server)
    expect(page.get_by_role("button", name="Draw a shape")).to_be_visible()
    expect(page.get_by_role("button", name="Brush")).to_be_visible()
    expect(page.get_by_text("Nothing painted yet.")).to_be_visible()
    page.get_by_role("button", name="Brush").click()
    for name in ("Lawn", "Mulch", "Gravel", "Pavers", "Flagstone", "Bare soil", "0.5 m"):
        expect(page.get_by_role("button", name=name)).to_be_visible()
    assert errors == []


def test_draw_a_patio_undo_redo_paint_a_lawn_and_find_it_after_a_reload(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _with_option_a(page, server)
    _ready(page)
    page.get_by_role("button", name="Draw a shape").click()
    with page.expect_response(lambda r: r.url.endswith("/drawings/preview") and r.status == 200):
        _square(page)
    report = page.locator(".correction-report")
    expect(report).to_be_visible()
    expect(report.locator(".correction-headline")).not_to_be_empty()
    expect(report.get_by_text("This can be a patio or lawn.")).to_be_visible()
    page.get_by_role("button", name="Patio").click()
    expect(page.get_by_text("On the ground: Pavers.")).to_be_visible()
    page.keyboard.press("z")
    expect(page.get_by_text("Nothing painted yet.")).to_be_visible()
    page.keyboard.press("Shift+Z")
    expect(page.get_by_text("On the ground: Pavers.")).to_be_visible()

    page.keyboard.press("Escape")
    page.get_by_role("button", name="Brush").click()
    page.get_by_role("button", name="Lawn").click()
    page.get_by_role("button", name="2 m").click()
    box = page.locator("canvas.yard-viewport-canvas").bounding_box()
    with page.expect_response(lambda r: r.url.endswith("/design/ops") and r.status == 200):
        page.mouse.click(box["x"] + box["width"] * 0.25, box["y"] + box["height"] * 0.5)
    expect(page.get_by_text("On the ground: Lawn, Pavers.")).to_be_visible()

    page.reload()
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=60_000)
    page.keyboard.press("4")
    expect(page.get_by_text("On the ground: Lawn, Pavers.")).to_be_visible()
    assert errors == []
