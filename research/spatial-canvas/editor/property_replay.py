"""Replay a prepared property in Chromium and save evidence next to the private workspace."""

import argparse
import gzip
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from playwright.sync_api import expect, sync_playwright


def replay(workspace, url):
    out = workspace.parent
    with ZipFile(workspace) as archive:
        meta = json.loads(archive.read("workspace.json"))
        pack = json.loads(archive.read("pack.json"))
        xyz = np.frombuffer(archive.read("positions.bin"), "<f4").reshape(-1, 3).astype(float)
        terrain = gzip.decompress(archive.read("terrain.bin.gz"))
        cad = archive.read("site.dxf")
    grid = pack["heightfield"]
    width, height = grid["width"], grid["height"]
    buffers = {
        b["name"]: np.frombuffer(
            terrain, b["dtype"], offset=b["offset"], count=b["length"]
        ).reshape(height, width)
        for b in grid["buffers"]
    }
    # Choose a measured 3-by-2-cell rectangle close to the scan focus. North-up projection
    # is independent of the JavaScript picker, and all 12 surrounding samples must be measured.
    center = (xyz.min(axis=0) + xyz.max(axis=0)) / 2
    radius = max(3, np.linalg.norm(xyz - center, axis=1).max())
    candidates = []
    for r in range(height - 3):
        for c in range(width - 4):
            if np.all(buffers["status"][r : r + 4, c : c + 5] == 1):
                east = grid["x0"] + (c + 0.5) * grid["cell_m"]
                north = grid["y0"] - (r + 0.5) * grid["cell_m"]
                candidates.append(
                    (
                        (east + 1.5 * grid["cell_m"] - center[0]) ** 2
                        + (north - grid["cell_m"] + center[2]) ** 2,
                        east,
                        north,
                    )
                )
    _, east, north = min(candidates)
    step = grid["cell_m"]
    corners = [
        (east, north),
        (east + 3 * step, north),
        (east + 3 * step, north - 2 * step),
        (east, north - 2 * step),
    ]
    with tempfile.TemporaryDirectory(dir=out) as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 820},
            record_video_dir=temp,
            record_video_size={"width": 1280, "height": 820},
            device_scale_factor=1,
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def capture(name):
            page.screenshot(path=out / name)
            page.wait_for_timeout(1400)  # Hold the selected view in the demo recording.

        page.goto(url.rstrip("/") + "/property.html")
        page.locator("#file").set_input_files(workspace)
        expect(page.locator("#tools")).to_be_visible(timeout=30000)
        expect(page.locator("#status")).to_contain_text(f"{meta['source_points']:,}")
        alignment = page.locator("#alignment").text_content()
        capture("canvas-yard.png")
        for name in ["dtm", "dsm", "ground"]:
            page.locator("#site").click()
            page.locator("#surface").select_option(name)
            page.locator("#scan").set_checked(name == "ground")
            capture(f"canvas-{name}.png")
        page.locator("#plan").click()
        page.locator("#draw").click()
        rect = page.locator("#world").bounding_box()
        scale = rect["height"] / (2 * radius * 1.15 / min(1, rect["width"] / rect["height"]))

        def screen(e, n):
            return (
                rect["x"] + rect["width"] / 2 + (e - center[0]) * scale,
                rect["y"] + rect["height"] / 2 - (n + center[2]) * scale,
            )

        x, y = screen(*corners[0])
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 35, y + 30, steps=6)
        page.mouse.up()
        expect(page.locator("[data-sketch-status]")).to_have_text("0 corners placed.")
        page.locator("#plan").click()
        for i, (e, n) in enumerate(corners):
            page.mouse.click(*screen(e, n))
            expect(page.locator("[data-sketch-status]")).to_contain_text(f"{i + 1} corner")
        page.locator("[data-sketch-close]").click()
        capture("canvas-footprint.png")
        with page.expect_download() as save:
            page.locator("[data-sketch-save]").click()
        draft = Path(temp) / "draft.json"
        save.value.save_as(draft)
        doc = json.loads(draft.read_text())
        local = np.asarray(doc["corners_en_m"]) - [pack["origin"]["e"], pack["origin"]["n"]]
        error = float(np.abs(local - np.array(corners)).max())
        assert error <= 2 / scale, error
        assert doc["vertical_datum"] == pack["origin"]["vdatum"]
        assert doc["crs"] == pack["origin"]["crs"]
        page.locator("[data-sketch-clear]").click()
        page.locator("[data-sketch-file]").set_input_files(draft)
        expect(page.locator("[data-sketch-status]")).to_contain_text("Approximate plan area")
        page.locator("#cad").click()
        page.wait_for_function("document.querySelector('#drawing').naturalWidth > 0")
        capture("canvas-cad.png")
        with page.expect_download() as export:
            page.locator("#dxf").click()
        export.value.save_as(Path(temp) / "export.dxf")
        assert (Path(temp) / "export.dxf").read_bytes() == cad
        page.locator("#yard").click()
        expect(page.locator("#drawing")).to_be_hidden()
        assert not errors, errors
        video = page.video
        ctx.close()
        video.save_as(out / "canvas-property-demo.webm")
        browser.close()
    evidence = dict(
        source_points=meta["source_points"],
        display_points=meta["display_points"],
        measured_ground_cells=int((buffers["status"] == 1).sum()),
        inferred_ground_cells=int((buffers["status"] == 2).sum()),
        paired_source_cells=pack["observations"]["paired_cells"],
        height_above_dtm_range_m=[
            float(np.nanmin(buffers["observed_height"])),
            float(np.nanmax(buffers["observed_height"])),
        ],
        cad_entities=meta["cad_entities"],
        cad_export_sha256=hashlib.sha256(cad).hexdigest(),
        max_plan_click_error_m=error,
        footprint_reopened=True,
        scan_ground_comparison=alignment,
        browser_errors=errors,
    )
    (out / "canvas-verification.json").write_text(json.dumps(evidence, indent=2) + "\n")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:4177")
    args = parser.parse_args()
    print(json.dumps(replay(args.workspace.resolve(), args.url), indent=2))
