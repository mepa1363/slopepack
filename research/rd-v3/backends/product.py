"""Run the unmodified production spatial export entry point on the SC-01 control geometry."""

import base64
import hashlib
import json
from pathlib import Path

from compare import case, dest, export_model, lab, network, prepare_code, serve
from playwright.sync_api import sync_playwright

from slopepack.render_three import THREE_SCRIPT

here = Path(__file__).resolve().parent
prepare_code()
with serve(lab) as url, sync_playwright() as pw:
    browser = pw.chromium.launch(
        channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"]
    )
    export_model(browser)
    identity = hashlib.sha256((lab / "yard.gltf").read_bytes()).hexdigest()
    control = json.loads((dest / "webgl-r170.json").read_text())
    assert identity == control["sharedGltfSha256"]
    rows = []
    for repeat in range(3):
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.route("**/*", network)
        page.goto(f"{url}/webgl-r170.html?mode=webgl-r170")
        page.add_script_tag(path=THREE_SCRIPT)
        row = page.evaluate((here / "product.js").read_text(), case["camera"])
        assert row["geometryHash"] == control["rows"][0]["geometryHash"]
        assert row["geometry_error_m"] < 1e-5
        rgb = base64.b64decode(row.pop("rgb"))
        row["rgbSha256"] = hashlib.sha256(rgb).hexdigest()
        row["repeat"] = repeat + 1
        if not repeat:
            (dest / "product-export.png").write_bytes(rgb)
        rows.append(row)
        page.close()
    output = dict(
        **case,
        browser=browser.version,
        viewport=[1920, 1080],
        rows=rows,
        sharedGltfSha256=identity,
        bundleSha256=hashlib.sha256(THREE_SCRIPT.read_bytes()).hexdigest(),
        scope=(
            "Production spatial.js export with native palette and fixed sun. "
            "Timing includes four output passes and encoding."
        ),
    )
    (dest / "product-export.json").write_text(json.dumps(output, indent=2) + "\n")
    browser.close()
