"""Drive placement on the public DTM and independently intersect the accepted 12 m² footprint."""

import json
import struct
from pathlib import Path

import numpy as np
from journey import OUT, URL
from playwright.sync_api import sync_playwright
from shapely.geometry import Point, Polygon

scene = Path(__file__).resolve().parents[2] / "calgary-fusion/scenes/nose"
data = (scene / "01-terrain.glb").read_bytes()
length = struct.unpack_from("<I", data, 12)[0]
doc = json.loads(data[20 : 20 + length])
raw = data[28 + length :]
assert doc["nodes"] == [
    {"extras": {"object_id": "ground-hrdem"}, "mesh": 0, "name": "ground-hrdem"}
]
vertices = np.frombuffer(raw, "<f4", count=4800).reshape(-1, 3)
indices = np.frombuffer(raw, "<u4", offset=doc["bufferViews"][1]["byteOffset"]).reshape(-1, 3)
faces = []
for ids in indices:
    v = vertices[ids].astype(float)
    xy = np.column_stack([v[:, 0], -v[:, 2]])
    plane = np.linalg.solve(np.column_stack([xy, np.ones(3)]), v[:, 1])
    faces.append((Polygon(xy), plane))


def ground(x, y):
    point = Point(x, y)
    return next(float(p @ [x, y, 1]) for t, p in faces if t.covers(point))


with sync_playwright() as pw:
    browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1100, "height": 820})
    page.goto(URL + "/park.html")
    page.wait_for_function("window.parkTrial?.triangles===3042")

    def click_at(x, y):
        screen = page.evaluate("([x,y,z])=>parkTrial.screen(x,y,z)", [x, y, ground(x, y)])
        page.mouse.click(*screen)
        return page.evaluate("parkTrial.selection()")

    full = click_at(2, -1.5)
    poly = Polygon(full["footprint"])
    patches = [(tri.intersection(poly), plane) for tri, plane in faces if tri.intersects(poly)]
    polygons = [(g, plane) for g, plane in patches if g.area > 0]
    area = sum(g.area for g, _ in polygons)
    maximum = max(float(p @ [x, y, 1]) for g, p in polygons for x, y in g.exterior.coords)
    reference_top = 1223 + maximum + 0.30 + 0.12
    assert abs(area - full["coveredAreaM2"]) < 1e-7 and abs(area - 12) < 1e-7
    assert abs(reference_top - full["topCGVD2013M"]) < 1e-7
    page.screenshot(path=OUT / "park-placement.jpg", quality=88)
    edge = click_at(19, 1.0)
    assert 0 < edge["coveredAreaM2"] < 12 and "topCGVD2013M" not in edge
    page.screenshot(path=OUT / "park-withheld.jpg", quality=86)
    page.locator("#clear").click()
    assert page.evaluate("parkTrial.selection()") is None
    (OUT / "park.json").write_text(
        json.dumps(
            dict(
                supported=full,
                partial=edge,
                independent_area_m2=area,
                independent_top_CGVD2013_m=reference_top,
                source_triangles=len(indices),
                source_observation="DTM mesh; field accuracy unverified",
            ),
            indent=2,
        )
        + "\n"
    )
