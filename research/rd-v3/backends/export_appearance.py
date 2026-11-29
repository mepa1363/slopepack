"""Export the exact live L3 appearance and all matching reference frames to a temporary directory."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from compare import ROOT, editor_server

parser=argparse.ArgumentParser()
parser.add_argument("output",type=Path)
args=parser.parse_args()
with editor_server() as url, sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome",args=["--use-angle=metal","--ignore-gpu-blocklist"])
    bench=ROOT/"research/rd-v3/rendering/bench.html"
    for site in ("flat","moderate","steep"):
        page=browser.new_page(viewport={"width": 960,"height":540})
        page.goto(f"{url}/@fs{bench}?site={site}")
        page.wait_for_function("Boolean(window.lab)")
        folder=args.output/site
        folder.mkdir(parents=True,exist_ok=True)
        data=page.evaluate("lab.data")
        for cam in data["cameras"]:
            page.evaluate("id=>lab.configure('L3',id)",cam["id"])
            page.locator("canvas").screenshot(path=folder/(cam["id"]+"-raster.png"))
        info=page.evaluate("lab.captureInfo()")
        model=page.evaluate("lab.art.exportAppearanceGLTF()")
        # Cameras/lights are supplied explicitly to every comparison below.
        (folder/"appearance.gltf").write_text(json.dumps(model,separators=(",",":")))
        (folder/"site.json").write_text(json.dumps({**data,"geometryHash":info["geometryHash"]}))
        page.close()
    browser.close()
