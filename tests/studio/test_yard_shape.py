"""SURF-shape (M3-11b): the Shape verb in the Yard app. Forced WebGL 2 (`?renderer=webgl`).

The lot's ground is a flat plane at 1000.0 m, so the answers can be worked out by hand: a new pad
starts at 1000.0 m, a step is 0.05 m, and a wall on a flat lot is as high as the pad is raised.
The preview the browser computes must equal the engine's number once the engine has checked.
"""
# ruff: noqa: E501

import re

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401
from tests.studio.test_yard_paint import _ADD_OPTION_A

pytestmark = pytest.mark.viewer

# The parcel is 30 x 40 m with the 10 x 10 m house in the middle (tests/conftest.py); cells are 1 m. The pad
# the journeys use is 6 x 6 m north of the house, with room for a gentle slope inside the parcel. Its 36 cell
# centres sit at .5 m, so a 0.50 m raise needs exactly 0.5 x 36 x 1 = 18.0 m3 of fill.
PAD = [
    [705_008.0, 5_659_024.0],
    [705_014.0, 5_659_024.0],
    [705_014.0, 5_659_030.0],
    [705_008.0, 5_659_030.0],
]
PARCEL = (705_000.0, 5_659_000.0, 705_030.0, 5_659_040.0)
HOUSE = (705_010.0, 5_659_010.0, 705_020.0, 5_659_020.0)

_POST_PAD = """async (ring) => {
  const id = JSON.parse(localStorage.getItem('sp-active')).id;
  const session = sessionStorage.getItem('slopepack-session') ?? '';
  const headers = { 'Content-Type': 'application/json', 'X-Studio-Session': session };
  const url = `/api/v1/projects/${id}/design`;
  const design = await (await fetch(url, { headers })).json();
  const op = {
    op: 'add', op_id: '0'.repeat(30) + '07', origin: 'hand', at: '2026-12-03', target: 'stamp',
    id: '0'.repeat(30) + '08', kind: 'terrace', option: 'A', note: 'a test pad',
    geometry_projected: { type: 'Polygon', coordinates: [[...ring, ring[0]]] },
    values: { level_m: { v: 1000.0, src: 'default' } },
  };
  const reply = await fetch(url + '/ops', { method: 'POST', headers, body: JSON.stringify({ expected_revision: design.revision, ops: [op] }) });
  return reply.status;
}"""


def _open(page, server, pad=False):
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server.origin}/?ui=yard&renderer=webgl")
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=60_000)
    assert page.evaluate(_ADD_OPTION_A) in ("present", 200)
    if pad:
        assert page.evaluate(_POST_PAD, PAD) == 200
    page.goto(f"{server.origin}/?ui=yard&renderer=webgl")
    expect(page.locator(".yard-verb")).to_have_count(6, timeout=60_000)
    page.keyboard.press("1")
    expect(page.get_by_role("button", name="Shape")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text("The ground is still loading.")).to_have_count(0, timeout=30_000)
    return errors


def _start_from_nothing(page):
    card = page.get_by_role("button", name="Start from nothing")
    if card.count():
        card.click()


def _design(page):
    page.wait_for_timeout(450)  # the app saves 300 ms after a change
    expect(page.get_by_text("Saved", exact=True)).to_be_visible(timeout=15_000)
    reply = page.evaluate(
        """async () => {
          const id = JSON.parse(localStorage.getItem('sp-active')).id;
          const session = sessionStorage.getItem('slopepack-session') ?? '';
          return (await fetch(`/api/v1/projects/${id}/design`, { headers: { 'X-Studio-Session': session } })).json();
        }"""
    )
    return reply["draft"]


def _drag_pad(page):
    """Drag a rectangle across the middle of the view: the camera looks along the parcel's diagonal, so a
    horizontal drag spans about equal distances east and north."""
    box = page.locator("canvas.yard-viewport-canvas").bounding_box()
    x, y = box["x"] + box["width"] * 0.62, box["y"] + box["height"] * 0.6
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 70, y + 14, steps=10)
    page.mouse.up()


def _level(page) -> float:
    return float(_design(page)["stamps"][0]["params"]["level_m"]["value"])


def _chip(page, label):
    return (
        page.locator(".shape-row", has=page.get_by_text(label, exact=True))
        .locator(".truth-chip-text")
        .first
    )


def _checked(page):
    page.get_by_role("button", name="Check with the engine").click()
    expect(page.get_by_text("Checked by the engine")).to_be_visible(timeout=60_000)


def _number(text: str) -> float:
    return float(re.search(r"-?\d+(?:\.\d+)?", text.replace("~", "")).group())


def test_the_shape_panel_offers_the_terrace_and_the_sketch_and_no_unbuilt_tools(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open(page, server)
    expect(page.get_by_role("button", name="Level terrace")).to_be_visible()
    expect(page.get_by_role("button", name="Rough sketch (idea only)")).to_be_visible()
    for name in ("Smooth", "Retaining wall", "Steps", "Path", "Mound or swale"):
        expect(page.get_by_role("button", name=name)).to_have_count(0)
    assert errors == []


def test_dragging_a_rectangle_adds_a_level_terrace_with_stored_defaults(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open(page, server)
    _start_from_nothing(page)
    page.get_by_role("button", name="Level terrace").click()
    _drag_pad(page)
    stamps = _design(page)["stamps"]
    assert len(stamps) == 1
    params = stamps[0]["params"]
    assert params["edges"] == {"value": "wwww", "source": "default"}
    assert params["batter_ratio"] == {"value": 3.0, "source": "default"}
    assert params["level_m"]["value"] == 1000.0  # the mean of a flat lot, snapped to 0.05 m
    assert len(stamps[0]["geometry_projected"]["coordinates"][0]) == 5
    assert errors == []


def test_set_the_level_and_edges_then_the_engine_agrees_with_the_preview(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open(page, server, pad=True)
    assert _level(page) == 1000.0

    up = page.get_by_role("button", name="Raise the terrace 5 cm")
    up.click()
    up.click()
    assert _level(page) == 1000.10
    strip = page.get_by_role("slider", name="Drag to set the level")
    box = strip.bounding_box()
    sx, sy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(sx, sy)
    page.mouse.down()
    page.mouse.move(sx, sy - 40, steps=8)
    page.mouse.up()
    assert _level(page) == 1000.50  # one drag, one op
    page.keyboard.press("z")
    assert _level(page) == 1000.10  # one undo step undoes the whole drag
    page.keyboard.press("Shift+Z")
    assert _level(page) == 1000.50

    # all four edges are walls: the closed form is 0.5 x 36 cells x 1 m2 = 18.0 m3 of fill, 0 of dig
    assert _number(_chip(page, "Fill").inner_text()) == 18.0
    assert "~" in _chip(page, "Fill").inner_text()
    _checked(page)
    assert _chip(page, "Fill").inner_text().startswith("18.0")
    assert "~" not in _chip(page, "Fill").inner_text()
    assert _number(_chip(page, "Dig").inner_text()) == 0.0
    walls = page.get_by_text(re.compile(r"^Wall on the "))
    expect(walls).to_have_count(4)
    expect(page.get_by_text("needs a permit / professional review")).to_have_count(0)

    # a gentle slope on the south edge: the browser's preview and the engine give the same number
    page.get_by_role("button", name=re.compile(r"south edge: retaining wall")).click()
    expect(page.get_by_role("button", name=re.compile(r"south edge: gentle slope"))).to_be_visible()
    assert _design(page)["stamps"][0]["params"]["edges"]["value"].count("b") == 1
    preview = _number(_chip(page, "Fill").inner_text())
    assert preview > 18.0
    expect(_chip(page, "Fill")).to_contain_text("~")
    expect(page.get_by_text("Changed since the last check: numbers are previews")).to_be_visible()
    _checked(page)
    assert "~" not in _chip(page, "Fill").inner_text()
    assert _number(_chip(page, "Fill").inner_text()) == preview
    expect(walls).to_have_count(3)

    # 1.50 m of wall, four walls: the rule is 1.2 m and the lot's sigma is 0.5 m, so the engine does not guess
    page.get_by_role("button", name=re.compile(r"south edge: gentle slope")).click()
    for _ in range(20):
        page.get_by_role("button", name="Raise the terrace 5 cm").click()
    assert _level(page) == 1001.50
    _checked(page)
    expect(page.get_by_text("needs a permit / professional review")).to_have_count(0)
    expect(
        page.get_by_text(
            "permit rule not known: the height is within 2 sigma of the 1.2 m threshold"
        ).first
    ).to_be_visible()

    # 2.50 m of wall is above the rule by more than 2 sigma: now it says so
    box = page.get_by_role("slider", name="Drag to set the level").bounding_box()
    sx, sy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(sx, sy)
    page.mouse.down()
    page.mouse.move(sx, sy - 100, steps=8)  # +1.00 m
    page.mouse.up()
    assert _level(page) == 1002.50
    _checked(page)
    expect(page.get_by_text("needs a permit / professional review")).to_have_count(4)
    assert errors == []


def test_a_rough_sketch_is_stored_as_concept_and_changes_no_checked_number(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open(page, server, pad=True)
    page.get_by_role("button", name="Raise the terrace 5 cm").click()
    _checked(page)
    cut, fill = _number(_chip(page, "Dig").inner_text()), _number(_chip(page, "Fill").inner_text())
    page.get_by_role("button", name="Rough sketch (idea only)").click()
    # low on the left of the view: on the ground, below the panel (1440 x 900)
    page.mouse.move(540, 830)
    page.mouse.down()
    page.mouse.move(610, 835, steps=10)
    page.mouse.up()
    brushes = _design(page)["brushes"]
    assert len(brushes) == 1, page.locator(".shape-panel [role=status]").all_inner_texts()
    assert len(brushes) == 1 and len(brushes[0]["geometry_projected"]["coordinates"]) <= 500
    assert brushes[0]["params"]["radius_m"]["source"] == "default"
    expect(page.get_by_text("concept: excluded from checks")).to_be_visible()
    _checked(page)
    assert (
        _number(_chip(page, "Dig").inner_text()),
        _number(_chip(page, "Fill").inner_text()),
    ) == (cut, fill)
    assert errors == []


def test_the_overlays_switch_on_and_off(studio):  # noqa: F811
    page, server, _tmp = studio
    errors = _open(page, server, pad=True)
    canvas = page.locator("canvas.yard-viewport-canvas")
    page.get_by_label("Show how steep").check()
    expect(canvas).to_have_attribute("data-overlay", "slope")
    page.get_by_label("Show dig and fill").check()
    expect(canvas).to_have_attribute("data-overlay", "cutfill")
    page.get_by_label("Show dig and fill").uncheck()
    expect(canvas).to_have_attribute("data-overlay", "none")
    strip = page.get_by_role("slider", name="Drag to set the level").bounding_box()
    sx, sy = strip["x"] + strip["width"] / 2, strip["y"] + strip["height"] / 2
    page.mouse.move(sx, sy)
    page.mouse.down()
    page.mouse.move(sx, sy - 100, steps=8)  # +1.00 m
    page.mouse.up()
    page.get_by_label("Show contours").check()
    page.get_by_label("Show which way water runs").check()
    expect(canvas).not_to_have_attribute("data-contours", "0")
    # the lot's sigma_v is 0.5 m: a 1:3 slope is not steep enough to beat that, so no arrow is drawn (no false precision)
    expect(canvas).to_have_attribute("data-flow-arrows", "0")
    assert errors == []
