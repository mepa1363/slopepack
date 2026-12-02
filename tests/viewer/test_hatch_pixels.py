"""Pixel test of the estimate hatch (legacy.ts `maskNode`) on the WebGL 2 path, software GL.

The page `viewer/hatchtest.html` renders three things with `createRenderer` (forced WebGL 2) and
`upgradeLegacy`: a hatched box, a hatched InstancedMesh (two instances) and a solid box, seen from
straight above with an orthographic camera and an unshaded clear colour of pure magenta. Each region
is the box's top face, inset a few pixels. The page counts the pixels that are exactly the clear
colour in each region (the cut-away stripes) and reports them as `window.__hatch`.

The rule cuts a surface away where fract((x+y+z)*1.6) > 0.62: a fraction of 0.38. The boxes are
1.25 high (two stripe periods), so the back face is cut in the same places as the front face and
the cut-away share of the region is the rule's own. If `maskNode` were removed, the hatched regions
would show no background and these tests would fail.
"""

import functools
import http.server
import math
import os
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.viewer
DIST = Path(__file__).resolve().parents[2] / "viewer" / "hatchtest-dist"
CUT_FRACTION = 0.38  # 1 - 0.62
TOLERANCE = 0.06  # pixel sampling on a 2 x 2 m face at 60 px/m, edges inset

if not (DIST / "hatchtest.html").exists():
    if os.environ.get("CI"):
        raise RuntimeError("CI must build the viewer (npm run build) before the hatch pixel test")
    pytest.skip(
        "viewer/hatchtest-dist not built (cd viewer && npm run build:hatchtest)",
        allow_module_level=True,
    )

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def result():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(DIST))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
            )
            page = browser.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/hatchtest.html?renderer=webgl")
            page.wait_for_function(
                "window.__hatch && (window.__hatch.ready || window.__hatch.error)"
            )
            data = page.evaluate("window.__hatch")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert errors == [], errors
    assert data.get("error") is None, data
    return data


def _share(region: dict) -> float:
    return region["background"] / region["pixels"]


def test_the_page_ran_on_webgl2(result) -> None:
    assert result["backend"] == "webgl2"


def test_hatched_box_shows_background_at_the_stripes(result) -> None:
    region = result["regions"]["hatchedBox"]
    assert 0 < region["background"] < region["pixels"]
    assert abs(_share(region) - CUT_FRACTION) <= TOLERANCE, _share(region)


def test_hatched_instances_also_show_stripes(result) -> None:
    for name in ("hatchedInstanceA", "hatchedInstanceB"):
        region = result["regions"][name]
        assert 0 < region["background"] < region["pixels"], name
        assert abs(_share(region) - CUT_FRACTION) <= TOLERANCE, (name, _share(region))


def test_solid_box_has_no_background_in_its_region(result) -> None:
    region = result["regions"]["solidBox"]
    assert region["pixels"] > 1000
    assert region["background"] == 0


# Pixel-exact: the stripes are world-anchored, not just the right share (an object-relative mask or
# a moved threshold keeps the share near 0.38 but moves the pixels). Pixel centre -> world with the
# page's camera: 60 px/m, x right, z down the screen, top face at y = +0.625.
PX_PER_M, WIDTH, HEIGHT, TOP_Y = 60, 720, 240, 0.625


def _expected_cut(px: int, py: int) -> bool:
    x = (px + 0.5 - WIDTH / 2) / PX_PER_M
    z = (py + 0.5 - HEIGHT / 2) / PX_PER_M
    value = (x + TOP_Y + z) * 1.6
    return value - math.floor(value) > 0.62


@pytest.mark.parametrize("name", ["hatchedBox", "hatchedInstanceA", "hatchedInstanceB"])
def test_the_stripes_sit_where_the_world_space_rule_puts_them(result, name) -> None:
    region = result["regions"][name]
    same = total = 0
    for dy, row in enumerate(region["rows"]):
        for dx, cell in enumerate(row):
            total += 1
            same += (cell == "1") == _expected_cut(region["left"] + dx, region["top"] + dy)
    assert total == region["pixels"]
    assert same / total >= 0.99, (name, same / total)
