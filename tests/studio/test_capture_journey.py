"""Browser checks for supported and rejected capture states."""

import hashlib
import json
import shutil
import threading
from pathlib import Path

import numpy as np
import pytest
import rasterio
from playwright.sync_api import expect, sync_playwright
from shapely.geometry import box, mapping
from tests.conftest import make_plane_lot
from tests.studio.test_journey import _advanced, _open, _shot, _tab

from slopepack.project import LotPaths
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.studio.engine import VIEWER
from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer


def _digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def test_private_alignment_and_surface_acceptance(lot, tmp_path):
    pytest.importorskip("open3d")
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lots = tmp_path / "library"
    capture = LotPaths(lots / "fixture")
    shutil.copytree(lot.root, capture.root)
    make_plane_lot(capture, a=0, b=0)
    east, north = 705000, 5659000

    def height(x, y):
        return 1000 + 0.003 * x**3 + 0.012 * y**2 + 0.005 * x * y

    base = capture.work / "dem.tif"
    with rasterio.open(base, "r+") as dem:
        r, c = np.indices(dem.shape)
        e, n = dem.transform @ (c + 0.5, r + 0.5)
        z = dem.read(1)
        valid = z != dem.nodata
        z[valid] = height(e[valid] - east, n[valid] - north)
        dem.write(z, 1)
    base_hash = _digest(base)
    derive(capture)
    package(capture, viewer_html=VIEWER)
    shared_hash = _digest(capture.pack / "index.html")
    pdf_hash = _digest(capture.pack / "sheet.pdf")

    xy = np.arange(1.5, 8.5)
    x, y = (values.ravel() for values in np.meshgrid(xy, xy))
    scan = tmp_path / "capture-controls.xyz"
    np.savetxt(scan, np.column_stack((x, y, height(x, y).astype("float32") - 1000)))
    xy = np.arange(1.05, 8, 0.1)
    x, y = (values.ravel() for values in np.meshgrid(xy, xy))
    ground = tmp_path / "capture-ground.xyz"
    np.savetxt(ground, np.column_stack((x, y, height(x, y) - 1000)))
    metadata = tmp_path / "capture-metadata.json"
    info = {
        "units": "m",
        "gravity_aligned": True,
        "up_axis": "Z",
        "ground_only": False,
        "source": "Synthetic XYZ",
        "acquired": "2026-11-27",
        "sigma_v_m": 0.03,
        "sigma_h_m": 0.03,
        "hard_ground": {
            "crs": "EPSG:2955",
            "source": "Synthetic ground controls",
            "acquired": "2026-11-27",
            "status": "measured",
            "polygons": [mapping(box(east + 1, north + 1, east + 8, north + 8))],
        },
    }
    metadata.write_text(json.dumps(info))
    invalid = tmp_path / "invalid-metadata.json"
    invalid.write_text(json.dumps({**info, "units": "ft"}))
    initial = tmp_path / "capture-seed.json"
    initial.write_text(
        json.dumps(
            {
                "version": 1,
                "crs": "EPSG:2955",
                "vertical_datum": "CGVD2013",
                "scan_sha256": _digest(scan),
                "parameters": {"x": east, "y": north, "z": 1000, "heading_deg": 0},
            }
        )
    )

    with make_server(lots) as server, sync_playwright() as runtime:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(f"{server.origin}/#session={server.session}")
            page.get_by_role("button", name="Open", exact=True).click()
            _advanced(page, "Improve terrain")
            # The surface card leads. The three optional tasks stay closed until they are needed.
            expect(page.get_by_text("Using standard terrain")).to_be_visible()
            expect(page.get_by_label("Local scan", exact=True)).to_be_hidden()
            expect(page.locator("summary", has_text="Add a phone scan")).to_be_visible()
            expect(
                page.locator("summary", has_text="Check accuracy with survey points")
            ).to_be_visible()
            expect(
                page.locator("summary", has_text="Replace with a purchased City DEM")
            ).to_be_visible()
            _open(page, "Add a phone scan")
            page.get_by_label("Scan metadata and confirmed controls").set_input_files(str(invalid))
            expect(page.get_by_role("alert")).to_contain_text("units")
            page.get_by_label("Local scan", exact=True).set_input_files(str(scan))
            page.get_by_label("Scan metadata and confirmed controls").set_input_files(str(metadata))
            expect(page.locator('[data-upload="metadata"]')).to_have_text("Stored locally")
            expect(page.locator('[data-upload="scan"]')).to_have_text("Stored locally")
            page.get_by_role("button", name="Fit scan", exact=True).click()
            expect(page.get_by_role("alert")).to_contain_text("classified ground", timeout=30_000)
            expect(page.get_by_text("Using standard terrain")).to_be_visible()
            page.get_by_role("button", name="Prepare manual pairs", exact=True).click()
            expect(page.get_by_text("Prepare private alignment preview · complete")).to_be_visible(
                timeout=60_000
            )
            expect(page.locator(".job-title")).to_contain_text("succeeded")
            page.get_by_role("button", name="Open private alignment").click()
            frame = page.frame_locator('iframe[title="Private scan alignment"]')
            expect(frame.get_by_role("tab", name="Alignment", exact=True)).to_be_visible()
            assert _digest(capture.pack / "index.html") == shared_hash
            assert _digest(capture.pack / "sheet.pdf") == pdf_hash

            page.get_by_label("Classified bare ground (required for a mixed scan)").set_input_files(
                str(ground)
            )
            page.get_by_label("Manual alignment seed").set_input_files(str(initial))
            expect(page.locator('[data-upload="ground"]')).to_have_text("Stored locally")
            expect(page.locator('[data-upload="initial"]')).to_have_text("Stored locally")
            page.get_by_role("button", name="Fit scan", exact=True).click()
            expect(page.get_by_text("Registration · pass")).to_be_visible(timeout=90_000)
            expect(page.get_by_text("Independent field accuracy · unknown")).to_be_visible()
            page.get_by_role("button", name="Inspect fused source mask").click()
            expect(page.get_by_text("Scan measured ·", exact=False)).to_be_visible()
            _shot(page, "capture-fused-mask-1440")
            page.get_by_role("button", name="Use scan-refined terrain").click()
            expect(page.get_by_text("Using scan-refined terrain")).to_be_visible(timeout=150_000)
            step = page.locator("[data-next-step]")
            expect(step).to_have_count(1)
            expect(step).to_have_text("Use standard terrain")
            expect(step).to_be_enabled()
            _tab(page, "Site")
            expect(page.get_by_text("Scan-refined terrain · 0.1 m grid")).to_be_visible()
            _tab(page, "Deliver")
            expect(page.locator("[data-next-step]")).to_have_count(1)
            expect(page.locator("[data-next-step]")).to_have_text("Use standard terrain")
            expect(page.get_by_role("button", name="Create client pack")).to_be_disabled()
            _advanced(page, "Improve terrain")
            page.locator("main").get_by_role(
                "button", name="Use standard terrain", exact=True
            ).click()
            expect(page.get_by_text("Using standard terrain")).to_be_visible(timeout=90_000)
            assert _digest(base) == base_hash
            assert _digest(capture.pack / "index.html") == shared_hash
            result = json.loads((capture.work / "scan_fit.json").read_text())
            assert result["parameters"] == {"x": east, "y": north, "z": 1000, "heading_deg": 0}
            assert result["registration_rms_m"] < 1e-5
            assert errors == []
            browser.close()
        finally:
            server.shutdown()
            thread.join()
