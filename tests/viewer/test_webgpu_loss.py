"""WebGPU device loss on a real WebGPU renderer, with the loss injected.

Headless Chromium cannot lose a real GPU device, and `device.destroy()` does not count as a loss:
three's WebGPUBackend returns early when `info.reason === 'destroyed'` (it is how the adapter
releases its own device), so `onLost` never fires for it. The test pins that, then injects a loss
through the renderer's own `onDeviceLost` hook (the call three's backend makes for a real
`device.lost`) and checks that recovery builds a new WebGPU adapter on the same canvas, draws with
it, and that a scene disposed during recovery is left alone.

Needs a WebGPU adapter in Chromium (`--enable-unsafe-webgpu`). Without one the test skips with
the reason; it is `optional_tool` so strict mode accepts that skip. What this does NOT show: a
real driver or GPU reset (no such loss can be produced here), and WebGPU on a phone.
"""

import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

pytestmark = [pytest.mark.viewer, pytest.mark.optional_tool]
DIST = Path(__file__).resolve().parents[2] / "viewer" / "losstest-dist"
ARGS = ["--enable-unsafe-webgpu"]

if not (DIST / "losstest.html").exists():
    if os.environ.get("CI"):
        raise RuntimeError("CI must build the viewer (npm run build) before the WebGPU loss test")
    pytest.skip(
        "viewer/losstest-dist not built (cd viewer && npm run build:losstest)",
        allow_module_level=True,
    )

sync_api = pytest.importorskip("playwright.sync_api")


def _unavailable(reason: str) -> None:
    pytest.skip(reason)


@pytest.fixture
def page():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(DIST))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(args=ARGS)
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/losstest.html")
                page.wait_for_function(
                    "window.__loss && (window.__loss.ready || window.__loss.error"
                    " || window.__loss.unavailable)"
                )
                state = page.evaluate("window.__loss")
                if state.get("unavailable"):
                    _unavailable(
                        f"no usable WebGPU in this Chromium with {ARGS}: {state['unavailable']}"
                    )
                assert state.get("error") is None, state
                yield page
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_the_page_starts_on_webgpu(page) -> None:
    assert page.evaluate("window.__loss.backend") == "webgpu"


def test_destroying_the_device_is_not_reported_as_a_loss(page) -> None:
    assert page.evaluate("window.__loss.destroyIsIgnored()") is True


def test_an_injected_loss_is_replaced_by_one_new_webgpu_adapter_that_draws(page) -> None:
    result = page.evaluate("window.__loss.injectLossAndRecover()")
    assert result["created"] == 1
    assert result["backendAfter"] == "webgpu"
    assert result["newAdapterIsNotTheOldOne"] is True
    assert result["drewWithNewAdapter"] is True


def test_a_scene_disposed_during_recovery_adopts_nothing(page) -> None:
    result = page.evaluate("window.__loss.injectLossThenDispose()")
    assert result["adopted"] == 0
    assert result["bannerAfterDispose"] is False
