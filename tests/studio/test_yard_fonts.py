"""M2-17: `?ui=yard` uses the self-hosted fonts; Studio without it never fetches them."""

import hashlib
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect
from tests.studio.test_accessibility import studio  # noqa: F401
from tests.studio.test_journey import DIST
from tests.studio.test_yard_app import _open_yard

pytestmark = pytest.mark.viewer

ASSETS = Path(__file__).resolve().parents[2] / "assets"


def test_the_yard_app_loads_the_three_faces_and_they_are_the_pinned_files(studio):  # noqa: F811
    page, server, _tmp = studio
    fetched: list[str] = []
    page.on("response", lambda r: fetched.append(r.url) if r.url.endswith(".woff2") else None)
    _open_yard(page, server)
    expect(page.locator("html")).to_have_attribute("data-yard-fonts", "ready", timeout=20_000)
    loaded = page.evaluate(
        "() => [...document.fonts].filter(f => f.status === 'loaded')"
        ".map(f => `${f.weight} ${f.family}`).sort()"
    )
    assert loaded == [
        "400 Atkinson Hyperlegible",
        "400 Young Serif",
        "700 Atkinson Hyperlegible",
    ]
    family = page.evaluate(
        "() => getComputedStyle(document.querySelector('.yard-wordmark')).fontFamily"
    )
    assert family.startswith('"Young Serif"')
    # What the page fetched is what the manifest pins: hash the built files it was served.
    manifest = json.loads((ASSETS / "manifest.json").read_text())["assets"]
    pinned = {a["sha256"] for a in manifest if a["path"].endswith(".woff2")}
    names = {u.rsplit("/", 1)[1] for u in fetched}
    served = {
        hashlib.sha256(f.read_bytes()).hexdigest()
        for f in DIST.glob("assets/*.woff2")
        if f.name in names
    }
    assert len(names) == 3 and served == pinned


def test_studio_without_the_flag_never_fetches_a_font(studio):  # noqa: F811
    page, server, _tmp = studio
    requested: list[str] = []
    page.on("request", lambda r: requested.append(r.url))
    page.goto(f"{server.origin}/#session={server.session}")
    expect(page.get_by_role("navigation", name="Workspaces")).to_be_visible()
    page.wait_for_timeout(1500)
    assert [u for u in requested if u.endswith(".woff2")] == []
    assert page.evaluate("document.documentElement.dataset.yardFonts ?? null") is None
    assert page.evaluate("[...document.fonts].length") == 0  # no @font-face rule was added
