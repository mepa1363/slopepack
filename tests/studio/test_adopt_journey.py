"""Browser check: a command-line lot is prepared for Studio from the library."""

import os
import threading

import pytest
from playwright.sync_api import expect, sync_playwright
from tests.studio.test_journey import _shot

from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer


def test_library_prepares_command_line_lot(cli_library):
    if not (DIST / "studio.html").exists():
        if os.environ.get("CI"):
            pytest.fail("CI must build Studio before running browser tests.")
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    projects, cli = cli_library
    with make_server(projects.root) as server, sync_playwright() as runtime:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(30_000)
            page.goto(f"{server.origin}/#session={server.session}")
            row = page.locator(".project-row")
            expect(row.get_by_text("Made with the command line")).to_be_visible()
            _shot(page, "projects-cli-adopt-1440")
            row.get_by_role("button", name="Prepare for Studio").click()
            tabs = page.get_by_role("navigation", name="Workspaces")
            site = tabs.get_by_role("button", name="Site", exact=True)
            expect(site).to_have_attribute("aria-current", "page")
            expect(page.get_by_text("Revision 1")).to_be_visible()
            expect(page.get_by_role("button", name="Prepare for Studio")).to_have_count(0)
            expect(page.locator("[data-next-step]")).to_have_count(1)
            expect(page.locator("[data-next-step]")).to_have_text("Start a design")
            expect(tabs.get_by_role("button", name="Deliver", exact=True)).to_have_count(1)
            page.get_by_role("button", name="All projects", exact=True).click()
            expect(page.get_by_text("Made with the command line")).to_have_count(0)
            browser.close()
        finally:
            server.shutdown()
            thread.join()


def test_next_step_and_advanced_menu_prepare_command_line_lot(cli_library):
    if not (DIST / "studio.html").exists():
        if os.environ.get("CI"):
            pytest.fail("CI must build Studio before running browser tests.")
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    projects, cli = cli_library
    with make_server(projects.root) as server, sync_playwright() as runtime:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(30_000)
            page.goto(f"{server.origin}/#session={server.session}")
            page.locator(".project-row").get_by_role("button", name="Open", exact=True).click()
            step = page.locator("[data-next-step]")
            expect(step).to_have_count(1)
            expect(step).to_have_text("Prepare for Studio")
            page.locator(".advanced-menu > summary").click()
            menu = page.locator(".advanced-items")
            expect(menu.get_by_role("button", name="Prepare for Studio")).to_be_visible()
            expect(menu.get_by_role("button", name="Improve terrain", exact=False)).to_be_visible()
            expect(menu.get_by_role("button", name="Rebuild terrain from source")).to_be_visible()
            expect(
                menu.get_by_role("button", name="Load options file edited in QGIS")
            ).to_be_disabled()
            page.keyboard.press("Tab")
            page.keyboard.press("Escape")
            expect(menu).to_be_hidden()
            expect(page.locator(".advanced-menu > summary")).to_be_focused()
            page.set_viewport_size({"width": 1024, "height": 768})
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            assert page.evaluate(
                "(h => h.scrollWidth <= h.clientWidth)(document.querySelector('header.header'))"
            )
            page.set_viewport_size({"width": 1440, "height": 900})
            step.click()
            expect(page.get_by_text("Revision 1")).to_be_visible()
            expect(page.locator("[data-next-step]")).to_have_text("Start a design")
            page.locator(".advanced-menu > summary").click()
            expect(
                page.locator(".advanced-items").get_by_role("button", name="Prepare for Studio")
            ).to_have_count(0)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
