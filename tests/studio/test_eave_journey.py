"""Browser check: the 3D site view shows the house and trees, and the eave can be confirmed."""

import threading

import pytest
from playwright.sync_api import expect, sync_playwright
from tests.studio.test_eave_endpoint import built  # noqa: F401  (fixture)

from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer


def test_house_and_labels_render_toggle_and_the_eave_can_be_confirmed(built):  # noqa: F811
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    root = built.root.parent
    with make_server(root) as server, sync_playwright() as runtime:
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
            expect(label.first).to_contain_text("lower roof 6.0 ± 0.9 m")
            expect(label.first).to_contain_text("2020-10-08")
            card = page.locator(".structures-card")
            expect(card).to_contain_text("Estimated from the 2020 surface model")
            house = page.get_by_label("House (3D)")
            expect(house).to_be_checked()
            house.uncheck()
            expect(page.locator(".massing-label")).to_have_count(0)
            house.check()
            expect(page.locator(".massing-label").first).to_be_visible()
            page.get_by_label("Eave height (m)").fill("6.25")
            page.get_by_role("button", name="Use my height").click()
            expect(page.locator(".structures-card")).to_contain_text("Confirmed by you on")
            expect(page.locator(".structures-card")).to_contain_text("6.3 ± 0.1 m")
            expect(page.locator(".massing-label").first).to_contain_text("confirmed by you")
            page.get_by_role("button", name="Use the estimate again").click()
            expect(page.locator(".structures-card")).not_to_contain_text("Confirmed by you")
            assert errors == []
            browser.close()
        finally:
            server.shutdown()
            thread.join()
