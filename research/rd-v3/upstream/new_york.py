"""Run Slop New York at its pinned revision. No property or user data is involved."""

import contextlib
import functools
import http.server
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs/rd-v3/evidence"
CACHE = Path(os.environ.get("RD_CACHE", Path(tempfile.gettempdir()) / "slopepack-rd-v3"))
CITY_SHA = "71b7f2cc29b35c3f24cec7e1bc940ef9bc2807f6"
THREE_SHA = "1d3772857eb8970ce24b3757980c5e9d46c0d6ff"
CDN = f"https://cdn.jsdelivr.net/gh/mrdoob/three.js@{THREE_SHA}/"


@contextlib.contextmanager
def serve(folder):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=folder)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def prepare():
    CACHE.mkdir(parents=True, exist_ok=True)
    city = CACHE / "new-york"
    if not city.exists():
        subprocess.run(
            [
                "git",
                "clone",
                "--filter=blob:none",
                "--no-checkout",
                "https://github.com/mrdoob/slop-newyork.git",
                city,
            ],
            check=True,
        )
        subprocess.run(["git", "-C", city, "checkout", "--detach", CITY_SHA], check=True)
    sha = subprocess.check_output(["git", "-C", city, "rev-parse", "HEAD"], text=True).strip()
    if (
        sha != CITY_SHA
        or subprocess.check_output(["git", "-C", city, "status", "--porcelain"]).strip()
    ):
        raise ValueError("Use a clean pinned Slop New York checkout inside RD_CACHE")
    return city


def three_file(url):
    relative = url.removeprefix(CDN).split("?")[0]
    if not url.startswith(CDN) or ".." in relative or not relative.endswith(".js"):
        raise ValueError("Unexpected dependency path")
    path = CACHE / THREE_SHA / relative
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            incoming = Path(folder) / "download"
            subprocess.run(["curl", "--retry", "3", "-fsSL", url, "-o", incoming], check=True)
            incoming.replace(path)
    return path


def network(route):
    url = route.request.url
    if url.startswith(CDN):
        route.fulfill(
            path=three_file(url),
            content_type="text/javascript",
            headers={"Access-Control-Allow-Origin": "*"},
        )
    elif urlsplit(url).hostname in {"127.0.0.1", "localhost"}:
        route.continue_()
    else:
        route.abort()


def main():
    city = prepare()
    tests = subprocess.run(
        ["node", "--test", *sorted(str(p) for p in (city / "tests").glob("*.test.*"))],
        capture_output=True,
        text=True,
        cwd=city,
    )
    rows = dict(
        commit=CITY_SHA,
        threeCommit=THREE_SHA,
        upstreamTestExit=tests.returncode,
        upstreamTestSummary=tests.stdout.splitlines()[-9:],
        viewport=[1280, 720],
        console=[],
        errors=[],
    )
    with serve(city) as url, sync_playwright() as pw:
        b = pw.chromium.launch(
            channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"]
        )
        p = b.new_page(viewport={"width": 1280, "height": 720})
        p.route("**/*", network)
        rows["browser"] = b.version
        p.on("pageerror", lambda error: rows["errors"].append(str(error)))
        p.on(
            "console",
            lambda msg: (
                rows["console"].append(msg.text[:500])
                if msg.text.startswith("[init]")
                or msg.type in {"warning", "error"}
                and len(rows["console"]) < 20
                else None
            ),
        )
        t = time.monotonic()
        try:
            p.goto(url, wait_until="domcontentloaded", timeout=120000)
            p.wait_for_selector("#loading-overlay.hidden", state="attached", timeout=180000)
            rows["loadWallMsIncludingDependencyCache"] = (time.monotonic() - t) * 1000
            rows["rafIntervalsMs"] = p.evaluate("""() => new Promise(done => {
              const a=[]; let last; function frame(t){if(last!=null)a.push(t-last);last=t;
              if(a.length===90)done(a);else requestAnimationFrame(frame)}
              requestAnimationFrame(frame)})""")
            rows["gpu"] = p.evaluate(
                "async()=>{const a=await navigator.gpu.requestAdapter();"
                "return a?{vendor:a.info.vendor,architecture:a.info.architecture}:null}"
            )
            p.screenshot(path=CACHE / "upstream-local-only.png")
            rows["outcome"] = "interactive"
        except PlaywrightError as err:
            rows["outcome"] = "failed"
            rows["failure"] = str(err).splitlines()[0]
            rows["stage"] = p.locator("#loading-status").inner_text(timeout=3000)
        finally:
            b.close()
            (OUT / "slop-new-york.json").write_text(json.dumps(rows, indent=2) + "\n")
    if rows["outcome"] != "interactive" or tests.returncode:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
