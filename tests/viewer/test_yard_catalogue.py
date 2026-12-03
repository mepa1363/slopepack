"""M4-01: every catalogue item is a button with a name and a place in the focus order."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def _read(page) -> dict:  # type: ignore[no-untyped-def]
    return page.evaluate("window.__catalogue()")


def test_every_build_item_has_a_name_a_role_and_focus_order() -> None:
    seen: dict = {}

    def actions(page) -> None:  # type: ignore[no-untyped-def]
        seen["build"] = _read(page)
        page.keyboard.press("3")
        seen["plant"] = _read(page)
        page.keyboard.press("5")
        seen["light"] = _read(page)
        page.keyboard.press("2")
        page.keyboard.press("Tab")
        seen["focus"] = page.evaluate("document.activeElement.textContent")
        page.keyboard.press("Enter")
        seen["pressed"] = _read(page)["items"][0]["pressed"]

    run_case("catalogue", query="verb=build", actions=actions)
    build = seen["build"]["items"]
    assert len(build) == 8
    for item in build:
        assert item["tag"] == "BUTTON", "a real button, so its role is button"
        assert item["name"] and item["full"].startswith(item["name"] + " "), (
            "a name, then its size, with a space between"
        )
        assert item["tabindex"] == 0, "no positive tabindex: focus follows the page order"
        assert item["thumbHidden"] == "true", "the picture is decorative, the name is the text"
    assert [i["name"] for i in build][:2] == ["Deck", "Pergola"]
    assert seen["plant"]["verb"] == "plant" and len(seen["plant"]["items"]) == 42
    assert seen["plant"]["items"][0]["name"] == "Planting bed"
    assert seen["light"]["items"] == [], "Light has nothing to place"
    assert seen["focus"].startswith("Deck"), "Tab reaches the first item first"
    assert seen["pressed"] == "true", "Enter picks the focused item"


def test_the_rail_and_the_keys_agree_and_the_plant_list_says_its_sizes_are_starter_values() -> None:
    seen: dict = {}

    def actions(page) -> None:  # type: ignore[no-untyped-def]
        page.keyboard.press("3")
        seen["note"] = page.evaluate("document.querySelector('.starter-note')?.textContent")
        page.keyboard.press("Alt+2")
        seen["after_alt"] = page.evaluate("window.__catalogue().verb")

    data = run_case("catalogue", query="verb=build", actions=actions)
    assert data["shellVerbs"] == data["keyVerbs"], "key N is the Nth rail button"
    assert "starter values" in seen["note"]
    assert seen["after_alt"] == "plant", "Alt+2 is the browser's, not ours"
