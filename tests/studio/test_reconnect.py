"""Browser checks for the Reconnect screen and honest library loading."""

import os

import pytest
from playwright.sync_api import expect, sync_playwright
from tests.studio.test_journey import _shot

from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer
LIBRARY_ERROR = "Studio couldn't load your projects."


@pytest.fixture
def server(tmp_path):
    if not (DIST / "studio.html").exists():
        if os.environ.get("CI"):
            pytest.fail("CI must build Studio before running browser tests.")
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    import threading

    with make_server(tmp_path / "lots") as running:
        thread = threading.Thread(target=running.serve_forever)
        thread.start()
        try:
            yield running
        finally:
            running.shutdown()
            thread.join()


@pytest.fixture
def page(server):
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(20_000)
        yield page
        browser.close()


def _assert_reconnect(page):
    expect(page.get_by_role("heading", name="Reconnect to Studio")).to_be_visible()
    expect(page.get_by_role("heading", name="Reconnect to Studio")).to_be_focused()
    expect(page.get_by_text("Your projects are safe on this computer.")).to_be_visible()
    expect(page.get_by_text("SlopePack Studio.command")).to_be_visible()
    expect(page.get_by_text("No projects yet")).to_have_count(0)
    expect(page.get_by_role("heading", name=LIBRARY_ERROR)).to_have_count(0)


def test_missing_session_shows_reconnect(page, server):
    page.goto(server.origin)
    _assert_reconnect(page)
    _shot(page, "reconnect-1440")


def test_wrong_session_shows_reconnect(page, server):
    page.goto(f"{server.origin}/#session=wrong")
    _assert_reconnect(page)


def test_valid_session_shows_library(page, server):
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("heading", name="Projects", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Reconnect to Studio")).to_have_count(0)


def test_the_first_screen_is_one_address_box_with_honest_copy(page, server):
    page.goto(f"{server.origin}/#session={server.session}")
    page.get_by_role("button", name="New project").click()
    expect(
        page.get_by_role("heading", name="Put in your address. See your yard, then design it.")
    ).to_be_visible()
    expect(page.get_by_text("Calgary addresses only for now.")).to_be_visible()
    expect(
        page.get_by_text("Terrace options you draw are checked against the real slope.")
    ).to_be_visible()
    expect(page.get_by_text("every idea is checked")).to_have_count(0)  # nothing not built
    expect(page.get_by_label("Home address")).to_be_visible()
    expect(page.get_by_label("Project name")).to_be_hidden()  # optional, collapsed
    expect(page.get_by_role("button", name="Find my yard")).to_be_visible()


def test_session_lost_after_loading_shows_reconnect(page, server):
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("heading", name="Projects", exact=True)).to_be_visible()
    server.session = "rotated"  # the launcher was restarted
    page.get_by_role("button", name="New project").click()
    page.get_by_label("Home address").fill("123 Synthetic Avenue SW")
    page.get_by_role("button", name="Find my yard").click()
    _assert_reconnect(page)


def test_server_error_is_not_an_empty_library_and_can_retry(page, server):
    page.route(
        "**/api/v1/projects",
        lambda route: route.fulfill(
            status=500,
            content_type="application/json",
            body='{"code":"local_error","message":"Studio could not read local data."}',
        ),
    )
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("heading", name=LIBRARY_ERROR)).to_be_focused()
    expect(page.get_by_text("No projects yet")).to_have_count(0)
    page.unroute("**/api/v1/projects")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", name="Projects", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name=LIBRARY_ERROR)).to_have_count(0)


def test_stopped_launcher_is_reported_separately(page, server):
    page.route("**/api/v1/projects", lambda route: route.abort())
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("heading", name="Studio isn't running")).to_be_visible()
    expect(page.get_by_text("No projects yet")).to_have_count(0)


def test_empty_library_says_what_to_do(page, server):
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_text("Each project is one Calgary property.")).to_be_visible()
    empty = page.locator(".empty")
    expect(empty).to_contain_text(
        "No projects yet. Choose New project and enter a Calgary address."
    )
    expect(empty).to_contain_text("command line")
    _shot(page, "projects-empty-1440")


@pytest.mark.parametrize(
    ("term", "key", "sent_value"),
    [
        ("100000001", "parcel_id", "100000001"),
        ("0000 0001-2", "parcel_id", "000000012"),
        ("123 SYNTHETIC AVENUE SW", "address", "123 SYNTHETIC AVENUE SW"),
        ("2 Avenue SW", "address", "2 Avenue SW"),
    ],
)
def test_lookup_text_decides_between_parcel_id_and_address(page, server, term, key, sent_value):
    sent: list[dict] = []

    def refuse(route):
        sent.append(route.request.post_data_json)
        route.fulfill(
            status=404,
            content_type="application/json",
            body='{"code":"not_found","message":"No Calgary parcel matched."}',
        )

    page.route("**/api/v1/projects/*/resolve", refuse)
    page.goto(f"{server.origin}/#session={server.session}")
    page.get_by_role("button", name="New project").click()
    expect(page.get_by_label("Find by")).to_have_count(0)
    page.get_by_label("Home address").fill(term)
    page.get_by_role("button", name="Find my yard").click()
    expect(page.get_by_role("alert")).to_contain_text("No Calgary parcel matched")
    assert len(sent) == 1
    assert sent[0][key] == sent_value
    assert ({"address", "parcel_id"} - {key}).isdisjoint(sent[0])
