"""Exercise actual mask correction/rejection/recovery and map visibility/picking."""

import argparse
import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--origin", default="http://127.0.0.1:4367")
args = parser.parse_args()
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", args=["--use-angle=metal"])
    page = browser.new_page(viewport={"width": 1000, "height": 660})
    page.goto(args.origin + "/?study=review")
    page.wait_for_function("window.studyResult?.ready")

    def snapshot():
        return page.evaluate("semanticReview()")

    initial = snapshot()
    box = page.locator("#maskReview").bounding_box()
    page.select_option("#brush", "cut")
    tick = time.perf_counter()

    def move(x, y):
        page.mouse.move(
            box["x"] + box["width"] * x / 256, box["y"] + box["height"] * y / 256, steps=5
        )

    move(158, 60)
    page.mouse.down()
    move(209, 60)
    page.mouse.up()
    edited = snapshot()
    assert edited["mask"] != initial["mask"] and not edited["locked"]
    split_done = time.perf_counter()
    # Re-join the split crown with a short additive stroke across its cut.
    page.select_option("#brush", "add")
    move(185, 54)
    page.mouse.down()
    move(185, 66)
    page.mouse.up()
    joined = snapshot()
    join_done = time.perf_counter()
    page.click("#approve")
    approved = snapshot()
    assert not approved["locked"]
    page.screenshot(path=ROOT / "evidence/review.jpg", quality=88)
    page.click("#reject")
    assert snapshot()["review"] == "rejected"
    for _ in range(4):
        page.click("#revert")
    assert snapshot() == initial
    from scipy.ndimage import label

    def components(mask):
        return int(label(np.array(mask).reshape(256, 256))[1])

    assert components(joined["mask"]) < components(edited["mask"])
    result = dict(
        case="scripted split and re-join of inferred NAIP canopy, accept, reject, undo all",
        edited_pixels=sum(x != y for x, y in zip(edited["mask"], initial["mask"], strict=True)),
        original_components=components(initial["mask"]),
        edited_components=components(edited["mask"]),
        joined_components=components(joined["mask"]),
        split_scripted_s=split_done - tick,
        join_scripted_s=join_done - split_done,
        elapsed_scripted_s=time.perf_counter() - tick,
        human_seconds=None,
        restored_exact=True,
        original_source=initial["source"],
        accepted_state=approved["review"],
        locked=approved["locked"],
    )
    from rasterio.features import shapes
    from rasterio.transform import Affine
    from shapely.geometry import mapping, shape

    source = json.loads((ROOT / "public/aerial-source.json").read_text())
    mask = np.array(approved["mask"], dtype="uint8").reshape(256, 256)
    features = []
    for geom, _ in shapes(mask, mask=mask.astype(bool), transform=Affine(*source["transform"])):
        poly = shape(geom).simplify(0.6, preserve_topology=True)
        assert poly.is_valid and poly.area > 0
        features.append(
            dict(
                type="Feature",
                geometry=mapping(poly),
                properties=dict(
                    source=source["item"],
                    acquired=source["date"],
                    suggestion=approved["name"],
                    review=approved["review"],
                    promotion="inferred-only",
                    elevation=None,
                ),
            )
        )
    (ROOT / "evidence/reviewed-canopy.json").write_text(
        json.dumps(dict(crs=source["crs"], features=features), indent=2) + "\n"
    )
    result["validated_review_polygons"] = len(features)
    page.goto(args.origin + "/?study=map5")
    page.wait_for_function("window.studyResult?.ready")
    page.wait_for_timeout(400)
    # A jumpTo triggers a new shared-context render even after MapLibre becomes idle.
    page.evaluate("mapStudy.changeZoom(19)")
    page.wait_for_timeout(650)
    screenshot = page.screenshot(path=ROOT / "evidence/map5.jpg", quality=88)
    rgb = np.asarray(Image.open(io.BytesIO(screenshot)))
    interior = rgb[105:540, 100:900, :3].astype(float)
    bg = np.median(interior[:20, :20], axis=(0, 1))
    changed = np.linalg.norm(interior - bg, axis=2) > 25
    result["og_map_render"] = dict(
        zoom=19, foreground_pixels=int(changed.sum()), pixels_inspected=changed.size
    )
    assert changed.sum() > 100
    page.goto(args.origin + "/?study=lidar")
    page.wait_for_function("window.studyResult?.ready")
    page.wait_for_timeout(800)
    page.mouse.move(500, 315)
    page.wait_for_timeout(300)
    result["point_hover"] = page.locator("body").inner_text()[-900:]
    (ROOT / "evidence/review.json").write_text(json.dumps(result, indent=2) + "\n")
    page.goto(args.origin + "/?study=park")
    page.wait_for_function("window.studyResult?.ready")
    page.wait_for_timeout(600)
    page.screenshot(path=ROOT / "evidence/park.jpg", quality=88)
    browser.close()
