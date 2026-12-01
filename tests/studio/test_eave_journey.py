"""Browser check: the 3D site view shows the house and trees, and the eave can be confirmed."""

import threading
from datetime import date

import pytest
from playwright.sync_api import expect, sync_playwright
from tests.studio.test_eave_endpoint import (  # noqa: F401  (fixtures)
    built,
    built_with_far_house,
    job,
)

from slopepack.pack_structures import write_eave_confirmation
from slopepack.studio import engine
from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer


def _open(lot):
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    return make_server(lot.root.parent)


def test_house_and_labels_render_toggle_and_the_eave_can_be_confirmed(built):  # noqa: F811
    with _open(built) as server, sync_playwright() as runtime:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(30_000)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"{server.origin}/#session={server.session}")
            page.locator(".project-row").get_by_role("button", name="Open", exact=True).click()
            expect(page.locator("canvas.three-map")).to_be_visible()
            label = page.locator(".massing-label")
            expect(label.first).to_have_text(
                "House, roof shape schematic, estimated · lower roof 6.0 ± 0.9 m "
                "· upper roof 6.0 ± 0.9 m · surface model 2020-10-08"
            )
            card = page.locator(".structures-card")
            expect(card).to_contain_text("Lower roof")
            expect(card).not_to_contain_text("about the eave")
            expect(card).to_contain_text("Estimated from the 2020 surface model")
            expect(page.locator(".legend")).to_contain_text("roof shape schematic")
            house = page.get_by_label("House (3D)")
            expect(house).to_be_checked()
            house.uncheck()
            expect(page.locator(".massing-label")).to_have_count(0)
            house.check()
            expect(page.locator(".massing-label").first).to_be_visible()
            page.get_by_label("Eave height (m)").fill("6.25")
            page.get_by_role("button", name="Use my height").click()
            expect(card).to_contain_text("Confirmed by you on")
            expect(card).to_contain_text("6.3 ± 0.1 m")
            expect(card).to_contain_text("lower roof (not the eave) was 6.0 ± 0.9 m, 2020-10-08")
            expect(page.locator(".massing-label").first).to_contain_text("confirmed by you")
            page.get_by_role("button", name="Use the estimate again").click()
            expect(card).not_to_contain_text("Confirmed by you")
            assert errors == []
            browser.close()
        finally:
            server.shutdown()
            thread.join()


def test_notes_are_shown_and_a_stale_confirmation_can_be_removed(built_with_far_house):  # noqa: F811
    lot = built_with_far_house
    write_eave_confirmation(lot.root, "0123456789abcdef", 6.0, date(2026, 12, 1))
    engine.confirm_eave(lot, job(lot), 1, 0, 6.25, today=date(2026, 12, 1))  # rebuild reads it
    with _open(lot) as server, sync_playwright() as runtime:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(30_000)
            page.goto(f"{server.origin}/#session={server.session}")
            page.locator(".project-row").get_by_role("button", name="Open", exact=True).click()
            reason = "the footprint covers no cells of the height raster"
            expect(page.locator(".massing-notes")).to_contain_text(f"Building 2: {reason}.")
            card = page.locator(".structures-card")
            expect(card).to_contain_text(f"Building 2: height unknown. {reason}")
            expect(card).to_contain_text("Your confirmed eave height (6 m on 2026-12-01)")
            page.get_by_role("button", name="Remove my eave height").click()
            expect(card).not_to_contain_text("Your confirmed eave height")
            expect(page.get_by_role("button", name="Remove my eave height")).to_have_count(0)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
