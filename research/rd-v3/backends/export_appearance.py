"""Export the live L3 appearance and matched reference frames."""

import argparse
import base64
import hashlib
import json
import time
from pathlib import Path

from compare import ROOT, editor_server
from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
args = parser.parse_args()
with editor_server() as url, sync_playwright() as pw:
    browser = pw.chromium.launch(
        channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"]
    )
    bench = ROOT / "research/rd-v3/rendering/bench.html"
    for site in ("flat", "moderate", "steep"):
        page = browser.new_page(viewport={"width": 960, "height": 540})
        page.goto(f"{url}/@fs{bench}?site={site}")
        page.wait_for_function("Boolean(window.lab)")
        folder = args.output / site
        folder.mkdir(parents=True, exist_ok=True)
        data = page.evaluate("lab.data")
        records = []
        for cam in data["cameras"]:
            for tier in ("L1", "L2", "L3"):
                start = time.perf_counter()
                info = page.evaluate("args=>lab.configure(...args)", [tier, cam["id"]])
                path = folder / (cam["id"] + "-" + tier + ".png")
                page.locator("canvas").screenshot(path=path)
                records.append(
                    dict(
                        camera=cam,
                        quality=tier,
                        durationMs=(time.perf_counter() - start) * 1000,
                        path=path.name,
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                        actual=page.evaluate("lab.art.cameraRecord()"),
                        warnings=info["assetWarnings"],
                    )
                )
            model = page.evaluate("lab.art.exportAppearanceGLTF()")
            (folder / (cam["id"] + ".gltf")).write_text(json.dumps(model, separators=(",", ":")))
        sky = page.evaluate("lab.art.scene.background.image.toDataURL('image/png')")
        (folder / "sky.png").write_bytes(base64.b64decode(sky.split(",")[1]))
        light = page.evaluate("""()=>{const h=lab.art.scene.children.find(n=>n.isHemisphereLight);
        const s=lab.art.scene.children.find(n=>n.isDirectionalLight);
        return {sky:h.color.toArray(),ground:h.groundColor.toArray(),hemiIntensity:h.intensity,
          sunColor:s.color.toArray(),sunIntensity:s.intensity,sunEnu:lab.art.appearanceInfo().solar.enu}}""")
        snap = page.evaluate("lab.captureInfo()")
        (folder / "site.json").write_text(
            json.dumps(
                {**data, "geometryHash": snap["geometryHash"], "light": light, "frames": records}
            )
        )
        page.close()
    browser.close()
