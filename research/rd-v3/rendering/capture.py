"""Render shared controls locally. Requires Chrome; run via 'uv run --script ...'."""

# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.65.2", "pillow==13.0.0", "numpy==2.5.5"]
# ///
import argparse
import hashlib
import io
import json
import os
import platform
import random
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "docs/rd-v3/ws3-rendering/evidence"
EDITOR = ROOT / "research/spatial-canvas/editor"
PORT = 4274
BENCH = json.loads((HERE.parent / "benchmark.json").read_text())
DISABLE = ["materialScale", "facade", "ground", "ao", "shadows", "tone", "foliage"]
LIGHTS = {
    label: {"lighting": dict(BENCH["lighting"], instant=f"2026-06-21T{hour}:00:00-06:00")}
    for label, hour in (("morning", "07"), ("evening", "19"))
}


def pct(values, p):
    return float(np.percentile(values, p))


def sheet(names, cols, filename):
    w, h = 288, 162
    out = Image.new(
        "RGB", (cols * w, ((len(names) + cols - 1) // cols) * (h + 25)), (246, 245, 239)
    )
    draw = ImageDraw.Draw(out)
    for idx, (label, path) in enumerate(names):
        with Image.open(path) as img:
            x, y = idx % cols * w, idx // cols * (h + 25)
            out.paste(img.resize((w, h), Image.Resampling.LANCZOS), (x, y))
            draw.text((x + 7, y + h + 4), label, fill=(31, 41, 35))
    out.save(OUT / filename, quality=88)


def record(page, site, tier, camera, options, tag, receipts):
    data = BENCH["sites"][site]
    began = time.perf_counter()
    info = page.evaluate("args=>lab.configure(...args)", [tier, camera, options])
    # Save a screenshot of the actual 1920x1080 canvas then encode to compact JPEG.
    with Image.open(io.BytesIO(page.locator("canvas").first.screenshot())) as img:
        path = OUT / "images" / f"{site}-{camera}-{tag}.jpg"
        assert img.size == (1920, 1080)
        img.convert("RGB").save(path, quality=82, optimize=True)
    elapsed = (time.perf_counter() - began) * 1000
    snap = page.evaluate("lab.captureInfo()")
    request = {
        "schema": 1,
        "siteHash": data["siteHash"],
        "revisionHash": data["revisionHash"],
        "camera": next(v for v in data["cameras"] if v["id"] == camera),
        "viewport": [1920, 1080],
        "lighting": info["lighting"],
        "quality": tier,
        "rendererVersion": info["version"],
    }
    receipts.append(
        {
            "request": request,
            "passes": [
                {
                    "kind": "RGB",
                    "path": str(path.relative_to(ROOT)),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            ],
            "durationMs": elapsed,
            "warnings": info["assetWarnings"],
            "site": site,
            "tag": tag,
            "options": options,
            "actualCamera": snap["camera"],
            "renderedGeometryHash": snap["geometryHash"],
            "sun": info["solar"],
        }
    )
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=["images", "timing", "faults", "both"], default="both")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "images").mkdir(exist_ok=True)
    # Use an isolated loopback port and validate it before opening a browser.
    proc = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", str(PORT), "--strictPort"],
        cwd=EDITOR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    url = f"http://127.0.0.1:{PORT}/@fs{HERE}/bench.html"
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Vite failed to bind")
            try:
                urlopen(url, timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome",
                args=[
                    "--use-angle=metal",
                    "--ignore-gpu-blocklist",
                    "--enable-precise-memory-info",
                ],
            )
            receipts = []
            bench = []
            errors = []
            loads = []
            devices = set()

            def open_site(site):
                ctx = browser.new_context(
                    viewport={"width": 1920, "height": 1080}, device_scale_factor=1
                )
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(
                            (f"http://127.0.0.1:{PORT}/", "blob:", "data:")
                        )
                        else route.abort()
                    ),
                )
                began = time.perf_counter()
                page.goto(url + "?site=" + site)
                page.wait_for_function("!!window.lab")
                return ctx, page, began

            if args.only in ("timing", "both"):
                # Fresh browser context per repeat (browser and Vite process persist).
                for repeat in range(3):
                    for site in ("moderate", "flat", "steep"):
                        ctx, page, began = open_site(site)
                        configs = [(q, {}, q) for q in ("L1", "L2", "L3")]
                        if site == "moderate":
                            configs.extend(("L3", {key: False}, "no-" + key) for key in DISABLE)
                            configs.append(("L3", {"weather": "wet"}, "wet"))
                        random.Random(412 + repeat).shuffle(configs)
                        for i, (tier, options, tag) in enumerate(configs):
                            info = page.evaluate("a=>lab.configure(...a)", [tier, "orbit", options])
                            if info["assetWarnings"]:
                                raise RuntimeError(info["assetWarnings"])
                            if i == 0:
                                elapsed = (time.perf_counter() - began) * 1000
                                loads.append(
                                    {
                                        "site": site,
                                        "repeat": repeat + 1,
                                        "firstTier": tier,
                                        "firstVariant": tag,
                                        "usableMs": elapsed,
                                    }
                                )
                            m = page.evaluate("lab.measure(48)")
                            snap = page.evaluate("lab.captureInfo()")
                            devices.add(snap["gpu"])
                            bench.append(
                                {
                                    "site": site,
                                    "repeat": repeat + 1,
                                    "tier": tier,
                                    "tag": tag,
                                    "camera": "orbit",
                                    "siteHash": BENCH["sites"][site]["siteHash"],
                                    "revisionHash": BENCH["sites"][site]["revisionHash"],
                                    "geometryHash": snap["geometryHash"],
                                    "p50": pct(m["intervalsMs"], 50),
                                    "p95": pct(m["intervalsMs"], 95),
                                    "jsHeapBytes": snap["jsHeapBytes"],
                                    "render": snap["render"],
                                    "transferBytes": sum(r["bytes"] for r in snap["resources"]),
                                    **m,
                                }
                            )
                        print(site, repeat + 1, flush=True)
                        ctx.close()
                metadata = {
                    "browser": browser.version,
                    "gpu": sorted(devices),
                    "platform": platform.platform(),
                    "machine": platform.machine(),
                    "hardware": subprocess.check_output(
                        ["sysctl", "-n", "hw.model"], text=True
                    ).strip(),
                    "hostRamBytes": int(
                        subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True)
                    ),
                    "viewport": [1920, 1080],
                    "dpr": 1,
                    "loops": 3,
                    "coldLoads": loads,
                    "pageErrors": errors,
                    "sourceCommit": subprocess.check_output(
                        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                    ).strip(),
                    "method": (
                        "New context per site and repeat. Browser/OS/Vite cache may be warm; "
                        "loopback. 12 warm-up intervals then 48 RAF intervals during a "
                        "deterministic +/-0.025 rad camera sweep. Multiple full draws use fixed "
                        "1024 shadows. No device wattage/thermal or total GPU allocation "
                        "measurement."
                    ),
                    "samples": bench,
                }
                (OUT / "raster.json").write_text(json.dumps(metadata, indent=1) + "\n")
            if args.only in ("images", "both"):
                for site in BENCH["sites"]:
                    ctx, page, _ = open_site(site)
                    tiles = []
                    for camera in BENCH["sites"][site]["cameras"]:
                        for tier in ("L1", "L2", "L3"):
                            name = camera["id"]
                            path = record(page, site, tier, name, {}, tier, receipts)
                            tiles.append((name + "   " + tier, path))
                    sheet(tiles, 3, f"{site}-tiers.jpg")
                    if site == "moderate":
                        ablation = [("L3 reference", OUT / "images/moderate-eye-se-L3.jpg")]
                        for switch in DISABLE:
                            path = record(
                                page,
                                site,
                                "L3",
                                "eye-se",
                                {switch: False},
                                "no-" + switch,
                                receipts,
                            )
                            ablation.append(("Without " + switch, path))
                        sheet(ablation, 2, "ablation.jpg")
                        season = [("12:00 dry", OUT / "images/moderate-eye-se-L3.jpg")]
                        for label, opts in {**LIGHTS, "wet": {"weather": "wet"}}.items():
                            path = record(page, site, "L3", "eye-se", opts, label, receipts)
                            season.append((label, path))
                        sheet(season, 2, "lighting.jpg")
                    ctx.close()
                (OUT / "renders.json").write_text(json.dumps(receipts, indent=1) + "\n")
                exchange = [
                    {k: r[k] for k in ("request", "passes", "durationMs", "warnings")}
                    for r in receipts
                ]
                (OUT / "render-results.json").write_text(json.dumps(exchange, indent=1) + "\n")
            if args.only in ("faults", "both"):
                faults = []
                for site in BENCH["sites"]:
                    ctx, page, _ = open_site(site)
                    page.route(
                        "**/*.webp*",
                        lambda route: (
                            route.abort("failed")
                            if route.request.resource_type == "image"
                            else route.fallback()
                        ),
                    )
                    info = page.evaluate("lab.configure('L3','eye-se')")
                    if len(info["assetWarnings"]) != 12:
                        raise RuntimeError("Expected every missing material to be reported")
                    registered = page.evaluate("lab.facadeCheck(0)")
                    rejected = page.evaluate("lab.facadeCheck(0.15)")
                    assert registered["mode"] == "textured synthetic facade"
                    assert rejected["mode"] == "mesh-only facade"
                    assert page.evaluate("lab.art.appearanceInfo().options.facade") is False
                    snap = page.evaluate("lab.captureInfo()")
                    fault = {
                        "site": site,
                        "fileLoadFailures": info["assetWarnings"],
                        "geometryHash": snap["geometryHash"],
                        "registered": registered,
                        "rejected": rejected,
                    }
                    if site == "moderate":
                        fname = OUT / "fallback.jpg"
                        page.locator("canvas").first.screenshot(path=fname, quality=82)
                        fault["fallbackImageSha256"] = hashlib.sha256(
                            fname.read_bytes()
                        ).hexdigest()
                    faults.append(fault)
                    ctx.close()
                (OUT / "faults.json").write_text(json.dumps(faults, indent=2) + "\n")
            browser.close()
            if errors:
                raise RuntimeError(errors)
    finally:
        import signal

        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        proc.wait()


if __name__ == "__main__":
    main()
