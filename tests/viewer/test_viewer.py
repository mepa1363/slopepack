"""Browser tests of the built viewer on a synthetic lot. Needs `npm run build` in viewer/."""

import json
import math
import os
from pathlib import Path

import pytest
import rasterio
from tests.conftest import make_plane_lot

from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.terrain import sample_bilinear

pytestmark = pytest.mark.viewer
DIST = Path(__file__).resolve().parents[2] / "viewer" / "dist" / "index.html"

if not DIST.exists():
    if os.environ.get("CI"):
        raise RuntimeError("CI must build the viewer before running the viewer tests")
    pytest.skip(
        "viewer/dist/index.html not built (cd viewer && npm run build)", allow_module_level=True
    )

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page_and_lot(browser, lot):
    make_plane_lot(lot, a=-0.3, b=0.05)
    derive(lot)
    package(lot, viewer_html=DIST)
    page = browser.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto((lot.pack / "index.html").as_uri())  # file://: the pack must be self-contained
    page.wait_for_function("window.__slopepack && window.__slopepack.ready")
    yield page, lot, errors
    page.close()


def test_opens_from_file_with_no_errors(page_and_lot) -> None:
    page, _, errors = page_and_lot
    assert errors == []
    assert page.locator("nav button").count() == 4


def test_elevation_matches_python_bilinear_within_a_millimetre(page_and_lot) -> None:
    page, lot, _ = page_and_lot
    pack = json.loads((lot.pack / "pack.json").read_text())
    e, n = pack["origin"]["e"], pack["origin"]["n"]
    with rasterio.open(lot.work / "dem.tif") as d:
        z, t = d.read(1).astype("float64"), d.transform
        z[z == d.nodata] = float("nan")
    for x, y in [(-10.3, -12.7), (0.4, 3.1), (9.25, 14.5), (-14.6, 17.8)]:
        want = sample_bilinear(z, t, e + x, n + y)
        got = page.evaluate("([x, y]) => window.__slopepack.elevationAt(x, y)", [x, y])
        assert got == pytest.approx(want, abs=1e-3)
    assert math.isnan(page.evaluate("window.__slopepack.elevationAt(500, 500)"))


def test_click_shows_height_with_sigma_status_and_source(page_and_lot) -> None:
    page, _, _ = page_and_lot
    assert page.evaluate("window.__slopepack.click(-12, -15)")  # open ground: measured
    text = page.evaluate("window.__slopepack.probeText()")
    assert "± 0.2 m" in text and "CGVD2013" in text and "measured" in text
    assert "HRDEM" in text and "2020-10-08" in text
    assert page.evaluate("window.__slopepack.click(-0.0, 0.0)")  # the house: inferred
    assert "inferred" in page.evaluate("window.__slopepack.probeText()")
    assert "± 0.5 m" in page.evaluate("window.__slopepack.probeText()")


def test_click_outside_the_data_reports_nothing(page_and_lot) -> None:
    page, _, _ = page_and_lot
    assert page.evaluate("window.__slopepack.click(400, 400)") is False


def test_tabs_and_layer_toggles(page_and_lot) -> None:
    page, _, _ = page_and_lot
    for tab in ("plan", "section", "data", "3d"):
        page.click(f'nav button[data-tab="{tab}"]')
    page.click('nav button[data-tab="data"]')
    assert "Where every number comes from" in page.inner_text("#data")
    assert "HRDEM" in page.inner_text("#data")
    page.click('nav button[data-tab="3d"]')
    page.uncheck("#layer-contours")
    assert not page.is_checked("#layer-contours")


def test_section_profile_is_drawn_after_two_clicks(page_and_lot) -> None:
    page, _, errors = page_and_lot
    page.click('nav button[data-tab="section"]')
    box = page.locator("#secmap").bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.5)
    page.mouse.click(box["x"] + box["width"] * 0.7, box["y"] + box["height"] * 0.5)
    assert "Length" in page.inner_text("#sectext")
    assert errors == []


def test_first_render_and_frame_time(page_and_lot, browser) -> None:
    page, lot, _ = page_and_lot
    first = page.evaluate("window.__slopepack.firstRenderMs")
    frame = page.evaluate("window.__slopepack.benchmark(60)")
    print(f"first render {first:.0f} ms, {frame:.2f} ms per frame (software GL)")
    assert first <= 2000
    assert frame < 100
    # 4x CPU throttle approximates a recent phone
    cdp = page.context.new_cdp_session(page)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    p2 = browser.new_page()
    cdp2 = p2.context.new_cdp_session(p2)
    cdp2.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    p2.goto((lot.pack / "index.html").as_uri())
    p2.wait_for_function("window.__slopepack && window.__slopepack.ready")
    slow = p2.evaluate("window.__slopepack.firstRenderMs")
    print(f"first render with 4x throttle {slow:.0f} ms")
    assert slow <= 3000
    p2.close()


def test_pack_file_size_is_within_budget(page_and_lot) -> None:
    _, lot, _ = page_and_lot
    assert (lot.pack / "index.html").stat().st_size < 2_000_000
