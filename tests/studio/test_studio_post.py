"""M2-14: Studio draws through the post pipeline (GTAO, ink), loaded after the first frame."""

import json

import pytest
import rasterio
from playwright.sync_api import expect, sync_playwright
from tests.conftest import make_ramp_cog
from tests.studio.test_accessibility import DIST, _built_site, _serve, studio  # noqa: F401

pytestmark = pytest.mark.viewer

LOW_MEMORY = "Object.defineProperty(Navigator.prototype, 'deviceMemory', {get: () => 2})"


@pytest.fixture
def open_studio(tmp_path, monkeypatch):
    """A factory: open the synthetic lot with a query string and a hook run before navigation."""
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    with rasterio.open(tile, "r+") as raster:
        raster.write(raster.read(1) * 0 + 1000.0, 1)
    with _serve(tmp_path / "lots", monkeypatch, tile) as server, sync_playwright() as runtime:
        pages = []

        def open_(query="", before_goto=None):
            page = _built_site(runtime, server, query, before_goto)
            pages.append(page)
            return page

        yield open_
        for page in pages:
            page.context.browser.close()


def _canvas(page):
    return page.locator("canvas.three-map[data-frames]")


def _drag(page, canvas):
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 100, box["y"] + box["height"] / 2 + 30, steps=6)
    page.mouse.up()


def test_post_loads_after_the_first_frame_with_gtao_and_ink_on_medium(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _canvas(page)
    expect(canvas).to_have_attribute("data-tier", "medium", timeout=20_000)
    expect(canvas).to_have_attribute("data-post", "gtao+outline", timeout=30_000)
    assert int(canvas.get_attribute("data-post-from")) >= 2  # the first frame was drawn without it
    assert canvas.get_attribute("data-post-camera") == "PerspectiveCamera"
    frames = int(canvas.get_attribute("data-frames"))
    _drag(page, canvas)
    page.wait_for_function(
        "(n) => +document.querySelector('canvas.three-map').dataset.frames > n", arg=frames
    )
    assert canvas.get_attribute("data-post") == "gtao+outline"


def test_low_tier_draws_the_outline_without_gtao(open_studio):
    page = open_studio(before_goto=lambda p: p.add_init_script(LOW_MEMORY))
    canvas = _canvas(page)
    expect(canvas).to_have_attribute("data-tier", "low", timeout=20_000)
    expect(canvas).to_have_attribute("data-post", "outline", timeout=30_000)


def test_from_above_rebuilds_post_for_the_orthographic_camera(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _canvas(page)
    expect(canvas).to_have_attribute("data-camera-rig", "ready", timeout=30_000)
    expect(canvas).to_have_attribute("data-post", "gtao+outline", timeout=30_000)
    group = page.get_by_role("group", name="Camera")
    group.get_by_role("button", name="From above").click()
    expect(canvas).to_have_attribute("data-post-camera", "OrthographicCamera", timeout=10_000)
    expect(canvas).to_have_attribute("data-post", "gtao+outline")
    group.get_by_role("button", name="Look around").click()
    expect(canvas).to_have_attribute("data-post-camera", "PerspectiveCamera", timeout=10_000)


@pytest.mark.parametrize("studio", ["?renderer=webgl"], indirect=True)
def test_post_is_rebuilt_on_the_recovered_renderer(studio):  # noqa: F811
    page, _server, _tmp = studio
    canvas = _canvas(page)
    expect(canvas).to_have_attribute("data-camera-rig", "ready", timeout=30_000)
    expect(canvas).to_have_attribute("data-post", "gtao+outline", timeout=30_000)
    builds = int(canvas.get_attribute("data-post-builds"))
    generation = int(canvas.get_attribute("data-post-adapter") or 0)
    page.evaluate(
        """() => {
          const c = document.querySelector('canvas.three-map');
          const gl = c.getContext('webgl2') ?? c.getContext('webgl');
          window.__lose = gl.getExtension('WEBGL_lose_context');
          window.__lose.loseContext();
        }"""
    )
    expect(page.locator(".webgl-failure")).to_have_count(1)
    page.evaluate("window.__lose.restoreContext()")
    expect(page.locator(".webgl-failure")).to_have_count(0)
    page.wait_for_function(
        "(n) => +document.querySelector('canvas.three-map').dataset.postBuilds > n", arg=builds
    )
    expect(canvas).to_have_attribute("data-post", "gtao+outline")
    adopted = int(canvas.get_attribute("data-post-adapter"))
    assert adopted == generation + 1  # a new renderer was adopted


def test_a_post_chunk_that_fails_to_load_falls_back_to_plain_rendering(open_studio):
    manifest = json.loads((DIST / ".vite" / "manifest.json").read_text())
    chunk = manifest["src/yard/render/post.ts"]["file"]
    errors: list[str] = []

    def hook(page):
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.route(f"**/{chunk}", lambda route: route.abort())

    page = open_studio(before_goto=hook)
    canvas = _canvas(page)
    expect(canvas).to_have_attribute("data-post", "failed", timeout=30_000)
    frames = int(canvas.get_attribute("data-frames"))
    _drag(page, canvas)
    page.wait_for_function(
        "(n) => +document.querySelector('canvas.three-map').dataset.frames > n", arg=frames
    )
    assert any("post-processing is unavailable" in e for e in errors), errors
