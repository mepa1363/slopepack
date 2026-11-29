"""Exercise the integrated homeowner canvas. Each browser context starts with empty storage."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "evidence"
FIXTURE = json.loads((ROOT.parent / "benchmark.json").read_text())
URL = os.environ.get("CANVAS_URL", "http://127.0.0.1:4277").rstrip("/")


def load(p, site="moderate"):
    p.goto(f"{URL}/?study=v3&site={site}")
    p.wait_for_function("window.canvasLab?.study?.settings")
    p.evaluate("canvasLab.study.ready")


def state(p):
    return p.evaluate("canvasLab.state()")


def identity(p):
    return p.evaluate("canvasLab.study.hash()")


def click(p, s):
    p.locator(s).click()


def sketch(p, points, kind, slope=0.12):
    xy = p.evaluate(
        "args=>args.points.map(([e,n])=>canvasLab.screen([e,n,e*args.slope]))",
        dict(points=points, slope=slope),
    )
    drag(p, xy)
    click(p, f'[data-convert="{kind}"]')


def drag(p, xy):
    p.mouse.move(*xy[0])
    p.mouse.down()
    for q in xy[1:]:
        p.mouse.move(*q, steps=8)
    p.mouse.up()


def shot(p, name):
    p.screenshot(path=OUT / f"{name}.jpg", quality=85)


def journey(b, temp):
    ctx = b.new_context(
        viewport={"width": 1280, "height": 820}, device_scale_factor=1, record_video_dir=temp
    )
    p = ctx.new_page()
    errors = []
    p.on("pageerror", lambda error: errors.append(str(error)))
    tasks = []

    def task(name, fn):
        start = time.monotonic()
        fn()
        tasks.append(
            {
                "task": name,
                "completed": True,
                "script_elapsed_s": round(time.monotonic() - start, 3),
            }
        )

    load(p)
    assert identity(p) == FIXTURE["sites"]["moderate"]["revisionHash"]
    assert p.evaluate("canvasLab.study.siteHash") == FIXTURE["sites"]["moderate"]["siteHash"]
    shot(p, "shared-orbit")
    task("inspect source confidence", lambda: click(p, "#studySources summary"))
    click(p, "#map")
    p.wait_for_function("document.querySelector('#atlas').contentWindow?.mapStudy?.ready")
    f = next(f for f in p.frames if "/context/" in f.url)
    click(f, "#district")
    p.wait_for_timeout(350)
    click(f, "#site")
    click(p, "#view3d")
    click(p, "[data-camera=top]")
    box = p.locator("#world").bounding_box()
    drag(p, [(box["x"] + 8, box["y"] + 78), (box["x"] + 26, box["y"] + 91)])
    assert p.locator("[data-convert=deck]").is_disabled()
    click(p, "#discard")
    click(p, "#snap")
    ring = [[-2, 0.5], [1, 0.5], [1, 3.5], [-2, 3.5], [-2, 0.5]]
    task("draw and confirm deck", lambda: sketch(p, ring, "deck"))
    deck = state(p)["objects"][-1]
    drawn_samples = len(state(p)["strokes"][-1]["samples"])
    assert deck["points"] == ring[:-1], deck

    def height_material():
        p.locator("#level").fill("0.8")
        p.locator("#level").press("Tab")
        click(p, "#material")
        item = state(p)["objects"][-1]
        assert item["level"] == 0.8 and item["material"] == "gravel"

    task("adjust deck elevation and material", height_material)
    task("mark a tree for preservation", lambda: click(p, "#treeNote"))
    assert any(st.get("id") == "preserve-tree-a" for st in state(p)["strokes"])
    click(p, "#studySources summary")
    click(p, "#treads")
    tread_ids = [o["id"] for o in state(p)["objects"] if o["source"] == "conceptual access tread"]
    assert tread_ids
    click(p, "#walk")
    progress = []
    for _ in range(len(tread_ids) + 8):
        p.keyboard.press("ArrowUp")
        p.wait_for_timeout(55)
        pos = p.evaluate("canvasLab.study.position")
        progress.append(pos)
        if pos["surface"] == deck["id"]:
            break
    assert progress[-1]["surface"] == deck["id"], progress
    shot(p, "walk-deck")
    p.keyboard.press("Escape")
    click(p, "[data-camera=top]")
    click(p, "#sketch")
    task("draw and confirm path", lambda: sketch(p, [[-3, -7], [0, -7], [2, -5]], "path"))
    assert state(p)["objects"][-1]["kind"] == "path"
    click(p, "#objects button:nth-child(4)")

    def move_bench():
        initial = next(o for o in state(p)["objects"] if o["id"] == "bench-1")
        click(p, "#east")
        moved = identity(p)
        assert next(o for o in state(p)["objects"] if o["id"] == "bench-1")["points"] == [
            [initial["points"][0][0] + 1, initial["points"][0][1]]
        ]
        click(p, "#undo")
        click(p, "#redo")
        assert identity(p) == moved

    task("move furniture and undo/redo", move_bench)
    click(p, "#agent")
    before = identity(p)
    assert p.locator("#accept").is_visible()
    click(p, "#accept")
    assert identity(p) != before
    click(p, "#correct")
    click(p, "[data-camera=oblique]")
    original = identity(p)
    ref_hashes = {}
    point_evidence = None
    for mode in ["mesh", "points", "splat", "hybrid", "splat-rejected", "misregistered"]:
        p.locator("#appearance").select_option(mode)
        p.wait_for_function(
            "s=>document.querySelector('#message').innerText.includes(s)",
            arg="Showing mesh"
            if mode in ("splat-rejected", "misregistered")
            else mode + " appearance",
        )
        assert identity(p) == original
        if mode == "points":
            point_evidence = p.evaluate("canvasLab.study.pointsReceipt()")
            expected = json.loads((ROOT.parent / "reconstruction/observations.json").read_text())
            record = expected["sites"]["moderate"]["registeredPoints"]
            assert point_evidence["count"] == record["count"]
            assert point_evidence["contentHash"] == record["contentHash"]
            assert point_evidence["sourceHash"] == record["sourceHash"]
            low, high = point_evidence["groundResidualRangeM"]
            assert low < -0.001 and high > 0.001
            shot(p, "registered-returns")
        if mode == "misregistered":
            assert "WS2 shifted returns" in p.locator("#message").inner_text()
            assert p.locator("#appearance").input_value() == "mesh"
            shot(p, "rejected-registration")
        if mode == "splat-rejected":
            assert "Legacy splat fixture" in p.locator("#message").inner_text()
        click(p, "#generate")
        p.wait_for_function("document.querySelector('#message').textContent.includes('mock saved')")
        with p.expect_download() as download:
            click(p, "#saveView")
        with ZipFile(download.value.path()) as bundle:
            receipt = json.loads(bundle.read("render.json"))
            digest = hashlib.sha256(bundle.read("view.jpg")).hexdigest()
            assert digest == receipt["passes"][0]["sha256"]
            assert receipt["request"]["revisionHash"] == original
            assert "Mesh-only reference" in receipt["warnings"][0]
        ref_hashes[mode] = digest
    assert len(set(ref_hashes.values())) == 1, ref_hashes

    def branch():
        click(p, "#branch")
        p.wait_for_selector(".excalidraw")
        click(p, "#cards button:last-child")
        assert state(p)["parent"] == "original"

    task("branch via board", branch)
    branch_hash = identity(p)
    assert branch_hash != original
    p.locator("#tier").select_option("L3")
    p.wait_for_function("canvasLab.study.settings.tier==='L3'")
    for name in ["morning", "evening"]:
        p.locator("#sun").select_option(name)
        p.wait_for_function(
            "s=>canvasLab.study.settings.lighting.instant.includes(s)",
            arg="08:00:00" if name == "morning" else "19:00:00",
        )
        shot(p, "branch-" + name)
        assert identity(p) == branch_hash
    click(p, "#generate")
    p.wait_for_selector(".imagePair")
    click(p, "#objects button:first-child")
    click(p, "#east")
    assert "Stale" in p.locator("#renders").inner_text()
    click(p, "#generate")
    p.wait_for_function("document.querySelector('#renders').innerText.includes('Current')")
    final = identity(p)
    with p.expect_download() as event:
        click(p, "#saveView")
    with ZipFile(event.value.path()) as bundle:
        receipt = json.loads(bundle.read("render.json"))
        assert receipt["request"]["revisionHash"] == final
        jpeg = bundle.read("view.jpg")
        assert receipt["passes"][0]["sha256"] == hashlib.sha256(jpeg).hexdigest()
        (OUT / "view.jpg").write_bytes(jpeg)
        (OUT / "render.json").write_text(json.dumps(receipt, indent=2) + "\n")
    load(p)
    assert identity(p) == final

    def original_branch():
        click(p, "#board")
        p.wait_for_selector(".excalidraw")
        click(p, "#cards button:first-child")
        assert identity(p) == original

    task("reopen original revision", original_branch)
    assert not errors, errors
    vid = p.video
    ctx.close()
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(vid.path()),
            "-vf",
            "fps=15",
            "-c:v",
            "libvpx-vp9",
            "-crf",
            "35",
            "-b:v",
            "0",
            "-cpu-used",
            "6",
            str(OUT / "homeowner.webm"),
        ],
        check=True,
    )
    return dict(
        tasks=tasks,
        meshReferenceHashes=ref_hashes,
        registeredSource=point_evidence,
        originalHash=original,
        branchHash=branch_hash,
        reloadedHash=final,
        walkTrace=progress,
        pageErrors=errors,
        rawStrokeSamples=drawn_samples,
        cohort="single scripted proxy; recorded wall-clock includes browser/automation waits",
    )


def modes(b):
    ring = [[0, -3], [4, -3], [4, 0], [0, 0], [0, -3]]
    rows = []
    for mode in ["plan", "direct-3d", "live-board", "geographic"]:
        p = b.new_page(viewport={"width": 1280, "height": 820}, device_scale_factor=1)
        load(p)
        before = state(p)
        start = time.monotonic()
        if mode == "live-board":
            click(p, "#board")
            p.wait_for_selector(".excalidraw")
            click(p, "#embed")
        if mode == "geographic":
            click(p, "#map")
            p.wait_for_function("document.querySelector('#atlas').contentWindow?.mapStudy?.ready")
            f = next(f for f in p.frames if "/context/" in f.url)
            click(f, "#draw")
            p.wait_for_timeout(200)
            shift = p.locator("#atlas").bounding_box()
            xy = f.evaluate(
                "points=>{const s=mapStudy, r=s.map.getCanvas().getBoundingClientRect(); "
                "return points.map(p=>{const q=s.map.project(s.toGeo(p));"
                "return [r.x+q.x,r.y+q.y]})}",
                ring,
            )
            drag(p, [(q[0] + shift["x"], q[1] + shift["y"]) for q in xy])
            click(f, "#attach")
            p.locator("#attach").wait_for()
            assert state(p) == before
            click(p, "#attach")
            click(p, "#view3d")
        else:
            if mode != "direct-3d":
                click(p, "[data-camera=top]")
            click(p, "#snap")
            sketch(p, ring, "deck")
        s = state(p)
        assert len(s["objects"]) == len(before["objects"]) + 1, s
        deck = s["objects"][-1]
        elapsed = time.monotonic() - start
        stroke = s["strokes"][-1]
        coords = deck["points"]
        lengths = [
            ((a[0] - b_[0]) ** 2 + (a[1] - b_[1]) ** 2) ** 0.5
            for a, b_ in zip(coords, coords[1:] + coords[:1], strict=True)
        ]
        row = {
            "mode": mode,
            "script_elapsed_s": round(elapsed, 3),
            "edge_lengths_m": lengths,
            "raw_pointer_count": len(stroke["samples"]),
            "raw_anchor_hits": sum(t["hit"] is not None for t in stroke["samples"]),
            "completion": True,
        }
        rows.append(row)
        snap_hash = identity(p)
        load(p)
        assert identity(p) == snap_hash
        p.close()
    return rows


def timings(b):
    rows = []
    for _trial in range(3):
        p = b.new_page(viewport={"width": 2202, "height": 1168}, device_scale_factor=1)
        load(p)
        click(p, "#objects button:first-child")
        p.wait_for_timeout(500)
        result = p.evaluate((ROOT / "timing.js").read_text().strip().rstrip(";"))
        assert result["drawingBuffer"] == [1920, 1080], result["drawingBuffer"]
        rows.append(result)
        p.close()
    return rows


def touch(b):
    ctx = b.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=1,
        has_touch=True,
        is_mobile=True,
    )
    p = ctx.new_page()
    load(p)
    before = identity(p)
    p.locator("#walk").tap()
    assert p.evaluate("canvasLab.study.walking")
    start = p.evaluate("canvasLab.study.position")
    p.locator('[data-walk="left"]').tap()
    p.locator('[data-walk="forward"]').tap()
    end = p.evaluate("canvasLab.study.position")
    assert end != start and identity(p) == before
    ctx.close()
    return {"emulatedTouch": True, "initial": start, "after": end, "geometryPreserved": True}


def readiness(b):
    p = b.new_page()
    errors = []
    pending = []
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.route(
        "**/wood_floor_deck-Diffuse.webp*",
        lambda route: (
            pending.append(route) if route.request.resource_type == "image" else route.continue_()
        ),
    )
    p.goto(URL + "/?study=v3", wait_until="domcontentloaded")
    p.wait_for_function("window.canvasLab?.study")
    assert not p.evaluate("canvasLab.study.canRender")
    assert p.locator("#generate").is_disabled()
    assert p.locator("#styleStatus").is_visible()
    assert pending
    pending.pop().abort()
    p.wait_for_function("canvasLab.study.canRender")
    assert "fallback" in p.locator("#styleStatus").inner_text()
    click(p, "#generate")
    p.wait_for_selector("#saveView")
    with p.expect_download() as download:
        click(p, "#saveView")
    with ZipFile(download.value.path()) as bundle:
        receipt = json.loads(bundle.read("render.json"))
        assert any("wood_floor_deck/Diffuse" in w for w in receipt["warnings"])
    p.route("**/moderate-registered.bin*", lambda route: route.fulfill(body=b"incorrect"))
    p.locator("#appearance").select_option("points")
    p.wait_for_function("document.querySelector('#message').innerText.includes('Mesh fallback')")
    assert p.locator("#appearance").input_value() == "mesh"
    assert p.evaluate("canvasLab.study.pointsReceipt()") is None
    assert not errors, errors
    p.close()
    retry = b.new_page()
    bad_module = "**/rendering/appearance.js*"
    retry.route(bad_module, lambda route: route.abort())
    retry.goto(URL + "/?study=v3")
    retry.wait_for_function("document.querySelector('#styleStatus').innerText.includes('Reload')")
    assert retry.locator("#generate").is_disabled()
    retry.unroute(bad_module)
    retry.reload()
    retry.wait_for_function("window.canvasLab?.study?.canRender")
    assert retry.locator("#generate").is_enabled()
    retry.close()
    return {
        "failedInitializationRecoveredAfterReload": True,
        "delayedTextureBlockedGeneration": True,
        "failedTextureWarned": True,
        "fallbackReceipt": receipt,
        "invalidPointCloudWithheld": True,
        "pageErrors": errors,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--only", choices=["journey", "modes", "timing", "touch", "readiness", "all"], default="all"
    )
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        b = pw.chromium.launch(
            channel="chrome", args=["--use-angle=metal", "--ignore-gpu-blocklist"]
        )
        for name, fn in {
            "journey": lambda: journey(b, temp),
            "modes": lambda: modes(b),
            "timing": lambda: timings(b),
            "touch": lambda: touch(b),
            "readiness": lambda: readiness(b),
        }.items():
            if args.only not in (name, "all"):
                continue
            data = {
                "browser": b.version,
                "os": platform.platform(),
                "fixture": FIXTURE["sites"]["moderate"]["siteHash"],
                "benchmarkRevision": FIXTURE["sites"]["moderate"]["revisionHash"],
                "result": fn(),
            }
            (OUT / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
            print(name, "completed", flush=True)
        b.close()
