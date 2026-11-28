"""Replay a deck whose centreline readout conceals ground penetration along the starting edge."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from browser import LAYOUT
from playwright.sync_api import sync_playwright
from shapely.geometry import box
from slopepack.steps.scene import compile_scene
from tests.conftest import lot as fixture
from tests.conftest import make_plane_lot
from tests.synthetic import feature, write_options

from slopepack.steps.check import check
from slopepack.steps.derive import derive
from slopepack.steps.package import package


def run(out):
    out.mkdir()
    with TemporaryDirectory() as temp:
        lot = fixture.__wrapped__(Path(temp))
        a, b = 0.4, -0.25
        make_plane_lot(lot, a=a, b=b)
        derive(lot)
        (lot.root / "exploration.json").write_text(json.dumps(LAYOUT))
        t = box(705004, 5659028, 705008, 5659030)
        tree = box(705014.5, 5659023, 705015.5, 5659024)
        write_options(
            lot.root / "options.gpkg",
            terraces=[feature(t, option="A", level_m=996, surface="bed")],
            keep=[feature(tree, kind="tree")],
        )
        check(lot)
        manual = json.loads(compile_scene(lot, lot.root / "manual", option="A").read_text())
        path = compile_scene(lot, lot.root / "extended", idea="deck", deck_depth=4)
        scene = json.loads(path.read_text())
        obj = next(x for x in scene["objects"] if x["kind"] == "deck")
        points = np.array(
            json.loads((path.parent / obj["geometry"]["path"]).read_text())["vertices"]
        )
        origin = scene["origin"]
        ground = (
            1000
            + a * (points[:, 0] + origin["e"] - 705000)
            + b * (points[:, 1] + origin["n"] - 5659000)
        )
        gap = points[:, 2] + origin["h"] - ground
        from shapely.geometry import MultiPoint

        polygon = MultiPoint(points[:, :2] + [origin["e"], origin["n"]]).convex_hull
        package(lot, viewer_html=Path("viewer/dist/index.html").resolve(), no_pdf=True)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1150, "height": 800}, offline=True)
            page.goto((lot.pack / "index.html").as_uri())
            page.get_by_role("tab", name="Explore").click()
            page.get_by_role("radio", name="Extended deck").click()
            slider = page.get_by_role("slider", name="Deck depth")
            for _ in range(8):
                slider.press("ArrowLeft")
            page.get_by_role("radio", name="Section").click()
            page.screenshot(path=out / "centreline.png")
            readout = page.locator("#explore-reading").inner_text()
            browser.close()
        result = {
            "readout": readout,
            "corner_clearances_m": gap.tolist(),
            "deck_area_m2": polygon.area,
            "overlap_known_tree_keep_m2": tree.intersection(polygon).area,
            "manual_protected_keep": [
                o["id"] for o in manual["objects"] if o["kind"] == "keep" and o["protected"]
            ],
            "exploration_protected_keep": [
                o["id"] for o in scene["objects"] if o["kind"] == "keep" and o["protected"]
            ],
            "accepted_surface_identical": manual["accepted_surface_sha256"]
            == scene["accepted_surface_sha256"],
            "scope": "deck top only, no modeled superstructure or excavation; analytic ground",
        }
        (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
