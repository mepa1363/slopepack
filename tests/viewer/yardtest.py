"""Helper for the Yard Designer pixel tests: runs one case of `viewer/yardtest.html` in headless
Chromium (software GL, forced to the WebGL 2 backend) and returns `window.__yardtest`.

Headless here cannot run WebGPU (ADR 0029, device-loss follow-up), so every pixel test uses
`?renderer=webgl`. Hardware numbers are never taken from this page.
"""

import functools
import http.server
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

DIST = Path(__file__).resolve().parents[2] / "viewer" / "yardtest-dist"


def require_built() -> None:
    """Skip when the page is not built, except under CI, where that is an error."""
    if (DIST / "yardtest.html").exists():
        return
    if os.environ.get("CI"):
        raise RuntimeError("CI must build the viewer (npm run build) before the yard pixel tests")
    pytest.skip(
        "viewer/yardtest-dist not built (cd viewer && npm run build:yardtest)",
        allow_module_level=True,
    )


def run_case(
    case: str,
    query: str = "",
    viewport: tuple[int, int] = (720, 480),
    dist: Path | None = None,
    actions: Callable[[Any], None] | None = None,
) -> dict[str, Any]:
    """Run one case. `actions(page)` runs once the case is ready; the result then carries the
    URLs the page requested before it (`requests_at_ready`) and in all (`requests`)."""
    sync_api = pytest.importorskip("playwright.sync_api")
    root = dist or DIST

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
            )
            page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            requests: list[str] = []
            page.on("request", lambda r: requests.append(r.url))
            url = (
                f"http://127.0.0.1:{server.server_port}/yardtest.html"
                f"?renderer=webgl&case={case}&w={viewport[0]}&h={viewport[1]}"
            )
            page.goto(url + (f"&{query}" if query else ""))
            page.wait_for_function(
                "window.__yardtest && (window.__yardtest.ready || window.__yardtest.error)",
                timeout=60_000,
            )
            at_ready = list(requests)
            if actions is not None:
                actions(page)
            data = page.evaluate("window.__yardtest")
            data["requests_at_ready"] = at_ready
            data["requests"] = list(requests)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert errors == [], errors
    assert data.get("error") is None, data
    return data
