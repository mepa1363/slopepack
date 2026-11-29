"""Pointer and ownership smoke test for both live-board adapters."""

import json

from journey import OUT, URL, click, drag, fixture_poly, snap, state, wait
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", args=["--use-angle=metal"])
    observed = {}
    for kind, selector in [("Excalidraw", ".excalidraw"), ("tldraw", ".tl-container")]:
        pg = b.new_page(viewport={"width": 1160, "height": 780})
        pg.goto(URL)
        wait(pg)
        click(pg, "#board")
        pg.wait_for_selector(".excalidraw")
        if kind != "Excalidraw":
            pg.locator("#boardEngine").select_option(kind)
        pg.wait_for_selector(selector)
        click(pg, "#embed")
        click(pg, "[data-camera=top]")
        pg.wait_for_timeout(200)
        points = fixture_poly(pg, [[0, -3], [4, -3], [4, 0], [0, 0], [0, -3]])
        drag(pg, points)
        click(pg, "[data-convert=deck]")
        after = state(pg)
        assert len(after["objects"]) == 1
        pg.mouse.move(80, 320)
        pg.mouse.wheel(100, -160)
        pg.wait_for_timeout(180)
        assert state(pg) == after
        snap(pg, "embedded-" + kind.lower())
        click(pg, "#embed")
        assert not pg.locator("#world").is_visible()
        click(pg, "#view3d")
        assert state(pg) == after
        observed[kind] = {
            "live_editor_decks": len(after["objects"]),
            "board_wheel_preserved_world": True,
            "focus_return_preserved_revision": True,
            "raw_samples": len(after["strokes"][0]["samples"]),
        }
        pg.close()
    (OUT / "embedded.json").write_text(json.dumps(observed, indent=2) + "\n")
    print(observed)
