"""T11 software checks: keyboard-only path, contrast audit and WebGL context loss."""

import re
from pathlib import Path

import pytest
import rasterio
from playwright.sync_api import expect, sync_playwright
from tests.conftest import make_ramp_cog
from tests.studio.test_journey import ADDRESS, DIST, _serve

pytestmark = pytest.mark.viewer
CSS = Path(__file__).resolve().parents[2] / "viewer" / "src" / "studio" / "studio.css"
MIN_CLIENT_CONTROL_PX = 44


# --- contrast audit (pure Python, no browser) --------------------------------------------------


def _rules(css: str) -> dict[str, dict[str, str]]:
    """Map each selector to its merged declarations (later rules win)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules: dict[str, dict[str, str]] = {}
    for selectors, body in re.findall(r"([^{}@]+)\{([^{}]*)\}", css):
        declarations = dict(
            (k.strip(), v.strip())
            for k, v in (d.split(":", 1) for d in body.split(";") if ":" in d)
        )
        for selector in selectors.split(","):
            rules.setdefault(selector.strip(), {}).update(declarations)
    return rules


RULES = _rules(CSS.read_text())
TOKENS = {k: v for k, v in RULES[":root"].items() if k.startswith("--")}


def _value(selector: str, prop: str) -> str:
    value = RULES[selector][prop]
    while match := re.fullmatch(r"var\((--[\w-]+)\)", value):
        value = TOKENS[match[1]]
    return value


def _rgb(hex_colour: str) -> tuple[float, float, float]:
    assert re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", hex_colour), hex_colour
    if len(hex_colour) == 4:
        hex_colour = "#" + "".join(c * 2 for c in hex_colour[1:])
    return tuple(int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _luminance(hex_colour: str) -> float:
    r, g, b = (
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(hex_colour)
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_helper_matches_wcag_reference_values():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


# (label, (selector, property) of the text colour, (selector, property) of the background)
PAIRS = [
    ("page text", (":root", "color"), (":root", "background")),
    ("button text on white", ("button", "color"), ("button", "background")),
    ("primary button", ("button.primary", "color"), ("button.primary", "background")),
    (
        "primary button hover",
        ("button.primary", "color"),
        ("button.primary:not(:disabled):hover", "background"),
    ),
    ("danger button", ("button.danger", "color"), ("button", "background")),
    (
        "pressed or selected control",
        ("button[aria-pressed=true]", "color"),
        ("button[aria-pressed=true]", "background"),
    ),
    ("brand", (".brand", "color"), (".header", "background")),
    ("app name", (".app-name", "color"), (".header", "background")),
    ("active workspace tab", (".steps button.active", "color"), (".steps", "background")),
    ("workspace tab", ("button", "color"), (".steps", "background")),
    ("all projects link", (".all-projects", "color"), (".header", "background")),
    (
        "advanced menu button",
        (".advanced-menu > summary", "color"),
        (".advanced-menu > summary", "background"),
    ),
    (
        "advanced menu item",
        ("button", "color"),
        (".advanced-items button.menu-item", "background"),
    ),
    (
        "advanced menu item hover",
        ("button", "color"),
        (".advanced-items button.menu-item:not(:disabled):hover", "background"),
    ),
    ("up to date chip", (".chip-ok", "color"), (".chip-ok", "background")),
    ("out of date chip", (".chip-warn", "color"), (".chip-warn", "background")),
    ("failure chip", (".chip-bad", "color"), (".chip-bad", "background")),
    ("unknown chip", (".chip-neutral", "color"), (".chip-neutral", "background")),
    ("status bar", (".status", "color"), (".status", "background")),
    ("muted text on page", (".muted", "color"), (":root", "background")),
    ("muted text on card", (".muted", "color"), (".library-list", "background")),
    ("muted text on soft panel", (".empty", "color"), (".empty", "background")),
    ("eyebrow label", (".eyebrow", "color"), (".rail", "background")),
    ("coordinates", (".coordinates", "color"), (".evidence", "background")),
    ("warning notice", (".notification", "color"), (".notification", "background")),
    ("warning callout", (".warning", "color"), (".warning", "background")),
    ("info callout", (".info-callout", "color"), (".info-callout", "background")),
    ("badge", (".badge", "color"), (".badge", "background")),
    ("healthy badge", (".badge.healthy", "color"), (".badge.healthy", "background")),
    ("webgl failure", (".webgl-failure", "color"), (".webgl-failure", "background")),
    ("project symbol", (".project-symbol", "color"), (".project-symbol", "background")),
    ("selected candidate", ("button", "color"), (".candidate:has(:checked)", "background")),
    ("comparison header", ("button", "color"), (".comparison thead th", "background")),
]


@pytest.mark.parametrize("label,fg,bg", PAIRS, ids=[p[0] for p in PAIRS])
def test_text_pairs_meet_wcag_aa(label, fg, bg):
    text, background = _value(*fg), _value(*bg)
    ratio = contrast(text, background)
    assert ratio >= 4.5, f"{label}: {text} on {background} is {ratio:.2f}:1 (needs 4.5:1)"


# --- browser checks ----------------------------------------------------------------------------


def _built_site(runtime, server_context, query="", before_goto=None):
    """Open Studio on the synthetic parcel and build its site model (pointer set-up only)."""
    page = runtime.chromium.launch().new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(20_000)
    if before_goto:
        before_goto(page)
    page.goto(f"{server_context.origin}/{query}#session={server_context.session}")
    page.get_by_role("button", name="New project").click()
    page.get_by_text("Name this project (optional)").click()
    page.get_by_label("Project name").fill("Accessible lot")
    page.get_by_label("Home address").fill(ADDRESS)
    page.get_by_role("button", name="Find my yard").click()
    page.get_by_role("radio", name=ADDRESS, exact=False).check(timeout=60_000)
    page.get_by_role("button", name="Build site model").click()
    expect(page.get_by_role("heading", name="Site", exact=True)).to_be_visible(timeout=90_000)
    page.get_by_role("button", name="Close job status").click()
    return page


@pytest.fixture
def studio(tmp_path, monkeypatch, request):
    if not (DIST / "studio.html").exists():
        import os

        if os.environ.get("CI"):
            pytest.fail("CI must build Studio before running browser tests.")
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    with rasterio.open(tile, "r+") as raster:
        raster.write(raster.read(1) * 0 + 1000.0, 1)
    with _serve(tmp_path / "lots", monkeypatch, tile) as server, sync_playwright() as runtime:
        page = _built_site(runtime, server, getattr(request, "param", ""))
        yield page, server, tmp_path
        page.context.browser.close()


def _tab_to(page, locator, limit=80):
    """Press Tab (never click) until `locator` holds focus."""
    for _ in range(limit):
        if locator.evaluate("(el) => el === document.activeElement"):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"keyboard focus never reached {locator}")


def _assert_focus_indicator(locator):
    indicator = locator.evaluate(
        """(el) => {
          const s = getComputedStyle(el);
          return { visible: el.matches(':focus-visible'), style: s.outlineStyle,
                   width: parseFloat(s.outlineWidth), shadow: s.boxShadow };
        }"""
    )
    assert indicator["visible"], "keyboard focus must match :focus-visible"
    assert (indicator["style"] != "none" and indicator["width"] >= 2) or indicator[
        "shadow"
    ] != "none", f"no visible focus indicator: {indicator}"


def _press_on(page, locator, key="Enter"):
    _tab_to(page, locator)
    _assert_focus_indicator(locator)
    page.keyboard.press(key)


def test_keyboard_only_tabs_options_and_deliver(studio):
    page, _server, tmp_path = studio
    tabs = page.get_by_role("navigation", name="Workspaces")

    # Workspace tabs, Tab and Enter only. Compare is disabled until checks exist, so it is
    # skipped here; Deliver is covered below. Design comes last to start the option steps.
    for name in ["Site", "Design"]:
        _press_on(page, tabs.get_by_role("button", name=name, exact=True))
        expect(tabs.get_by_role("button", name=name, exact=True)).to_have_attribute(
            "aria-current", "page"
        )

    # The Advanced menu opens with Enter and its items are reachable with Tab.
    _press_on(page, page.locator(".advanced-menu > summary"))
    menu = page.locator(".advanced-menu")
    expect(menu).to_have_attribute("open", "")
    page.keyboard.press("Escape")
    expect(menu).not_to_have_attribute("open", "")
    expect(page.locator(".advanced-menu > summary")).to_be_focused()
    page.keyboard.press("Enter")
    expect(menu).to_have_attribute("open", "")
    improve = page.get_by_role("button", name="Improve terrain", exact=False)
    _press_on(page, improve)
    expect(page.get_by_role("heading", name="Improve terrain (optional)")).to_be_visible()
    _press_on(page, tabs.get_by_role("button", name="Design", exact=True))
    expect(tabs.get_by_role("button", name="Design", exact=True)).to_have_attribute(
        "aria-current", "page"
    )

    # Option switcher: create, duplicate and choose options without a pointer.
    new_option = page.get_by_role("button", name="New option")
    expect(new_option).to_have_attribute("data-next-step", "")
    _press_on(page, new_option)
    expect(page.get_by_role("button", name="Option A", exact=True)).to_be_visible()
    _press_on(page, page.get_by_role("button", name="Duplicate option"), "Space")
    copy = page.get_by_role("button", name="Option A copy", exact=True)
    expect(copy).to_be_visible()
    _press_on(page, page.get_by_role("button", name="Option A", exact=True), "Space")
    expect(page.get_by_role("button", name="Option A", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    _press_on(page, copy)
    expect(copy).to_have_attribute("aria-pressed", "true")

    # Escape cancels the drawing gesture and restores the selection hint.
    _press_on(page, page.get_by_role("button", name="Terrace", exact=True))
    drawing = page.get_by_text("Enter finishes and Escape cancels.", exact=False)
    expect(drawing).to_be_visible()
    # Typed coordinates are the keyboard alternative to clicking the plan, and open while drawing.
    expect(page.get_by_label("Corner coordinates (EPSG:2955)")).to_be_visible()
    page.keyboard.press("Escape")
    expect(drawing).to_have_count(0)
    expect(page.get_by_text("Select a feature to edit its corners and properties.")).to_be_visible()

    # Deliver controls: checkbox with Space, buttons with Enter.
    _press_on(page, tabs.get_by_role("button", name="Deliver", exact=True))
    expect(tabs.get_by_role("button", name="Deliver", exact=True)).to_have_attribute(
        "aria-current", "page"
    )
    acknowledge = page.get_by_label(
        "I understand this is a preliminary concept with unresolved checks and stated limitations."
    )
    _press_on(page, acknowledge, "Space")
    expect(acknowledge).to_be_checked()
    contractor = page.get_by_label("Contractor")
    _tab_to(page, contractor)
    page.keyboard.type("Keyboard contractor")
    _press_on(page, page.get_by_role("button", name="Create client pack"))
    preview = page.get_by_role("button", name="Preview delivery", exact=True)
    expect(preview).to_be_visible(timeout=120_000)
    _press_on(page, preview)
    expect(page.get_by_title("Client delivery preview")).to_be_visible()

    # Client controls are at least 44 px tall and wide at phone width.
    (lot,) = (tmp_path / "lots").iterdir()
    (delivery,) = (lot / ".studio" / "deliveries").iterdir()
    mobile = page.context.browser.new_page(
        viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True
    )
    mobile.goto((delivery / "index.html").as_uri())
    mobile.wait_for_function("window.__slopepack?.ready")
    small = mobile.evaluate(
        """(min) => [...document.querySelectorAll('button, a[href], input, select, summary')]
          .filter(el => el.getClientRects().length)
          .map(el => { const r = (el.closest('label') ?? el).getBoundingClientRect();
            return { name: el.getAttribute('aria-label') || el.textContent.trim().slice(0, 40),
                     w: Math.round(r.width), h: Math.round(r.height) }; })
          .filter(c => c.h < min || c.w < min)""",
        MIN_CLIENT_CONTROL_PX,
    )
    assert small == [], f"client controls under {MIN_CLIENT_CONTROL_PX} px: {small}"


def test_no_horizontal_scroll_at_1024_and_one_next_step(studio):
    page, _server, _tmp = studio
    page.set_viewport_size({"width": 1024, "height": 768})
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.locator(".advanced-menu > summary").click()
    expect(page.locator(".advanced-items")).to_be_visible()
    box = page.locator(".advanced-items").bounding_box()
    assert box is not None and box["x"] >= 0 and box["x"] + box["width"] <= 1024
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(page.locator("[data-next-step]")).to_have_count(1)
    expect(page.locator("[data-next-step]")).to_have_text("Start a design")


@pytest.mark.parametrize("studio", ["?renderer=webgl"], indirect=True)
def test_webgl_context_loss_shows_text_fallback_and_recovers(studio):
    page, _server, _tmp = studio
    canvas = page.locator("canvas.three-map[data-frames]")  # the renderer exists and has drawn
    expect(canvas).to_be_visible()
    page.evaluate(
        """() => {
          const gl = document.querySelector('canvas.three-map').getContext('webgl2')
            ?? document.querySelector('canvas.three-map').getContext('webgl');
          window.__lose = gl.getExtension('WEBGL_lose_context');
          window.__lose.loseContext();
        }"""
    )
    failure = page.locator(".webgl-failure")
    expect(failure).to_have_text("3D context was lost. Switch to Plan while it recovers.")
    expect(failure).to_have_attribute("role", "alert")
    page.evaluate("window.__lose.restoreContext()")
    expect(failure).to_have_count(0)
    page.get_by_role("button", name="Plan", exact=True).click()
    expect(page.locator(".plan-map")).to_be_visible()


@pytest.mark.parametrize("studio", ["?renderer=webgl", ""], indirect=True, ids=["webgl", "auto"])
def test_scene_renders_through_the_adapter_on_each_backend(studio, request):
    page, _server, _tmp = studio
    canvas = page.locator("canvas.three-map[data-backend]")
    expect(canvas).to_be_visible()
    expect(canvas).to_have_attribute(
        "data-frames", re.compile(r"^[1-9][0-9]*$")
    )  # a frame was drawn
    backend = canvas.get_attribute("data-backend")
    assert canvas.get_attribute("data-tier") in {"low", "medium", "high"}
    assert float(canvas.get_attribute("data-dpr")) >= 1.0
    if request.node.callspec.id == "webgl":
        assert backend == "webgl2"
    else:
        assert backend in {"webgpu", "webgl2"}


def test_height_exaggeration_defaults_to_true_scale_and_is_tagged_when_on(studio):
    page, _server, _tmp = studio
    canvas = page.locator("canvas.three-map[data-frames]")
    expect(canvas).to_have_attribute("data-exaggeration", "1")
    expect(page.locator(".heights-tag")).to_be_hidden()
    frames = int(canvas.get_attribute("data-frames"))
    page.get_by_label("Make slopes easier to see").select_option("1.5")
    expect(canvas).to_have_attribute("data-exaggeration", "1.5")
    expect(page.locator(".heights-tag")).to_have_text("heights × 1.5")
    expect(canvas).not_to_have_attribute("data-frames", str(frames))  # the new scale was drawn
    page.get_by_label("Make slopes easier to see").select_option("1")
    expect(page.locator(".heights-tag")).to_be_hidden()
