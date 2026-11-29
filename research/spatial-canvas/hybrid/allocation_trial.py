"""Estimate requested WebGL allocations separately from the uninstrumented motion trial."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--origin", default="http://127.0.0.1:4367")
args = parser.parse_args()
results = {}
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", args=["--use-angle=metal"])
    for mode in ["mesh", "splat", "hybrid", "proposed"]:
        page = browser.new_page(viewport={"width": 1000, "height": 660})
        page.goto(args.origin + "/?memory=1")
        page.wait_for_function("window.studyResult?.ready")
        page.evaluate("(m)=>nativeStudy.setMode(m)", mode)
        page.wait_for_timeout(700)
        results[mode] = page.evaluate("nativeStudy.allocation()")
        assert results[mode] and results[mode]["total"] > 0
        page.close()
    browser.close()
(Path(__file__).resolve().parent / "evidence/gl-allocations.json").write_text(
    json.dumps(results, indent=2) + "\n"
)
