"""Export deterministic controls at the final image aspect for all 12 eye-level comparisons."""

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "backends"))
from compare import editor_server  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
output = parser.parse_args().output
with editor_server() as url, sync_playwright() as pw:
    browser = pw.chromium.launch(
        channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"]
    )
    page = browser.new_page(viewport={"width": 384, "height": 216})
    for site in ("flat", "moderate", "steep"):
        page.goto(f"{url}/@fs{here.parent}/rendering/bench.html?site={site}")
        page.wait_for_function("Boolean(window.lab)")
        for cam in ("eye-se", "eye-sw", "eye-nw", "eye-ne"):
            folder = output / site / cam
            folder.mkdir(exist_ok=True, parents=True)
            page.evaluate("id=>lab.configure('L3',id,{foliage:false})", cam)
            page.locator("canvas").screenshot(path=folder / "rgb.png")
            info = page.evaluate((here / "passes.js").read_text(), {"width": 384, "height": 216})

            def unpack(key, info=info):
                return (
                    np.frombuffer(base64.b64decode(info.pop(key)), dtype="<f4")
                    .reshape(216, 384, 4)[::-1]
                    .copy()
                )

            buffer = unpack("packed")
            normals = unpack("normals")[:, :, :3]
            ids = buffer[:, :, 0].astype("uint8")
            depth = buffer[:, :, 1]
            mask = np.isin(ids, [3, 4, 5, 6])
            edges = np.zeros(ids.shape, dtype="uint8")
            edges[:, 1:] |= ids[:, 1:] != ids[:, :-1]
            edges[1:, :] |= ids[1:, :] != ids[:-1, :]
            edges.tofile(folder / "edges.u8")
            np.savez_compressed(
                folder / "controls.npz",
                object_id=ids,
                semantic_id=ids,
                depth_m=depth,
                view_normals=normals,
            )
            Image.fromarray(mask.astype("uint8") * 255).save(folder / "edit-mask.png")
            clay = (np.maximum(0, normals @ np.array([-0.28, 0.81, 0.51])) * 0.62 + 0.32) * 210
            Image.fromarray(np.where(ids, clay, 230).astype("uint8")).save(folder / "clay.png")
            info.update(
                control_encoding="visible object boundary; proposal-only mask",
                metric_depth="positive axial camera-space metres, zero off surface",
                dimensions=[384, 216],
                originalIdsAreSemanticClasses=True,
                foliage="disabled for common RGB and controls",
                checksums={
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in folder.iterdir()
                    if p.name != "conditioning.json"
                },
                siteHash=page.evaluate("lab.data.siteHash"),
                revisionHash=page.evaluate("lab.data.revisionHash"),
            )
            (folder / "conditioning.json").write_text(json.dumps(info, indent=2) + "\n")
    browser.close()
