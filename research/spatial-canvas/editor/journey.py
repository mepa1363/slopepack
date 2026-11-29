"""Drive Chromium through both running Vite servers with Python Playwright."""

import json
import os
import statistics
import subprocess
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

OUT = Path(__file__).parent / "evidence"
OUT.mkdir(exist_ok=True)
URL = os.environ.get("CANVAS_URL", "http://127.0.0.1:4177")


def click(p, selector):
    p.locator(selector).click()


def state(p):
    return p.evaluate("canvasLab.state()")


def screen(p, xyz):
    return p.evaluate("p=>canvasLab.screen(p)", xyz)


def drag(p, vertices, steps=8):
    p.mouse.move(*vertices[0])
    p.mouse.down()
    for x, y in vertices[1:]:
        p.mouse.move(x, y, steps=steps)
    p.mouse.up()


def wait(p):
    p.wait_for_function("window.canvasLab?.readyMs")


def fixture_poly(p, points):
    return [screen(p, [x, y, 0.12 * x]) for x, y in points]


def snap(p, name):
    p.screenshot(path=OUT / (name + ".jpg"), quality=82)


def dist(profile):
    s = sorted(profile)
    return (
        {
            "n": len(s),
            "median_ms": statistics.median(s),
            "p95_ms": s[min(len(s) - 1, int(0.95 * len(s)))],
        }
        if s
        else None
    )


def desktop(browser):
    ctx = browser.new_context(
        viewport={"width": 1160, "height": 780},
        record_video_dir=str(OUT / "temp"),
        record_video_size={"width": 1024, "height": 688},
    )
    page = ctx.new_page()
    errors = []
    tasks = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(URL)
    wait(page)
    snap(page, "original")
    load = page.evaluate("canvasLab.readyMs")
    click(page, "#map")
    frame = page.frame_locator("#atlas")
    page.wait_for_function("document.querySelector('#atlas').contentWindow?.mapStudy?.ready")
    frame.locator("#district").click()
    page.wait_for_timeout(500)
    snap(page, "district")
    frame.locator("#site").click()
    page.wait_for_timeout(350)
    tasks.append("orient on local map")
    click(page, "#view3d")
    click(page, "[data-camera=top]")
    # Empty space above the left corner of terrain.
    b = page.locator("#world").bounding_box()
    drag(page, [(b["x"] + 8, b["y"] + 76), (b["x"] + 25, b["y"] + 87)])
    assert page.locator("[data-convert=deck]").is_disabled()
    click(page, "[data-convert=note]")
    assert state(page)["objects"] == []
    tasks.append("reject empty-space object and keep unresolved note")
    click(page, "#snap")
    deck = [[0, -3], [4, -3], [4, 0], [0, 0], [0, -3]]
    drag(page, fixture_poly(page, deck))
    click(page, "[data-convert=deck]")
    assert state(page)["objects"][0]["points"] == deck[:-1], state(page)["objects"]
    page.locator("#level").fill("0.9")
    page.locator("#level").press("Tab")
    assert state(page)["objects"][0]["level"] == 0.9
    tasks.append("sketch, interpret and raise a level deck")
    drag(page, fixture_poly(page, [[4, -2], [7, -2], [8, -5]]))
    click(page, "[data-convert=path]")
    assert state(page)["objects"][-1]["kind"] == "path"
    tasks.append("sketch and confirm a ground path")
    click(page, "#bench")
    page.mouse.click(*fixture_poly(page, [[2, 2]])[0])
    click(page, "#accept")
    original = state(page)
    assert len(original["objects"]) == 3
    click(page, "#undo")
    assert len(state(page)["objects"]) == 2
    click(page, "#redo")
    assert state(page) == original
    tasks.append("place and undo/redo bench")
    click(page, "#correct")
    assert state(page)["review"]["status"] == "reviewed inference"
    click(page, "[data-camera=oblique]")
    snap(page, "oblique")
    for cam in ["eye", "reverse", "top"]:
        click(page, f"[data-camera={cam}]")
        snap(page, cam)
    click(page, "[data-camera=oblique]")
    hybrid = {}
    for m in ["points", "splat", "hybrid", "misregistered"]:
        page.locator("#appearance").select_option(m)
        page.wait_for_function(
            "m=>document.querySelector('#message').textContent.includes("
            "m==='misregistered'?'Showing mesh':m+' appearance')",
            arg=m,
            timeout=20000,
        )
        page.wait_for_timeout(300)
        hybrid[m] = page.locator("#message").inner_text()
        snap(page, m)
    original = state(page)
    click(page, "#branch")
    page.wait_for_selector(".excalidraw")
    page.wait_for_timeout(600)
    snap(page, "board")
    click(page, "#cards button:last-child")
    assert state(page)["parent"] == "original"
    click(page, "#generate")
    page.wait_for_selector(".imagePair")
    click(page, "#objects button:first-child")
    click(page, "#east")
    assert "Stale" in page.locator("#renders").inner_text()
    click(page, "#generate")
    page.wait_for_function("document.querySelector('#renders').innerText.includes('Current saved')")
    tasks.append("branch on board, render, move, detect stale output and regenerate")
    exact = state(page)
    page.reload()
    wait(page)
    assert state(page) == exact
    click(page, "#board")
    click(page, "#cards button:first-child")
    assert state(page) == original
    tasks.append("reload preserves exact geometry and original branch")
    click(page, "#board")
    page.locator("#boardEngine").select_option("tldraw")
    try:
        page.wait_for_selector(".tl-container", timeout=15000)
        page.wait_for_timeout(800)
        snap(page, "tldraw")
        tl = True
    except PlaywrightError as e:
        tl = str(e)
    video = page.video
    ctx.close()
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(video.path()),
            "-vf",
            "setpts=0.5*PTS,fps=15",
            "-an",
            "-c:v",
            "libvpx-vp9",
            "-crf",
            "36",
            "-b:v",
            "0",
            "-cpu-used",
            "5",
            str(OUT / "workflow.webm"),
        ],
        check=True,
    )
    video.delete()
    return {
        "tasks": tasks,
        "initial_usable_ms": load,
        "appearance_messages": hybrid,
        "errors": errors,
        "tldraw_mounted": tl,
    }


def bench(browser):
    p = browser.new_page(viewport={"width": 1160, "height": 780})
    p.goto(URL)
    wait(p)
    load = p.evaluate("canvasLab.readyMs")
    click(p, "[data-camera=top]")
    p.evaluate("canvasLab.resetMetrics()")
    for _ in range(4):
        drag(p, fixture_poly(p, [[0, -2], [3, -2], [3, 1], [0, 1], [0, -2]]), steps=14)
        click(p, "[data-convert=deck]")
    assert len(state(p)["objects"]) == 4
    p.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    observations = p.evaluate("canvasLab.metrics()")
    gpu = p.evaluate(
        """()=>{const gl=document.querySelector('canvas').getContext('webgl2');
        const x=gl.getExtension('WEBGL_debug_renderer_info');
        return x?gl.getParameter(x.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)}"""
    )
    p.close()
    frames = observations["intervals"][1:]
    return {
        "initial_usable_ms": load,
        "conditions": "localhost, headless, no video, 4 actual pointer gestures",
        "gpu": gpu,
        "fps_frames_per_elapsed": 1000 * len(frames) / sum(frames),
        "worst_frame_ms": max(frames),
        "frame_intervals": dist(frames),
        "pointer_event_to_post_render": dist(observations["feedback"]),
        "scene": observations["render"],
    }


def touch(browser):
    c = browser.new_context(
        viewport={"width": 390, "height": 844},
        has_touch=True,
        is_mobile=True,
        device_scale_factor=1,
    )
    p = c.new_page()
    p.goto(URL)
    wait(p)
    click(p, "[data-camera=top]")
    cdp = c.new_cdp_session(p)
    xy = fixture_poly(p, [[0, -3], [4, -3], [4, 0], [0, 0], [0, -3]])

    def point(v, i=1):
        return {"x": v[0], "y": v[1], "id": i}

    def send(event, pts):
        cdp.send("Input.dispatchTouchEvent", {"type": event, "touchPoints": pts})

    send("touchStart", [point(xy[0])])
    for v in xy[1:]:
        send("touchMove", [point(v)])
    send("touchEnd", [])
    click(p, "[data-convert=deck]")
    assert len(state(p)["objects"]) == 1
    send("touchStart", [point(xy[0])])
    send("touchStart", [point(xy[0]), point(xy[1], 2)])
    send("touchMove", [point(xy[2]), point(xy[3], 2)])
    send("touchEnd", [])
    assert state(p)["strokes"].__len__() == 1
    snap(p, "touch")
    c.close()
    return {
        "emulated": "Chromium CDP, 390×844, 2 touch points",
        "deck_committed": True,
        "second_finger_cancelled_ink": True,
    }


if __name__ == "__main__":
    with sync_playwright() as runner:
        b = runner.chromium.launch(args=["--enable-unsafe-swiftshader"])
        results = {
            "browser": b.version,
            "machine": subprocess.check_output(["uname", "-m"], text=True).strip(),
        }
        for name, fn in [("desktop", desktop), ("benchmark", bench), ("touch", touch)]:
            try:
                results[name] = fn(b)
            except Exception as e:  # noqa: BLE001 - record each independent trial before failing
                results[name] = {"failure": repr(e)}
                print(name, repr(e), flush=True)
            (OUT / "journey.json").write_text(json.dumps(results, indent=2) + "\n")
        b.close()
    print(json.dumps(results, indent=2))
    if any(isinstance(x, dict) and "failure" in x for x in results.values()):
        raise SystemExit(1)
