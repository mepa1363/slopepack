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
    make_plane_lot(lot, a=-0.3, b=0.05, cxy=0.004)  # the cross term makes bilinear != planar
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
    assert page.locator("nav button:visible").count() == 4


def test_explore_level_deck_on_unchanged_slope(browser, lot) -> None:
    make_plane_lot(lot, a=0, b=-0.25)
    derive(lot)
    layout = {
        "source": "Synthetic design fixture",
        "date": "2026-11-27",
        "deck_start": [0, 2],
        "direction": [0, 1],
        "width_m": 4,
        "extended_depth_m": 8,
        "hybrid_depth_m": 4,
        "planting": [-8, 6, -3, 16],
        "play": [-2.1, 12.1, -1.9, 16],
        "route": [[-3, 4], [-2.5, 8], [-2, 13]],
    }
    (lot.root / "exploration.json").write_text(json.dumps(layout))
    package(lot, viewer_html=DIST, no_pdf=True)
    page = browser.new_page(viewport={"width": 375, "height": 820})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto((lot.pack / "index.html").as_uri())
    page.get_by_role("tab", name="Explore").click()
    page.get_by_role("button", name="Brief", exact=True).click()
    page.get_by_role("textbox", name="What would you like to do here?").fill(
        "See play from the house."
    )
    baseline = page.evaluate("window.__slopepack.elevationAt(0, 10)")
    page.get_by_text("Extended deck", exact=True).click()
    page.get_by_text("Section", exact=True).last.click()
    assert "2.0 m" in page.locator("#explore-reading").inner_text()
    slider = page.get_by_role("slider", name="Deck depth")
    for _ in range(8):
        slider.press("ArrowLeft")
    assert "1.0 m" in page.locator("#explore-reading").inner_text()
    page.get_by_role("radio", name="Short deck + garden").click()
    assert slider.get_attribute("max") == "4"
    page.get_by_role("radio", name="Extended deck").click()
    assert "1.0 m" in page.locator("#explore-reading").inner_text()
    page.get_by_role("button", name="Review idea").click()
    page.get_by_role("textbox", name="Notes").fill("Keep room to play.")
    page.get_by_role("button", name="Save idea").click()
    page.reload()
    page.get_by_role("tab", name="Explore").click()
    page.get_by_role("button", name="Open saved idea").click()
    assert "1.0 m" in page.locator("#explore-reading").inner_text()
    page.get_by_role("button", name="Brief", exact=True).click()
    assert page.get_by_role("textbox", name="What would you like to do here?").input_value() == (
        "See play from the house."
    )
    page.get_by_text("Today", exact=True).click()
    assert page.evaluate("window.__slopepack.elevationAt(0, 10)") == baseline
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.set_viewport_size({"width": 950, "height": 700})
    page.get_by_role("radio", name="Plan").click()
    page.wait_for_function("document.querySelector('#gl').clientWidth > 500")
    ground_colors = _exploration_pixels(page)
    page.get_by_role("radio", name="Garden slope").click()
    patch_colors = _exploration_pixels(page)
    assert patch_colors[0] != ground_colors[0]
    assert patch_colors[1] == ground_colors[1]
    assert errors == []
    page.close()

    html = (lot.pack / "index.html").read_bytes()
    layout["hybrid_depth_m"] = 8
    layout["play"] = [-2, 9, 3, 16]
    (lot.root / "exploration.json").write_text(json.dumps(layout))
    with pytest.raises(ValueError, match="hybrid deck intersects"):
        package(lot, viewer_html=DIST, no_pdf=True)
    assert (lot.pack / "index.html").read_bytes() == html


def _exploration_pixels(page):
    """Read the actual rendered terrain at the centre and just outside the subcell patch."""
    return page.evaluate("""() => {
        const api = window.__slopepack;
        const canvas = document.querySelector('#gl');
        const gl = canvas.getContext('webgl2');
        const rect = canvas.getBoundingClientRect();
        api.benchmark(1);
        return [-2, -1.75].map(e => {
            const point = api.screenOf(e, 15);
            const px = new Uint8Array(4);
            const x = Math.floor((point.x - rect.left) * canvas.width / rect.width);
            const row = Math.floor((point.y - rect.top) * canvas.height / rect.height);
            const y = canvas.height - 1 - row;
            gl.readPixels(x, y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
            return Array.from(px);
        });
    }""")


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


def test_first_render_time_and_frame_cost_are_reported(page_and_lot, browser) -> None:
    page, lot, _ = page_and_lot
    first = page.evaluate("window.__slopepack.firstRenderMs")
    assert first is not None  # `ready` is only set after a frame was drawn
    frame = page.evaluate("window.__slopepack.benchmark(60)")
    # Software GL on a tiny synthetic lot: this is a smoke test, not the 60/30 fps target in
    # SPEC section 8, which must be checked by hand on lot-001 on a laptop and a phone.
    print(f"first render {first:.0f} ms, {frame:.2f} ms per frame (software GL, pixel read-back)")
    assert first <= 3000
    p2 = browser.new_page()
    cdp = p2.context.new_cdp_session(p2)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})  # roughly a recent phone
    p2.goto((lot.pack / "index.html").as_uri())
    p2.wait_for_function("window.__slopepack && window.__slopepack.ready")
    slow = p2.evaluate("window.__slopepack.firstRenderMs")
    print(f"first render with 4x CPU throttle {slow:.0f} ms")
    assert slow <= 5000
    p2.close()


def test_pack_file_size_is_within_budget(page_and_lot) -> None:
    _, lot, _ = page_and_lot
    assert (lot.pack / "index.html").stat().st_size < 2_000_000


def _expected(lot, x: float, y: float) -> float:
    pack = json.loads((lot.pack / "pack.json").read_text())
    with rasterio.open(lot.work / "dem.tif") as d:
        z, t = d.read(1).astype("float64"), d.transform
        z[z == d.nodata] = float("nan")
    return sample_bilinear(z, t, pack["origin"]["e"] + x, pack["origin"]["n"] + y)


@pytest.mark.parametrize("tab", ["plan", "3d"])
def test_clicking_the_screen_hits_the_right_place(page_and_lot, tab: str) -> None:
    """Project a known local point to the screen, click it, and compare with the Python value.
    A north/south flip in the mesh or a wrong camera orientation would show up here."""
    page, lot, _ = page_and_lot
    page.evaluate(f'window.__slopepack.setTab("{tab}")')
    page.wait_for_timeout(300)
    for x, y in [(-10.0, -14.0), (-10.0, 14.0), (10.0, -14.0), (9.0, 15.0)]:  # open ground, N and S
        pos = page.evaluate("([x, y]) => window.__slopepack.screenOf(x, y)", [x, y])
        page.mouse.click(pos["x"], pos["y"])
        text = page.evaluate("window.__slopepack.probeText()")
        shown = float(text.split(" \u00b1")[0])
        # one screen pixel is a few centimetres to decimetres on the ground; the plane tilts 0.3
        assert shown == pytest.approx(_expected(lot, x, y), abs=0.6), (tab, x, y, text)
    south = page.evaluate("window.__slopepack.screenOf(0, -14)")
    north = page.evaluate("window.__slopepack.screenOf(0, 14)")
    if tab == "plan":
        assert north["y"] < south["y"]  # north is up on screen


def test_layer_toggle_hides_the_layer(page_and_lot) -> None:
    page, _, _ = page_and_lot
    assert page.evaluate('window.__slopepack.layerVisible("contours")')
    page.uncheck("#layer-contours")
    assert not page.evaluate('window.__slopepack.layerVisible("contours")')


def test_section_reports_height_change_with_uncertainty(page_and_lot) -> None:
    page, _, _ = page_and_lot
    page.click('nav button[data-tab="section"]')
    box = page.locator("#secmap").bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.35, box["y"] + box["height"] * 0.5)
    page.mouse.click(box["x"] + box["width"] * 0.65, box["y"] + box["height"] * 0.5)
    text = page.inner_text("#sectext")
    assert "Change in height" in text and "\u00b1" in text


def test_section_line_off_the_data_gives_no_height_change(page_and_lot) -> None:
    page, _, _ = page_and_lot
    page.click('nav button[data-tab="section"]')
    box = page.locator("#secmap").bounding_box()
    page.mouse.click(box["x"] + 2, box["y"] + 2)  # the map's corner is outside the clip
    page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
    text = page.inner_text("#sectext")
    assert "off the surveyed area" in text and "Change in height" not in text


def _expected_north_angle_default_view() -> float:
    """North on screen for the default 3D camera (south-west of the lot, looking north-east),
    from the camera's right and up vectors; independent of the viewer's projection code."""
    import numpy as np

    direction = np.array([-0.7, 0.9, 1.1])
    forward = -direction / np.linalg.norm(direction)
    right = np.cross(forward, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    north = np.array([0.0, 0.0, -1.0])  # three.js z is south, so north is -z
    return math.degrees(math.atan2(north @ right, north @ up))


def test_north_arrow_in_plan_points_up(page_and_lot) -> None:
    page, _, _ = page_and_lot
    page.evaluate('window.__slopepack.setTab("plan")')
    page.wait_for_timeout(300)
    assert abs(page.evaluate("window.__slopepack.northAngleDeg()")) < 0.5
    assert page.is_visible("#north")


def test_north_arrow_in_3d_matches_the_camera_and_follows_rotation(page_and_lot) -> None:
    page, _, _ = page_and_lot
    page.wait_for_timeout(300)
    got = page.evaluate("window.__slopepack.northAngleDeg()")
    assert got == pytest.approx(_expected_north_angle_default_view(), abs=3.0)
    assert got < -10  # camera is south-west: north points up and to the left
    shown = page.get_attribute("#needle", "transform")
    assert shown.startswith("rotate(") and float(shown[7:-1]) == pytest.approx(got, abs=0.2)
    box = page.locator("#gl").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + 120, cy, steps=6)  # orbit about 60 degrees around the lot
    page.mouse.up()
    page.wait_for_timeout(300)
    after = page.evaluate("window.__slopepack.northAngleDeg()")
    assert abs(after - got) > 15
    shown2 = page.get_attribute("#needle", "transform")
    assert float(shown2[7:-1]) == pytest.approx(after, abs=0.2)


def test_north_arrow_is_hidden_on_the_non_map_tabs(page_and_lot) -> None:
    page, _, _ = page_and_lot
    page.click('nav button[data-tab="data"]')
    assert not page.is_visible("#north")
    page.click('nav button[data-tab="3d"]')
    assert page.is_visible("#north")


@pytest.fixture
def options_page(browser, lot):
    from shapely.geometry import LineString, box
    from tests.synthetic import feature, write_options

    from slopepack.steps.check import check

    make_plane_lot(lot, a=0.1, b=0.0)
    low = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="lawn"
    )
    high = feature(
        box(705_012, 5_659_022, 705_022, 5_659_030), option="A", level_m=1002.0, surface="patio"
    )
    wall = feature(
        LineString([(705_012, 5_659_022), (705_012, 5_659_030)]), option="A", type="block"
    )
    keep = feature(box(705_004, 5_659_024, 705_006, 5_659_026), kind="tree")
    write_options(lot.root / "options.gpkg", terraces=[low, high], walls=[wall], keep=[keep])
    derive(lot)
    check(lot)
    package(lot, viewer_html=DIST)
    page = browser.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto((lot.pack / "index.html").as_uri())
    page.wait_for_function("window.__slopepack && window.__slopepack.ready")
    yield page, lot, errors
    page.close()


def test_option_switcher_has_existing_plus_each_option(options_page) -> None:
    page, _, errors = options_page
    assert page.locator("#switch button").all_inner_texts() == ["Existing", "Option A"]
    assert errors == []
    assert page.locator('nav button[data-tab="options"]').is_visible()


def test_design_height_matches_the_python_rule_within_a_millimetre(options_page) -> None:
    from types import SimpleNamespace

    from slopepack.design import design_height_at
    from slopepack.options import load_options

    page, lot, _ = options_page
    pack = json.loads((lot.pack / "pack.json").read_text())
    e, n = pack["origin"]["e"], pack["origin"]["n"]
    opts = load_options(lot.root / "options.gpkg")
    terraces = [t for t in opts.terraces if t.option == "A"]
    keep = opts.keep[0].geometry if opts.keep else None
    with rasterio.open(lot.work / "dem.tif") as d:
        z = d.read(1).astype("float64")
        z[z == d.nodata] = float("nan")
        surface = SimpleNamespace(z=z, transform=d.transform)
    page.evaluate("window.__slopepack.setOption('A')")
    pts = [(705_000 + 1.1 * i + 0.37, 5_659_018 + 0.65 * i + 0.11) for i in range(20)]
    pts += [  # exactly on shared and outer edges, and on the keep edge
        (705_012.0, 5_659_026.0),
        (705_012.0, 5_659_022.0),
        (705_002.0, 5_659_026.0),
        (705_022.0, 5_659_030.0),
        (705_004.0, 5_659_025.0),
        (705_005.0, 5_659_025.0),
    ]
    for ex, ny in pts:
        want = design_height_at(surface, terraces, keep, ex, ny)
        got = page.evaluate("([x, y]) => window.__slopepack.designHeightAt(x, y)", [ex - e, ny - n])
        assert got == pytest.approx(want, abs=1e-3), (ex, ny)
    page.evaluate("window.__slopepack.setOption(null)")
    got = page.evaluate(
        "([x, y]) => window.__slopepack.designHeightAt(x, y)", [705_008 - e, 5_659_026 - n]
    )
    assert got == pytest.approx(1000.8, abs=1e-3)


def test_probe_reports_cut_with_uncertainty_and_clears_on_existing(options_page) -> None:
    page, lot, _ = options_page
    pack = json.loads((lot.pack / "pack.json").read_text())
    e, n = pack["origin"]["e"], pack["origin"]["n"]
    # the plane is 1000.8 at x = 705008; the low terrace is 1000.7: a 0.10 m cut, below 2 sigma
    page.evaluate("window.__slopepack.setOption('A')")
    page.evaluate("([x, y]) => window.__slopepack.probe(x, y)", [705_008 - e, 5_659_027 - n])
    text = page.locator("#probe").inner_text()
    assert "option A" in text and "design 1000.70" in text
    assert "cannot tell" in text or "cut" in text and "\u00b1" in text
    page.evaluate("window.__slopepack.setOption(null)")
    assert "option A" not in page.locator("#probe").inner_text()


def test_options_table_shows_the_checks_json_values(options_page) -> None:
    page, lot, _ = options_page
    checks = json.loads((lot.work / "checks.json").read_text())
    (opt,) = checks["options"]
    page.evaluate("window.__slopepack.setTab('options')")
    text = page.evaluate("window.__slopepack.optionsTableText()")
    assert f"{opt['cut_m3']['value']:.2f}" in text and f"{opt['fill_m3']['value']:.2f}" in text
    assert "Option A" in text and "Not checked" in text
    wall = opt["walls"][0]
    assert wall["id"] in text
    assert page.locator("#opts .badge").count() >= 2  # a permit badge and a drainage badge
    want = {True: "permit review required", False: "below permit screen", None: "permit unknown"}[
        wall["permit"]
    ]
    assert want in text


def test_switching_option_toggles_the_scene_and_the_readout(options_page) -> None:
    page, _, _ = options_page
    page.locator('#switch button[data-option="A"]').click()
    assert page.locator('#switch button[data-option="A"]').get_attribute("aria-pressed") == "true"
    page.locator('#switch button[data-option=""]').click()
    assert page.locator('#switch button[data-option=""]').get_attribute("aria-pressed") == "true"


def test_manual_alignment_exact_seed_and_high_residual_refusal(browser, lot, tmp_path) -> None:
    import hashlib

    import numpy as np
    from typer.testing import CliRunner

    from slopepack import gdalcli
    from slopepack.cli import app
    from slopepack.scan_fit import ManualSeed
    from slopepack.steps.fuse import fuse

    pytest.importorskip("open3d")
    make_plane_lot(lot, a=0, b=0)
    derive(lot)
    high = next(
        f
        for f in gdalcli.read_layer(lot.work / "terrain.gpkg", "spots")
        if f["properties"]["kind"] == "high"
    )
    high_e, high_n = high["geometry"]["coordinates"]
    west, south = 705000, 5659000
    scan = tmp_path / "scan.xyz"
    scan.write_text(f"0 0 0\n0 0 30\n40 0 0\n40 0.4 30\n{high_n - south} 0.24 {high_e - west}\n")
    metadata = tmp_path / "scan.json"
    metadata.write_text(
        json.dumps(
            {
                "units": "m",
                "gravity_aligned": True,
                "up_axis": "Y",
                "ground_only": True,
                "source": "synthetic scan",
                "acquired": "2026-11-27",
                "sigma_h_m": 0.03,
                "sigma_v_m": 0.03,
            }
        )
    )
    result = CliRunner().invoke(
        app,
        [
            "package",
            "--lot",
            str(lot.root),
            "--viewer",
            str(DIST),
            "--no-pdf",
            "--alignment-scan",
            str(scan),
            "--alignment-metadata",
            str(metadata),
        ],
    )
    assert result.exit_code == 0, result.output or repr(result.exception)
    assert sum(f.stat().st_size for f in lot.pack.rglob("*") if f.is_file()) < 15_000_000

    page = browser.new_page()
    try:
        page.goto((lot.pack / "index.html").as_uri())
        page.wait_for_function("window.__slopepack && window.__slopepack.ready")
        page.get_by_role("tab", name="Alignment").click()

        def click(pane, point):
            position = page.evaluate(
                "([pane,p]) => window.__slopepack.alignmentScreenOf(pane, p)", [pane, point]
            )
            page.mouse.click(position["x"], position["y"])

        apply = page.get_by_role("button", name="Apply alignment")
        download = page.get_by_role("button", name="Download seed")
        assert apply.is_disabled() and download.is_disabled()
        for source, target in [
            ([0, 0, 0], [-15, -20, 0]),
            ([0, -30, 0], [15, -20, 0]),
            ([40, 0, 0], [-15, 20, 0]),
        ]:
            click("scan", source)
            click("map", target)
        assert "RMSE 0.00 m" in page.locator("#alignment-status").inner_text()
        assert page.locator("#alignment-pairs tbody tr").count() == 3
        apply.click()
        with page.expect_download() as event:
            download.click()
        seed_path = Path(event.value.path())
        seed = ManualSeed.model_validate_json(seed_path.read_text())
        assert seed.crs == "EPSG:2955" and seed.vertical_datum == "CGVD2013"
        assert seed.version == 2 and seed.input_up_axis == "Y"
        assert seed.scan_sha256 == hashlib.sha256(scan.read_bytes()).hexdigest()
        assert (seed.parameters.x, seed.parameters.y, seed.parameters.z) == pytest.approx(
            (705000, 5659000, 1000), abs=1e-9
        )
        assert seed.parameters.heading_deg == pytest.approx(90, abs=1e-9)
        found = seed.parameters.forward(np.array([[0, 0, 0], [0, -30, 0], [40, 0, 0]]))
        exact = np.array(
            [[705000, 5659000, 1000], [705030, 5659000, 1000], [705000, 5659040, 1000]]
        )
        assert np.allclose(found, exact, rtol=0, atol=1e-9)

        click("scan", [40, -30, 0.4])
        click("map", [15, 20, 0])
        status = page.locator("#alignment-status").inner_text()
        assert "RMSE 0.17 m" in status and "0.10 m" in status
        assert apply.is_disabled() and download.is_disabled()
        assert [
            r.inner_text() for r in page.locator("#alignment-pairs tbody tr td:last-child").all()
        ] == [
            "0.10 m",
            "0.10 m",
            "0.10 m",
            "0.30 m",
        ]
        page.get_by_role("button", name="Undo last pair").click()
        assert apply.is_enabled() and download.is_disabled()

        click("scan", [high_n - south, west - high_e, 0.24])
        click("map", [high_e - 705015, high_n - 5659020, 0])
        assert "RMSE > 0.10 m" in page.locator("#alignment-status").inner_text()
        assert apply.is_disabled() and download.is_disabled()

        wrong = tmp_path / "wrong-axis.json"
        wrong.write_text(json.dumps(json.loads(metadata.read_text()) | {"up_axis": "Z"}))
        with pytest.raises(ValueError, match="input up-axis"):
            fuse(lot, scan, wrong, initial=seed_path)
    finally:
        page.close()


def test_offline_scan_placement_is_a_visual_transform(page_and_lot, tmp_path) -> None:
    from slopepack.steps.package import write_scan_workspace

    page, lot, errors = page_and_lot
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.context.set_offline(True)
    out = tmp_path / "scan.html"
    original_pack = (lot.pack / "pack.json").read_bytes()
    write_scan_workspace(lot.pack, DIST, out)
    page.goto(out.as_uri())
    page.wait_for_function("window.__slopepack?.ready")
    assert page.get_by_role("tab", name="Place scan").get_attribute("aria-selected") == "true"
    base = page.evaluate("window.__slopepack.elevationAt(0, 0)")
    origin = page.evaluate("window.__slopepack.origin")
    file_input = page.get_by_label("Local PLY file")
    file_input.set_input_files(
        {
            "name": "asymmetric.ply",
            "mimeType": "application/octet-stream",
            "buffer": (
                b"ply\nformat ascii 1.0\nelement vertex 4\nproperty float x\nproperty float y\n"
                b"property float z\nend_header\n0 0 0\n1 0 0\n0 2 0\n0 0 3\n"
            ),
        }
    )
    sync_api.expect(page.locator("[data-placement-status]")).to_contain_text("4 points")
    east = page.get_by_label("Easting (m)", exact=True)
    north = page.get_by_label("Northing (m)", exact=True)
    height = page.get_by_label("Elevation (m)", exact=True)
    status = page.locator("[data-comparison-status]")
    east.fill("705005")
    east.press("Tab")
    north.fill("5659030")
    north.press("Tab")
    height.fill(str(origin["h"] + 100))
    height.press("Tab")
    sync_api.expect(status).to_have_text("0 near · 4 above · 0 below · 0 unclassified")
    height.fill(str(origin["h"] - 100))
    height.press("Tab")
    sync_api.expect(status).to_have_text("0 near · 0 above · 4 below · 0 unclassified")
    tolerance = page.get_by_label("Near-terrain tolerance (m)")
    tolerance.fill("10")
    tolerance.press("Tab")
    sample = page.evaluate(
        "window.__slopepack.elevationAt(705005 - window.__slopepack.origin.e, "
        "5659030 - window.__slopepack.origin.n)"
    )
    height.fill(str(sample))
    height.press("Tab")
    page.get_by_label("Show only near-terrain points").check()
    sync_api.expect(status).to_have_text("4 near · 0 above · 0 below · 0 unclassified")
    east.fill(str(origin["e"] + 500))
    east.press("Tab")
    sync_api.expect(status).to_have_text("0 near · 0 above · 0 below · 4 unclassified")
    page.get_by_role("button", name="Reset", exact=True).click()
    for label, value in [
        ("Easting (m)", origin["e"] + 3),
        ("Northing (m)", origin["n"] - 2),
        ("Elevation (m)", origin["h"] + 1),
        ("Heading (°)", 90),
        ("East-axis tilt (°)", 30),
        ("North-axis tilt (°)", 15),
        ("Uniform scale", 1.5),
    ]:
        field = page.get_by_role("spinbutton", name=label, exact=True)
        field.fill(str(value))
        field.press("Tab")
    page.get_by_role("button", name="Plan view", exact=True).click()
    sync_api.expect(page.get_by_role("button", name="Plan view")).to_have_attribute(
        "aria-pressed", "true"
    )
    with page.expect_download() as saved:
        page.get_by_role("button", name="Save placement").click()
    draft = json.loads(saved.value.path().read_text())
    assert draft["kind"] == "visual_scan_placement"
    assert draft["uniform_scale"] == 1.5
    assert draft["pivot"] == {
        "easting": origin["e"] + 3,
        "northing": origin["n"] - 2,
        "elevation": origin["h"] + 1,
    }
    assert draft["source_pivot"] == [0.5, 1, 0]
    assert draft["quaternion_three_east_up_south"] == pytest.approx(
        [0.27059805, -0.65328148, 0.09229596, 0.70105738], abs=1e-6
    )
    page.get_by_role("button", name="Reset", exact=True).click()
    sync_api.expect(page.get_by_label("Uniform scale")).to_have_value("1")
    page.locator("[data-draft]").set_input_files(saved.value.path())
    sync_api.expect(page.locator("[data-placement-status]")).to_contain_text("Restored placement")
    sync_api.expect(page.get_by_label("Uniform scale")).to_have_value("1.5")
    file_input.set_input_files(
        {"name": "broken.ply", "mimeType": "application/octet-stream", "buffer": b"broken"}
    )
    sync_api.expect(page.locator("[data-placement-status]")).to_contain_text("must contain")
    sync_api.expect(page.get_by_role("button", name="Save placement")).to_be_disabled()
    assert page.evaluate("window.__slopepack.elevationAt(0, 0)") == base
    assert (lot.pack / "pack.json").read_bytes() == original_pack
    assert not any(url.startswith(("http://", "https://")) for url in requests)
    assert errors == []
