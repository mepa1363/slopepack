"""Exercise the existing offline viewer on its versioned synthetic test lot."""

import json
import tempfile
from pathlib import Path
from time import perf_counter

from playwright.sync_api import sync_playwright
from tests.conftest import lot, make_plane_lot

from slopepack.steps.derive import derive
from slopepack.steps.package import package

RD = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    site = lot.__wrapped__(Path(tmp))
    make_plane_lot(site, a=-0.3, b=0.05, cxy=0.004)
    derive(site)
    package(site, viewer_html=RD.parents[1] / "viewer/dist/index.html")
    with pw.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        start = perf_counter()
        page.goto((site.pack / "index.html").as_uri())
        page.wait_for_function("window.__slopepack?.ready")
        usable = perf_counter() - start
        page.screenshot(path=str(RD / "evidence/baseline.png"))
        miss = page.evaluate("window.__slopepack.click(400,400)")
        data = dict(
            browser=browser.version,
            usable_s=usable,
            off_surface_hit=miss,
            size_bytes=(site.pack / "index.html").stat().st_size,
        )
        (RD / "evidence/baseline.json").write_text(json.dumps(data, indent=2) + "\n")
