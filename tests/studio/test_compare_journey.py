"""SURF-compare: Compare, chat and the history strip work in the running Yard app.

Forced WebGL 2 (`?renderer=webgl`). Strict mode (`CI`) fails a missing build instead of skipping.
The chat provider is a fake that returns a recorded fixture: no network, no key.
"""

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401
from tests.studio.test_chat import FakeProvider
from tests.studio.test_objects_endpoint import DAY, job
from tests.studio.test_yard_app import _open_yard

from slopepack.studio import design, objects
from slopepack.studio.design import Draft

pytestmark = pytest.mark.viewer


def _seed_two_options(page, server):
    """Options A and B, one deck in each, checked by the engine."""
    pid = page.evaluate("JSON.parse(localStorage.getItem('sp-active')).id")
    lot = server.projects.get(pid)
    snapshot = design.draft_state(lot)
    design.save_draft(
        lot, snapshot["revision"], Draft(options={"A": "Deck", "B": "Wider deck"}), "edit",
        snapshot["source_options_sha"],
    )  # fmt: skip
    for option, x, y, object_id in (
        ("A", 705025.0, 5659030.0, "d" * 32),
        ("B", 705008.0, 5659032.0, "e" * 32),
    ):
        revision = design.draft_state(lot)["revision"]
        objects.add_object(
            lot, job(lot), revision, kind="deck", option=option, x=x, y=y,
            object_id=object_id, today=DAY,
        )  # fmt: skip
    return lot


def _log(lot) -> list[dict]:
    return design.design_state(lot)["log"]


def test_compare_chat_and_history_work_in_the_app(studio, monkeypatch):  # noqa: F811
    page, server, _tmp = studio
    lot = _seed_two_options(page, server)
    document = design.checks(lot)["document"]
    assert {o["option"] for o in document["options"]} == {"A", "B"}
    cut = next(o for o in document["options"] if o["option"] == "A")["cut_m3"]["value"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    server.chat_provider = FakeProvider("widen_feet")
    errors = _open_yard(page, server)

    page.keyboard.press("6")
    expect(page.get_by_role("heading", name="Compare your options")).to_be_visible()
    expect(page.get_by_role("columnheader", name="A. Deck")).to_be_visible()
    expect(page.get_by_role("columnheader", name="B. Wider deck")).to_be_visible()
    row = page.get_by_role("row", name="Soil to dig out")
    expect(row.get_by_role("cell").first).to_contain_text(f"{cut:.1f} m³")

    views = page.locator(".compare-view svg")
    box = views.first.bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 40)
    page.mouse.down()
    page.mouse.move(box["x"] + 90, box["y"] + 70, steps=4)
    page.mouse.up()
    assert views.first.get_attribute("viewBox") == views.nth(1).get_attribute("viewBox")

    before = len(_log(lot))
    page.get_by_role("checkbox", name="Send my message to Anthropic to read it").check()
    page.get_by_role("textbox", name="Describe a change").fill("make the deck 2 feet wider")
    page.get_by_role("button", name="Send").click()
    pending = page.locator(".chat-pending")
    expect(pending).to_be_visible(timeout=30_000)
    expect(pending).to_contain_text("This adds 0, changes 1 and removes 0.")
    assert len(_log(lot)) == before  # a ghost is not a change
    page.get_by_role("button", name="Accept").click()
    page.wait_for_function("() => document.querySelectorAll('.yard-history li').length === 1")
    last = _poll(lambda: _log(lot)[-1] if len(_log(lot)) == before + 1 else None)
    assert (last["op"], last["origin"]) == ("batch", "chat")
    expect(page.locator(".yard-history li").last).to_have_attribute("title", "Change 1, from chat")

    # Reject adds nothing.
    page.get_by_role("textbox", name="Describe a change").fill("make the deck 2 feet wider")
    page.get_by_role("button", name="Send").click()
    expect(pending).to_be_visible(timeout=30_000)
    page.get_by_role("button", name="Reject").click()
    expect(pending).to_have_count(0)
    page.wait_for_timeout(800)
    assert len(_log(lot)) == before + 1

    # Scrubbing previews without changing anything; releasing commits.
    slider = page.get_by_role("slider", name="Show the design after this many changes")
    slider.evaluate(
        "(el) => { el.value = 0; el.dispatchEvent(new Event('input', { bubbles: true })); }"
    )
    expect(page.locator(".yard-history li.undone")).to_have_count(0)
    slider.evaluate("(el) => el.dispatchEvent(new Event('change', { bubbles: true }))")  # release
    expect(page.locator(".yard-history li.undone")).to_have_count(1)
    slider.press("End")
    expect(page.locator(".yard-history li.undone")).to_have_count(0)
    assert errors == []


def test_chat_is_hidden_with_the_reason_when_there_is_no_key(studio, monkeypatch):  # noqa: F811
    page, server, _tmp = studio
    _seed_two_options(page, server)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _open_yard(page, server)
    page.keyboard.press("6")
    expect(page.get_by_role("status").filter(has_text="Chat is off")).to_be_visible()
    expect(page.get_by_role("textbox", name="Describe a change")).to_have_count(0)


def _poll(read, tries=40):
    import time

    for _ in range(tries):
        value = read()
        if value is not None:
            return value
        time.sleep(0.25)
    raise AssertionError("the server log did not reach the expected length")
