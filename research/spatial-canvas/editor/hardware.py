"""Reference laptop trials, native Metal through Chrome. Run separately from other benchmarks."""

import json
import subprocess
import time

from journey import OUT, URL, bench, click, state, wait
from playwright.sync_api import sync_playwright


def boards(b):
    ctx = b.new_context(viewport={"width": 1160, "height": 780})
    p = ctx.new_page()
    p.goto(URL)
    wait(p)
    measurements = {}
    for engine, cls in [("Excalidraw", ".excalidraw"), ("tldraw", ".tl-container")]:
        click(p, "#view3d")
        s = state(p)
        t = time.perf_counter()
        click(p, "#board")
        if engine == "tldraw":
            t = time.perf_counter()
            p.locator("#boardEngine").select_option(engine)
        p.wait_for_selector(cls)
        p.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        dt = (time.perf_counter() - t) * 1e3
        p.mouse.move(300, 320)
        p.mouse.wheel(120, -180)
        p.wait_for_timeout(120)
        assert state(p) == s
        measurements[engine] = {
            "local_mount_to_two_frames_ms": dt,
            "world_state_unchanged_after_wheel": True,
            "live_site_canvas_visible": p.locator("#world").is_visible(),
        }
    ctx.close()
    return measurements


with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"])
    results = {
        "browser": b.version,
        "hardware": subprocess.check_output(["sysctl", "-n", "hw.model"], text=True).strip(),
        "os": subprocess.check_output(["sw_vers", "-productVersion"], text=True).strip(),
        "trials": [bench(b) for _ in range(3)],
        "boards": boards(b),
    }
    (OUT / "hardware.json").write_text(json.dumps(results, indent=2) + "\n")
    print(results)
    b.close()
