"""Browser-driven Studio journey against a synthetic Calgary parcel and flat DEM."""

import hashlib
import json
import os
import re
import threading
from contextlib import contextmanager
from math import sqrt
from pathlib import Path
from time import monotonic

import ezdxf
import httpx
import pytest
import rasterio
from playwright.sync_api import expect, sync_playwright
from shapely.geometry import MultiPolygon, Point, box, mapping, shape
from tests.conftest import make_ramp_cog
from tests.test_dem_step import _client as dem_client
from tests.test_dem_step import _payload
from tests.test_resolve import _client as city_client

from slopepack import gdalcli
from slopepack.geodesy import reproject_geometry
from slopepack.studio import engine
from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer
ADDRESS = "123 SYNTHETIC AVENUE SW"
EVIDENCE = os.environ.get("STUDIO_EVIDENCE_DIR")
ACK = "I understand this is a preliminary concept with unresolved checks and stated limitations."
COORDS = "Corner coordinates (EPSG:2955)"


def _shot(page, name: str) -> None:
    if EVIDENCE:
        Path(EVIDENCE).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(EVIDENCE) / f"{name}.png"), animations="disabled")


@contextmanager
def _serve(root, monkeypatch, tile, scenarios=None):
    scenarios = scenarios if scenarios is not None else {}

    def geographic(g):
        return mapping(reproject_geometry(g, "EPSG:2955", "EPSG:4617"))

    p = {
        "multipolygon": geographic(
            MultiPolygon([box(705000.25, 5659000.25, 705030.25, 5659040.25)])
        ),
        "roll_number": "000000001",
        "address": ADDRESS,
        "cpid": "100000001",
    }
    roof = {"multipolygon": geographic(MultiPolygon([box(705010, 5659010, 705020.1, 5659020.1)]))}
    point = geographic(Point(705015, 5659020))
    lon, lat = point["coordinates"]
    address = {"address": ADDRESS, "longitude": str(lon), "latitude": str(lat), "point": point}
    city = city_client(parcels=[p], addresses=[address], buildings=[roof])
    actual_addresses = city.address_points

    def addresses(query):
        if scenarios.get("network_error"):
            raise httpx.ConnectError("fixture upstream unavailable")
        return actual_addresses(query) if query.upper() == ADDRESS else []

    city.address_points = addresses
    original_parcels = city.parcels_at
    city.parcels_at = lambda e, n: (
        [p, {**p, "roll_number": "000000002", "cpid": "100000002"}]
        if scenarios.get("ambiguous")
        else original_parcels(e, n)
    )
    hrdem = dem_client(_payload(str(tile)))
    original_search = hrdem.search
    hrdem.search = lambda bounds: [] if scenarios.get("unavailable") else original_search(bounds)
    monkeypatch.setattr(engine, "get_secret", lambda _name: None)
    monkeypatch.setattr(engine, "CalgaryClient", lambda _http: city)
    monkeypatch.setattr(engine, "HrdemClient", lambda _http: hrdem)
    with make_server(root) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def _tab(page, name):
    page.get_by_role("navigation", name="Workspaces").get_by_role(
        "button", name=name, exact=True
    ).click()


def _advanced(page, label):
    """Open the header's Advanced menu and choose an item."""
    page.locator(".advanced-menu > summary").click()
    page.get_by_role("button", name=label).click()


def _open(page, summary):
    """Open the collapsed <details> section whose summary starts with `summary`."""
    section = page.locator("details", has=page.locator("summary", has_text=summary)).last
    if section.get_attribute("open") is None:
        section.locator("summary").first.click()
    return section


def _coords(page):
    """The corner-coordinate entry is the keyboard alternative to pointer drawing."""
    return _open(page, COORDS)


def _sources(page):
    return _open(page, "Where these numbers come from")


def _next_step(page):
    """The single primary next action; exactly one element carries data-next-step."""
    step = page.locator("[data-next-step]")
    expect(step).to_have_count(1)
    return step


def _click_projected(page, x, y):
    screen = page.locator(".plan-map").evaluate(
        """(map, [x, y]) => {
          const point = new DOMPoint(x - 705015, -(y - 5659020))
            .matrixTransform(map.getScreenCTM());
          return [point.x, point.y];
        }""",
        [x, y],
    )
    page.mouse.click(*screen)


LABELS = {"Keep": "Protected area"}


def _form_feature(page, kind, points, level=None, material=None, pointer=False):
    label = LABELS.get(kind, kind)
    page.get_by_role("button", name=label, exact=True).first.click()
    if pointer:
        for x, y in points:
            _click_projected(page, x, y)
    else:
        _coords(page)
        page.get_by_label(COORDS).fill("\n".join(f"{x} {y}" for x, y in points))
    if level is not None:
        page.get_by_label("Finished level (m, CGVD2013)").fill(str(level))
    if material:
        page.get_by_label("Surface").select_option(material)
    page.get_by_role("button", name="Finish drawing").click()
    expect(page.get_by_role("heading", name=f"Edit {label.lower()}", exact=True)).to_be_visible()


def test_studio_browser_journey(tmp_path, monkeypatch):
    if not (DIST / "studio.html").exists():
        if os.environ.get("CI"):
            pytest.fail("CI must build Studio before running browser tests.")
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    with rasterio.open(tile, "r+") as raster:
        raster.write(raster.read(1) * 0 + 1000.0, 1)

    with _serve(tmp_path / "lots", monkeypatch, tile) as server, sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page.set_default_timeout(20_000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{server.origin}/#session={server.session}")
        page.get_by_role("button", name="New project").click()
        page.get_by_text("Name this project (optional)").click()
        page.get_by_label("Project name").fill("Synthetic hillside lot")
        page.get_by_label("Home address").fill("Unknown fixture address")
        page.get_by_role("button", name="Find my yard").click()
        expect(page.get_by_role("alert")).to_contain_text("No Calgary parcel matched")
        _shot(page, "projects-no-match-1440")
        page.get_by_label("Home address").fill(ADDRESS)
        page.get_by_role("button", name="Find my yard").click()
        page.get_by_role("radio", name=ADDRESS, exact=False).check(timeout=60_000)
        expect(page.get_by_text("100.0% coverage")).to_be_visible()
        _shot(page, "projects-confirm-1440")
        build_started = monotonic()
        page.get_by_role("button", name="Build site model").click()
        expect(page.get_by_role("heading", name="Site", exact=True)).to_be_visible(timeout=90_000)
        build_seconds = monotonic() - build_started
        # The unknown DLS stays flagged on the collapsed summary, and the reason is one click away.
        expect(page.locator("summary", has_text="Where these numbers come from")).to_contain_text(
            "DLS unknown"
        )
        expect(page.get_by_text("DLS unknown · ", exact=False)).to_be_hidden()
        _sources(page)
        expect(page.get_by_text("DLS unknown · ", exact=False)).to_be_visible()
        expect(page.locator("canvas.three-map")).to_be_visible()
        expect(_next_step(page)).to_have_text("Start a design")
        expect(page.get_by_role("button", name="Rebuild terrain from source")).to_be_hidden()
        expect(page.get_by_role("button", name="Refresh base terrain")).to_have_count(0)
        page.get_by_role("button", name="Close job status").click()
        _shot(page, "site-3d-1440")
        page.get_by_role("button", name="Plan", exact=True).click()
        scale = page.locator(".plan-map [data-scale-m]").evaluate(
            "(line) => [Number(line.dataset.scaleM), line.getBoundingClientRect().width / "
            "Math.abs(line.getScreenCTM().a)]"
        )
        assert scale[1] == pytest.approx(scale[0], abs=0.01)
        page.evaluate("""() => {
          const plan = document.querySelector('.plan-map');
          plan.addEventListener('click', () => {
            const start = performance.now();
            requestAnimationFrame(() => requestAnimationFrame(() => {
              window.studioSyntheticInputLatency = performance.now() - start;
            }));
          }, { once: true, capture: true });
        }""")
        _click_projected(page, 705005, 5659030)
        expect(page.get_by_role("heading", name="Point inspector")).to_be_visible()
        expect(page.get_by_text("1000.0 ± 0.2 m", exact=True)).to_be_visible()
        page.wait_for_function("Number.isFinite(window.studioSyntheticInputLatency)")
        input_ms = page.evaluate("window.studioSyntheticInputLatency")
        page.get_by_role("button", name="Draw section").click()
        _click_projected(page, 705003, 5659032)
        _click_projected(page, 705023, 5659032)
        text = page.get_by_text("horizontal length ", exact=False)
        expect(text).to_be_visible()
        length = float(re.search(r"horizontal length ([0-9.]+)", text.inner_text())[1])
        assert length == pytest.approx(20, abs=0.15)
        expect(page.get_by_label("Name (optional)")).to_be_hidden()
        _open(page, "More measuring options")
        saved = page.locator("summary", has_text="More measuring options")
        expect(saved).to_contain_text("1 saved")
        page.get_by_text("Enter section endpoints", exact=True).click()
        page.get_by_label("Projected endpoints (EPSG:2955)").fill("705003 5659032\n705023 5659032")
        page.get_by_role("button", name="Plot section").click()
        expect(page.get_by_text("horizontal length 20.00 m", exact=False)).to_be_visible()
        _shot(page, "site-section-1440")

        page.get_by_role("button", name="Start a design").click()
        expect(page.get_by_role("heading", name="Design", exact=True)).to_be_visible()
        expect(_next_step(page)).to_have_text("New option")
        _next_step(page).click()
        expect(page.get_by_role("button", name="Option A", exact=True)).to_be_visible()
        expect(_next_step(page)).to_have_text("Run checks")
        # The pointer-created polygon tests the visual gesture. Replace its coordinates with
        # exact design coordinates before checking analytic engine quantities.
        low = [(705002, 5659024), (705012, 5659024), (705012, 5659032), (705002, 5659032)]
        high = [(705012, 5659024), (705022, 5659024), (705022, 5659032), (705012, 5659032)]
        _form_feature(page, "Terrace", low, 999.5, pointer=True)
        _coords(page)
        page.get_by_label(COORDS).fill("\n".join(f"{x} {y}" for x, y in low))
        page.get_by_role("button", name="Apply edit").click()
        expect(page.get_by_role("status")).to_contain_text("Saved locally")
        _form_feature(page, "Terrace", high, 1001, "patio")
        _form_feature(page, "Wall", [(705012, 5659024), (705012, 5659032)])
        # The engine copies the option and runs its checks (P4), so allow for the check time.
        page.get_by_role("button", name="Duplicate option", exact=True).click()
        copy = page.get_by_role("button", name="Option A copy", exact=True)
        expect(copy).to_be_visible(timeout=90_000)
        page.get_by_role("button", name="Undo", exact=True).click()
        expect(copy).to_have_count(0)
        page.get_by_role("button", name="Redo", exact=True).click()
        expect(copy).to_be_visible()
        page.get_by_role("button", name="Terrace 2 · Patio", exact=True).click()
        page.get_by_label("Finished level (m, CGVD2013)").fill("1001.25")
        page.get_by_role("button", name="Apply edit").click()
        expect(page.get_by_role("status")).to_contain_text("Saved locally")
        page.reload()
        expect(page.get_by_role("button", name="Option A copy", exact=True)).to_be_visible()
        _shot(page, "design-plan-1440")
        page.set_viewport_size({"width": 1024, "height": 768})
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        _shot(page, "design-plan-1024")
        page.set_viewport_size({"width": 1440, "height": 900})
        _next_step(page).click()
        expect(page.locator("main").get_by_text("Up to date · revision")).to_be_visible(
            timeout=90_000
        )
        expect(_next_step(page)).to_have_text("Create client pack")
        _tab(page, "Compare")
        expect(page.get_by_role("button", name="Run checks")).to_have_count(0)
        expect(page.locator("main").get_by_text("Up to date · revision")).to_be_visible()
        expect(page.get_by_role("heading", name="Compare options")).to_be_visible()
        expect(page.get_by_role("row", name="Cut: soil removed", exact=False)).to_contain_text(
            "40 m³ [14–66]"
        )
        expect(page.get_by_role("row", name="Fill: soil added", exact=False)).to_contain_text(
            "80 m³"
        )
        expect(page.get_by_role("row", name="Foundation drainage", exact=False)).to_contain_text(
            "Unknown"
        )
        # Long evidence is collapsed, and each section says what it holds before it is opened.
        expect(
            page.locator("summary", has_text="rules are defaults or placeholders")
        ).to_be_visible()
        expect(page.locator("summary", has_text="not checked")).to_be_visible()
        expect(page.get_by_text("Material takeoff", exact=False).first).to_be_visible()
        _shot(page, "compare-unknown-1440")
        page.get_by_role("button", name="Inspect A-1", exact=True).click()
        expect(page.get_by_role("heading", name="Edit wall", exact=True)).to_be_visible()

        _advanced(page, "Improve terrain")
        expect(page.get_by_role("heading", name="Improve terrain (optional)")).to_be_visible()
        expect(page.get_by_text("No fitted candidate is available.")).to_be_visible()
        _shot(page, "improve-terrain-1440")
        _shot(page, "capture-unverified-1440")
        _open(page, "Add a phone scan")
        page.get_by_role("button", name="Fit scan").click()
        expect(page.get_by_role("alert")).to_contain_text("metric scan")
        _shot(page, "capture-missing-input-1440")

        _next_step(page).click()
        expect(page.get_by_role("heading", name="Deliver", exact=True)).to_be_visible()
        expect(_next_step(page)).to_have_text("Create client pack")
        expect(page.locator("summary", has_text="File formats")).to_contain_text("all selected")
        expect(page.get_by_label("Show first")).to_be_hidden()
        page.get_by_label(ACK).check()
        page.get_by_label("Contractor").fill("Synthetic contractor")
        page.get_by_label("Client note").fill("Review the two terrace concepts.")
        _next_step(page).click()
        preview = page.get_by_role("button", name="Preview delivery", exact=True)
        expect(preview).to_be_visible(timeout=120_000)
        expect(_next_step(page)).to_have_text("Download ZIP")
        page.set_viewport_size({"width": 1024, "height": 768})
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        assert page.evaluate(
            "(h => h.scrollWidth <= h.clientWidth)(document.querySelector('header.header'))"
        )
        page.set_viewport_size({"width": 1440, "height": 900})
        preview.click()
        expect(page.get_by_title("Client delivery preview")).to_be_visible()
        frame = page.frame_locator('iframe[title="Client delivery preview"]')
        expect(frame.get_by_role("button", name="Option A", exact=True)).to_have_attribute(
            "aria-pressed", "true", timeout=30_000
        )
        page.evaluate("window.scrollTo(0, 0)")
        _shot(page, "deliver-1440")
        with page.expect_download() as download:
            page.get_by_role("button", name="Download ZIP").click()
        assert download.value.failure() is None
        with page.expect_download() as header_download:
            _next_step(page).click()
        assert header_download.value.failure() is None

        (lot,) = list((tmp_path / "lots").iterdir())
        (delivery,) = list((lot / ".studio" / "deliveries").iterdir())
        manifest = json.loads((delivery / "manifest.json").read_text())
        assert manifest["options"] == ["A", "B"]
        assert manifest["crs"] == "EPSG:2955"
        assert manifest["vertical_datum"] == "CGVD2013"
        assert sum(item["bytes"] for item in manifest["files"]) == manifest["bytes"] < 2_000_000
        for item in manifest["files"]:
            content = (delivery / item["path"]).read_bytes()
            assert len(content) == item["bytes"]
            assert hashlib.sha256(content).hexdigest() == item["sha256"]
            assert str(tmp_path).encode() not in content
        report = json.loads((delivery / "pack.json").read_text())
        assert "alignment_scan" not in report
        a, b = report["checks"]["options"]
        assert a["cut_m3"]["value"] == pytest.approx(40)
        assert a["fill_m3"]["value"] == pytest.approx(80)
        assert b["fill_m3"]["value"] == pytest.approx(100)
        assert a["walls"][0]["max_height_m"]["value"] == pytest.approx(1.5)
        assert b["walls"][0]["max_height_m"]["value"] == pytest.approx(1.75)
        assert gdalcli.layer_srs_epsg(delivery / "data" / "site.gpkg", "parcel") == 2955
        wall = (
            ezdxf.readfile(delivery / "site.dxf")
            .modelspace()
            .query('LWPOLYLINE[layer=="OPT_A_WALL"]')[0]
        )
        assert list(map(tuple, wall.get_points("xy"))) == [(705012, 5659024), (705012, 5659032)]
        assert b"/MediaBox [0 0 792 612]" in (delivery / "sheet.pdf").read_bytes()
        assert errors == []

        mobile = browser.new_page(
            viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True
        )
        mobile_errors = []
        mobile.on("pageerror", lambda err: mobile_errors.append(str(err)))
        mobile.on(
            "console",
            lambda entry: mobile_errors.append(entry.text) if entry.type == "error" else None,
        )
        mobile.goto((delivery / "index.html").as_uri())
        mobile.wait_for_function("window.__slopepack?.ready")
        expect(mobile.get_by_text("Preliminary feasibility", exact=True)).to_be_visible()
        expect(mobile.get_by_role("button", name="Option A", exact=True)).to_have_attribute(
            "aria-pressed", "true"
        )
        mobile.get_by_role("button", name="Option B", exact=True).click()
        expect(mobile.get_by_role("button", name="Option B", exact=True)).to_have_attribute(
            "aria-pressed", "true"
        )
        assert mobile.evaluate("document.documentElement.scrollWidth === innerWidth")
        assert mobile.get_by_text("Scan Alignment", exact=True).count() == 0
        assert not mobile_errors
        _shot(mobile, "client-375")
        _advanced(page, "Improve terrain")
        checks = tmp_path / "five-checkpoints.csv"
        checks.write_text(
            "id,x,y,height_m,vertical_datum\n"
            + "".join(
                f"p-{i},{705002.5 + i},5659002.5,{1000.25 - (i - 2) / 8},CGVD2013\n"
                for i in range(5)
            )
        )
        _open(page, "Check accuracy with survey points")
        page.get_by_label("Checkpoints CSV").set_input_files(str(checks))
        expect(page.locator('[data-upload="checkpoints"]')).to_have_text("Stored locally")
        page.get_by_role("button", name="Run QA", exact=True).click()
        expect(page.get_by_text("n = 5 · bias -0.250 m · RMS 0.306 m · p95 0.500 m")).to_be_visible(
            timeout=30_000
        )
        _shot(page, "capture-checkpoints-1440")
        page.get_by_text("Explicit uncertainty calibration", exact=True).click()
        page.get_by_label("Record measured-ground sigma from this independent evidence").check()
        page.get_by_role("button", name="Run QA", exact=True).click()
        expect(page.locator(".status")).to_contain_text("Revision 11", timeout=60_000)
        state = json.loads((lot / ".studio" / "state.json").read_text())
        pack = json.loads(
            (lot / ".studio" / "previews" / state["preview_id"] / "pack.json").read_text()
        )
        assert pack["provenance"]["dem"]["measured"]["sigma_v_m"] == pytest.approx(sqrt(0.09375))
        page.get_by_role("button", name="Run QA", exact=True).click()
        expect(page.get_by_text("these checkpoints overlap the sigma calibration")).to_be_visible(
            timeout=30_000
        )
        _tab(page, "Compare")
        expect(page.locator("main").get_by_text("Out of date")).to_be_visible()
        expect(_next_step(page)).to_have_text("Run checks")
        _shot(page, "compare-stale-1440")
        _tab(page, "Deliver")
        expect(page.get_by_text("existing conditions only", exact=False)).to_be_visible()
        page.get_by_role("button", name="Create client pack").click()
        expect(page.get_by_text("Revision 11 · Existing conditions")).to_be_visible(timeout=60_000)
        expect(page.locator("summary", has_text="Earlier packs")).to_be_visible()
        existing = next(folder for folder in delivery.parent.iterdir() if folder != delivery)
        assert json.loads((existing / "pack.json").read_text())["checks"] is None
        assert json.loads((delivery / "manifest.json").read_text()) == manifest
        # The existing-only pack was made at stale checks. Running checks makes it out of date.
        expect(_next_step(page)).to_have_text("Run checks")
        _next_step(page).click()
        expect(page.locator("#step-status-compare")).to_contain_text("Up to date", timeout=90_000)
        # On Deliver the pack form's own button carries the next step.
        expect(_next_step(page)).to_have_attribute("data-form-action", "pack")
        expect(page.locator("#step-status-deliver")).to_contain_text("Pack out of date")
        _tab(page, "Site")
        warm_started = monotonic()
        _advanced(page, "Rebuild terrain from source")
        expect(page.locator(".status")).to_contain_text("Revision 12", timeout=60_000)
        warm_seconds = monotonic() - warm_started
        expect(page.get_by_text("Acquire DEM · cached")).to_be_visible()
        _tab(page, "Design")
        page.get_by_role("button", name="Option A", exact=True).click()
        original = (lot / "options.gpkg").read_bytes()
        _form_feature(page, "Wall", [(705024, 5659033), (705028, 5659033)])
        page.get_by_role("button", name="Check drawing").click()
        expect(page.locator(".plan-map .feature.invalid")).to_have_count(1, timeout=30_000)
        expect(page.get_by_role("alert")).to_contain_text("wall")
        assert (lot / "options.gpkg").read_bytes() == original
        _shot(page, "design-invalid-wall-1440")
        if EVIDENCE:
            first, render_ms = mobile.evaluate(
                "[window.__slopepack.firstRenderMs, window.__slopepack.benchmark(15)]"
            )
            Path(EVIDENCE, "sample-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            Path(EVIDENCE, "synthetic-timings.json").write_text(
                json.dumps(
                    {
                        "base_build_seconds": round(build_seconds, 2),
                        "base_cached_refresh_seconds": round(warm_seconds, 2),
                        "plan_probe_to_second_animation_frame_ms": round(input_ms, 2),
                        "client_emulated_first_render_ms": round(first, 2),
                        "client_emulated_synchronized_render_ms": round(render_ms, 2),
                        "chromium": browser.version,
                        "pack_bytes": manifest["bytes"],
                    },
                    indent=2,
                )
                + "\n"
            )
        browser.close()


def test_studio_browser_source_failures_and_city_datum(tmp_path, monkeypatch):
    from tests.test_city20 import _write_asc

    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    city_tile = _write_asc(tmp_path)
    scenarios = {"network_error": True, "ambiguous": True, "unavailable": True}
    with (
        _serve(tmp_path / "lots", monkeypatch, tile, scenarios) as server,
        sync_playwright() as runtime,
    ):
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{server.origin}/#session={server.session}")
        page.get_by_role("button", name="New project").click()
        page.get_by_label("Home address").fill(ADDRESS)
        page.get_by_role("button", name="Find my yard").click()
        expect(page.get_by_role("alert")).to_contain_text("Check your connection and retry")
        scenarios["network_error"] = False
        page.get_by_role("button", name="Find my yard").click()
        expect(page.get_by_role("radio")).to_have_count(2)
        assert page.get_by_role("button", name="Build site model").count() == 0
        page.get_by_role("radio", name=ADDRESS + " 000000002").check()
        expect(page.get_by_text("no HRDEM coverage", exact=False)).to_be_visible()
        _shot(page, "projects-ambiguous-coverage-1440")
        expect(_next_step(page)).to_have_text("Build site model")
        page.get_by_role("button", name="Build site model").click()
        expect(page.get_by_role("alert")).to_contain_text("Select terrain with complete coverage")
        page.get_by_role("button", name="Close", exact=True).click()
        expect(_next_step(page)).to_have_text("Finish setup")
        _next_step(page).click()
        expect(page.get_by_role("radio", name=ADDRESS + " 000000002")).to_be_checked()
        expect(_next_step(page)).to_have_text("Build site model")
        page.get_by_text("Use a purchased City 20 cm DEM instead (advanced)", exact=True).click()
        page.get_by_label("City ASCII grid").set_input_files(str(city_tile))
        page.get_by_label("Matching City projection file").set_input_files(
            str(city_tile.with_suffix(".prj"))
        )
        page.get_by_label("Declared vertical datum", exact=True).fill("unsupported fixture datum")
        page.get_by_label(
            "I confirmed the City grid uses EPSG:3776 and the declared vertical datum."
        ).check()
        page.get_by_role("button", name="Build site model").click()
        expect(page.get_by_role("alert")).to_contain_text("unknown vertical datum", timeout=30_000)
        page.evaluate("window.scrollTo(0, 0)")
        _shot(page, "projects-invalid-datum-1440")
        assert page.get_by_role("button", name="Site", exact=True).is_disabled()
        page.get_by_label("Declared vertical datum", exact=True).fill("CGVD28")
        page.get_by_role("button", name="Build site model").click()
        expect(page.get_by_role("heading", name="Site", exact=True)).to_be_visible(timeout=120_000)
        expect(page.get_by_text("Standard terrain · 0.2 m grid")).to_be_visible()
        (lot,) = list((tmp_path / "lots").iterdir())
        source = json.loads((lot / "work/dem_sources.json").read_text())
        assert source["vertical_datum"] == "CGVD28"
        sidecar = json.loads((lot / "work/dem.tif.provenance.json").read_text())
        assert sidecar["cells"]["measured"]["vdatum"] == "CGVD2013"
        assert "NRCan grids" in sidecar["cells"]["measured"]["method"]
        browser.close()


def test_parcel_conflict_stays_a_draft_until_patio_moves(tmp_path, monkeypatch):
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    with rasterio.open(tile, "r+") as raster:
        raster.write(raster.read(1) * 0 + 1000.0, 1)
    root = tmp_path / "lots"
    with _serve(root, monkeypatch, tile) as server, sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(30_000)
        page.goto(f"{server.origin}/#session={server.session}")
        page.get_by_role("button", name="New project").click()
        page.get_by_text("Name this project (optional)").click()
        page.get_by_label("Project name").fill("Synthetic parcel integrity fixture")
        page.get_by_label("Home address").fill(ADDRESS)
        page.get_by_role("button", name="Find my yard").click()
        page.get_by_role("radio", name=ADDRESS, exact=False).check(timeout=60_000)
        page.get_by_role("button", name="Build site model").click()
        expect(page.get_by_role("heading", name="Site", exact=True)).to_be_visible(timeout=90_000)
        _tab(page, "Design")
        page.get_by_role("button", name="New option").click()
        expect(page.get_by_role("button", name="Option A", exact=True)).to_be_visible()
        _form_feature(
            page,
            "Terrace",
            [
                (704999.25, 5659022),
                (705001.25, 5659022),
                (705001.25, 5659028),
                (704999.25, 5659028),
            ],
            1000,
            "patio",
        )
        page.get_by_role("button", name="Check drawing").click()
        overlay = page.locator(".plan-map .design-conflict")
        expect(overlay).to_have_attribute(
            "aria-label", "6.00 m² of the terrace lies outside the parcel."
        )
        assert overlay.evaluate("(path) => path.getBBox().width") == pytest.approx(1, abs=1e-7)
        assert overlay.evaluate("(path) => path.getBBox().height") == pytest.approx(6, abs=1e-7)
        _shot(page, "issue-97-rejected-patio-plan")
        _next_step(page).click()
        expect(page.get_by_role("alert")).to_contain_text(
            "Move the flagged geometry inside the parcel.", timeout=30_000
        )
        expect(
            page.get_by_role("alert").get_by_role("button", name="Show in Design")
        ).to_be_visible()
        page.get_by_role("alert").get_by_role("button", name="Show in Design").click()
        expect(page.get_by_role("heading", name="Edit terrace", exact=True)).to_be_visible()
        expect(page.get_by_role("alert")).to_be_hidden()
        (lot,) = root.iterdir()
        assert not (lot / "options.gpkg").exists()

        alternative = box(705001.25, 5659022, 705003.25, 5659028)
        _coords(page)
        page.get_by_label(COORDS).fill(
            "\n".join(f"{x} {y}" for x, y in list(alternative.exterior.coords)[:-1])
        )
        page.get_by_role("button", name="Apply edit").click()
        expect(overlay).to_have_count(0)
        page.get_by_role("button", name="Run checks").click()
        expect(page.locator("main").get_by_text("Up to date · revision")).to_be_visible(
            timeout=90_000
        )
        _shot(page, "issue-97-accepted-patio-plan")
        _tab(page, "Deliver")
        page.get_by_label(ACK).check()
        _next_step(page).click()
        expect(page.get_by_role("button", name="Preview delivery", exact=True)).to_be_visible(
            timeout=120_000
        )
        (delivery,) = (lot / ".studio" / "deliveries").iterdir()
        (terrace,) = gdalcli.read_layer(delivery / "data" / "site.gpkg", "terraces")
        assert shape(terrace["geometry"]).equals(alternative)
        _tab(page, "Design")
        page.get_by_role("button", name="Terrace 1 · Patio", exact=True).click()
        _coords(page)
        page.get_by_label(COORDS).fill(
            "704999.25 5659022\n705001.25 5659022\n705001.25 5659028\n704999.25 5659028"
        )
        page.get_by_role("button", name="Apply edit").click()
        expect(page.locator("main").get_by_text("Out of date")).to_be_visible()
        _form_feature(
            page,
            "Keep",
            [
                (704999.25, 5659022),
                (705000.35, 5659022),
                (705000.35, 5659028),
                (704999.25, 5659028),
            ],
        )
        page.get_by_role("button", name="Run checks").click()
        expect(page.locator("main").get_by_text("Up to date · revision")).to_be_visible(
            timeout=90_000
        )
        plan_terrace = page.locator(".plan-map .feature.terrace")
        assert plan_terrace.evaluate("(path) => path.getBBox().width") == pytest.approx(0.90)
        page.get_by_role("button", name="Protected area", exact=True).first.click()
        _coords(page)
        page.get_by_label(COORDS).fill(
            "704999.25 5659022\n705001.25 5659022\n705001.25 5659028\n704999.25 5659028"
        )
        page.get_by_role("button", name="Finish drawing").click()
        page.get_by_role("button", name="Check drawing").click()
        expect(page.get_by_role("alert")).to_contain_text(
            "Revise the flagged terraces around protected areas.", timeout=30_000
        )
        page.get_by_role("button", name="Terrace 1 · Patio · Review", exact=True).click()
        _coords(page)
        page.get_by_label(COORDS).fill(
            "705011 5659021.2\n705013 5659021.2\n705013 5659024\n705011 5659024"
        )
        page.get_by_role("button", name="Apply edit").click()
        page.get_by_role("button", name="Run checks").click()
        expect(page.get_by_role("alert")).to_contain_text(
            "Review missing or inferred ground under the design.", timeout=30_000
        )
        expect(overlay).to_have_attribute("aria-label", "Missing or inferred ground under terrace.")
        assert overlay.evaluate("(path) => path.getBBox().width") == pytest.approx(2)
        assert 0 < overlay.evaluate("(path) => path.getBBox().height") < 2.8
        _shot(page, "issue-97-unsupported-patio-plan")
        assert set((lot / ".studio" / "deliveries").iterdir()) == {delivery}
        # Editing after a pack was made leaves the pack out of date on Deliver.
        _tab(page, "Deliver")
        expect(page.locator("#step-status-deliver")).to_contain_text("Pack out of date")
        expect(page.locator(".delivery-latest")).to_contain_text("Pack out of date")
        expect(page.locator(".delivery-latest")).not_to_contain_text("Up to date")
        # Nothing from this project leaks into a new one.
        page.get_by_role("button", name="All projects", exact=True).click()
        page.get_by_role("button", name="New project").click()
        steps = page.get_by_role("navigation", name="Workspaces")
        expect(steps).to_contain_text("Not built yet")
        for leaked in ("Terrain ready", "option", "Pack ready", "Up to date"):
            expect(steps).not_to_contain_text(leaked)
        expect(_next_step(page)).to_have_text("Find my yard")
        page.get_by_role("button", name="Close", exact=True).click()
        expect(_next_step(page)).to_have_text("New project")
        browser.close()
