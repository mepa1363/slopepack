"""Replay appearance toggles, camera changes and the OpenGeos controls on localhost."""

import argparse
import base64
import json
import tempfile
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"


def trial(base):
    report = {}
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as temp:
        browser = pw.chromium.launch(channel="chrome", headless=True, args=["--use-angle=metal"])
        report["browser"] = browser.version
        for study in ["site", "map", "map5", "lidar-native", "lidar", "mobile"]:
            mobile = study == "mobile"
            settings = dict(
                viewport={"width": 390 if mobile else 1000, "height": 660},
                has_touch=mobile,
                is_mobile=mobile,
            )
            if study == "site":
                settings.update(
                    record_video_dir=temp, record_video_size={"width": 1000, "height": 660}
                )
            ctx = browser.new_context(**settings)
            page = ctx.new_page()
            errors = []
            network = []
            page.on("pageerror", lambda er, errors=errors: errors.append(str(er)))
            page.on(
                "console",
                lambda msg, errors=errors: (
                    errors.append(msg.text[:400]) if msg.type == "error" else None
                ),
            )
            page.on(
                "request",
                lambda req, network=network: (
                    network.append(req.url.split("?")[0])
                    if req.url.startswith("http") and not req.url.startswith(base)
                    else None
                ),
            )
            try:
                page.goto(
                    base + "/?study=" + ("site" if mobile else study),
                    wait_until="domcontentloaded",
                    timeout=60000,
                )
                page.wait_for_function(
                    "window.studyResult?.ready || window.studyResult?.error", timeout=55000
                )
                result = page.evaluate("window.studyResult")
                if result.get("error"):
                    raise ValueError(result["error"])
                page.wait_for_timeout(600)
                if study == "site":
                    result["modes"] = {}
                    for mode in [
                        "mesh",
                        "points",
                        "splat",
                        "hybrid",
                        "proposed",
                        "clipped",
                        "misregistered",
                        "removal",
                    ]:
                        result["modes"][mode] = page.evaluate(
                            "(m)=>window.nativeStudy.setMode(m)", mode
                        )
                        page.wait_for_timeout(450)
                        result["modes"][mode]["timing"] = page.evaluate(
                            "window.nativeStudy.timing()"
                        )
                        result["modes"][mode]["canonicalMeshUnchanged"] = page.evaluate(
                            "nativeStudy.isUnchanged()"
                        )
                        page.screenshot(path=EVIDENCE / f"{mode}.jpg", quality=85)
                    page.evaluate('window.nativeStudy.setMode("proposed")')
                    for cam in ["top", "reverse", "eye", "oblique"]:
                        page.evaluate("(c)=>nativeStudy.setPose(c)", cam)
                        page.wait_for_timeout(250)
                        page.screenshot(path=EVIDENCE / f"view-{cam}.jpg", quality=87)
                    result["canonicalMeshUnchanged"] = page.evaluate("nativeStudy.isUnchanged()")
                    result["projectedControlErrorPx"] = {
                        cam: page.evaluate("(c)=>nativeStudy.projectedChecks(c)", cam)
                        for cam in ["top", "eye", "oblique", "reverse"]
                    }
                    for kind in ["mesh", "hybrid", "clipped", "mask"]:
                        png = page.evaluate("(k)=>nativeStudy.conditioning(k)", kind).split(",", 1)[
                            1
                        ]
                        (EVIDENCE / f"conditioning-{kind}.png").write_bytes(base64.b64decode(png))
                elif study == "mobile":
                    page.select_option("#mode", "hybrid")
                    page.select_option("#pose", "eye")
                    page.tap("#view", position={"x": 150, "y": 170})
                    page.wait_for_timeout(300)
                    result["touchTiming"] = page.evaluate("window.nativeStudy.timing()")
                    page.screenshot(path=EVIDENCE / "touch.jpg", quality=85)
                else:
                    page.wait_for_timeout(1500)
                    page.screenshot(path=EVIDENCE / f"{study}.jpg", quality=85)
                    if study == "lidar":
                        page.evaluate("hideGround()")
                        page.wait_for_timeout(400)
                        page.screenshot(path=EVIDENCE / "lidar-filter.jpg", quality=85)
                report[study] = result
            except (PlaywrightError, ValueError) as exc:
                report[study] = {
                    "error": str(exc)[:1200],
                    "state": page.evaluate("window.studyResult ?? {}"),
                }
                page.screenshot(path=EVIDENCE / f"{study}-failure.jpg", quality=80)
            report[study]["errors"] = errors[:10]
            report[study]["network"] = list(dict.fromkeys(network))
            video = page.video
            ctx.close()
            if video:
                video.save_as(EVIDENCE / "appearance.webm")
            print(study, report[study].get("error", "ok"), errors[:1], flush=True)
        browser.close()
    (EVIDENCE / "browser.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:4367")
    trial(parser.parse_args().origin)
