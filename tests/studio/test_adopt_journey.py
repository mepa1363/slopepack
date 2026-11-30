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
            header = page.locator("header.header")
            expect(header.get_by_role("button", name="Deliver", exact=True)).to_have_count(1)
            expect(tabs.get_by_role("button", name="Deliver", exact=True)).to_have_count(1)
            page.get_by_role("button", name="Projects", exact=True).click()
            expect(page.get_by_text("Made with the command line")).to_have_count(0)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
