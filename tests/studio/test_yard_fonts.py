"""M2-17: `?ui=yard` uses the self-hosted fonts; Studio without it never fetches them."""

import json
from pathlib import Path

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401
from tests.studio.test_yard_app import _open_yard

pytestmark = pytest.mark.viewer

ASSETS = Path(__file__).resolve().parents[2] / "assets"
FACES = [
    '400 23px "Young Serif"',
    '400 15px "Atkinson Hyperlegible"',
    '700 15px "Atkinson Hyperlegible"',
]


def test_the_yard_app_loads_the_three_faces_and_they_are_the_pinned_files(studio):  # noqa: F811
    page, server, _tmp = studio
    fetched: list[str] = []
    page.on("response", lambda r: fetched.append(r.url) if r.url.endswith(".woff2") else None)
    _open_yard(page, server)
    expect(page.locator("html")).to_have_attribute("data-yard-fonts", "ready", timeout=20_000)
    for face in FACES:
        assert page.evaluate(
            "async (f) => (await document.fonts.load(f)).map(x => x.status)", face
        ) == ["loaded"]
    family = page.evaluate(
        "() => getComputedStyle(document.querySelector('.yard-wordmark')).fontFamily"
    )
    assert family.startswith('"Young Serif"')
    manifest = json.loads((ASSETS / "manifest.json").read_text())["assets"]
    pinned = {a["sha256"] for a in manifest if a["path"].endswith(".woff2")}
    got = {
        page.evaluate(
            """async (u) => { const b = await (await fetch(u)).arrayBuffer();
                 const h = await crypto.subtle.digest('SHA-256', b);
                 return [...new Uint8Array(h)]
                   .map(x => x.toString(16).padStart(2, '0')).join(''); }""",
            url,
        )
        for url in fetched
    }
    assert len(fetched) == 3 and got == pinned


def test_studio_without_the_flag_never_fetches_a_font(studio):  # noqa: F811
    page, server, _tmp = studio
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("navigation", name="Workspaces")).to_be_visible()
    page.wait_for_timeout(1500)
    assert [u for u in requested if u.endswith(".woff2")] == []
    assert page.evaluate("document.documentElement.dataset.yardFonts ?? null") is None
