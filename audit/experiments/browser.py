"""Exercise the packaged main viewer in an offline browser. Run against the pinned checkout."""

import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from tests.conftest import lot as site_fixture
from tests.conftest import make_plane_lot

from slopepack.steps.derive import derive
from slopepack.steps.package import package

LAYOUT = dict(
    source="Audit synthetic design",
    date="2026-11-28",
    deck_start=[0, 2],
    direction=[0, 1],
    width_m=4,
    extended_depth_m=8,
    hybrid_depth_m=4,
    planting=[-8, 6, -3, 16],
    play=[-2.1, 12.1, -1.9, 16],
    route=[[-3, 4], [-2.5, 8], [-2, 13]],
)


def capture(out):
    out.mkdir(parents=True)
    results = {"requests": [], "errors": [], "observations": []}
    with TemporaryDirectory() as scratch, sync_playwright() as runtime:
        lot = site_fixture.__wrapped__(Path(scratch))
        make_plane_lot(lot, a=0, b=-0.25)
        derive(lot)
        (lot.root / "exploration.json").write_text(json.dumps(LAYOUT))
        package(lot, viewer_html=Path("viewer/dist/index.html").resolve(), no_pdf=True)
        browser = runtime.chromium.launch()
        context = browser.new_context(
            offline=True,
            viewport={"width": 1200, "height": 820},
            record_video_dir=out,
            record_video_size={"width": 960, "height": 656},
        )
        page = context.new_page()
        page.on("pageerror", lambda error: results["errors"].append(str(error)))
        page.on("request", lambda r: results["requests"].append(r.url.split(":")[0]))
        start = time.monotonic()
        page.goto((lot.pack / "index.html").as_uri())
        page.get_by_role("tab", name="Explore").click()
        page.get_by_role("radio", name="Extended deck").wait_for()
        results["load_through_explore_ready_s"] = time.monotonic() - start

        def shot(name):
            page.screenshot(path=out / f"{name}.png", animations="disabled")
            page.wait_for_timeout(250)

        shot("today")
        page.get_by_role("button", name="Brief", exact=True).click()
        for brief in [
            "Keep a level outdoor table.",
            "Remove every deck and use native planting only.",
        ]:
            page.get_by_role("textbox", name="What would you like to do here?").fill(brief)
            results["observations"].append(
                {"brief": brief, "radios": page.get_by_role("radio").all_text_contents()}
            )
        shot("conflicting-brief")
        page.get_by_role("radio", name="Extended deck").click()
        page.get_by_role("radio", name="Section").click()
        shot("8m-section")
        slider = page.get_by_role("slider", name="Deck depth")
        initial = page.evaluate("window.__slopepack.elevationAt(0,10)")
        for i in range(5):
            for key in ["ArrowLeft", "ArrowRight"]:
                for _ in range(8):
                    slider.press(key)
                results["observations"].append(
                    {
                        "edit": key,
                        "cycle": i + 1,
                        "readout": page.locator("#explore-reading").inner_text(),
                        "terrain_probe": page.evaluate("window.__slopepack.elevationAt(0,10)"),
                    }
                )
        page.get_by_role("radio", name="Short deck + garden").click()
        page.get_by_role("radio", name="Plan").click()
        shot("hybrid-plan")
        page.get_by_role("button", name="Review idea").click()
        page.get_by_role("textbox", name="Notes").fill("Keep this alternative.")
        page.get_by_role("button", name="Save idea").click()
        page.reload()
        page.get_by_role("tab", name="Explore").click()
        page.get_by_role("button", name="Open saved idea").click()
        results["restored_selection"] = page.get_by_role("radio", checked=True).all_text_contents()
        page.set_viewport_size({"width": 375, "height": 820})
        shot("mobile-restored")
        results["mobile_width"] = page.evaluate("[innerWidth,document.documentElement.scrollWidth]")
        results["original_probe"] = initial
        results["browser"] = browser.version
        video = page.video
        context.close()
        video.path().rename(out / "explorer.webm")
        browser.close()
    (out / "actions.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    capture(Path(sys.argv[1]).resolve())
