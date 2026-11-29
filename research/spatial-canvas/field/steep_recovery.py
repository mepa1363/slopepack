"""Preserve the failed steep camera and compare a separately revised, cleared view."""

import argparse
import base64
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from render_trials import BROWSER_ARGS, FIXTURE, RD, THREE_SCRIPT, digest, json_bytes

p = argparse.ArgumentParser()
p.add_argument("bpy_python", type=Path)
p.add_argument("render_root", type=Path)
args = p.parse_args()
case = args.render_root / "steep/eye"
payload = json.loads((case / "input.json").read_bytes())
grade = FIXTURE["slope_dz_de"]["steep"]
eye = payload["camera"]["eye"]
old_eye = eye[2] - grade * eye[0]
eye[2] = grade * eye[0] + 1.65
objects = payload["objects"]
existing = [o for o in objects if o["role"] == "existing"]
before = digest(json_bytes(existing))
deck = next(o for o in objects if o["id"] == "deck:proposal")
old_top = max(v[2] for v in deck["vertices"])
high_ground = max(grade * v[0] for v in deck["vertices"])
underside = min(v[2] for v in deck["vertices"])
for v in deck["vertices"]:
    v[2] += high_ground + 0.30 - underside
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp)
    inp = out / "input.json"
    inp.write_bytes(json_bytes(payload))
    with sync_playwright() as pw, pw.chromium.launch(args=BROWSER_ARGS) as browser:
        page = browser.new_page(offline=True)
        page.add_script_tag(content=THREE_SCRIPT.read_text())
        view = page.evaluate("p=>window.slopepackRender(p)", payload)
    (out / "three.png").write_bytes(base64.b64decode(view["rgb"]))
    subprocess.run(
        [
            str(args.bpy_python),
            str(RD.parents[1] / "src/slopepack/blender_scene.py"),
            "--",
            str(inp),
            str(out),
            "cycles",
            "cpu",
        ],
        check=True,
        capture_output=True,
    )
    left = np.frombuffer(base64.b64decode(view["ids"]), "<u4") == 2
    right = np.fromfile(out / "ids.raw", dtype="<u4") == 2
    iou = float((left & right).sum() / (left | right).sum())
    assert iou > 0.99 and digest(json_bytes(existing)) == before
    contact = Image.new("RGB", (768, 552), "white")
    for i, (file, label) in enumerate(
        [
            (case / "rgb.png", "Frozen Three: eye below ground"),
            (case / "blender/rgb.png", "Frozen Blender"),
            (out / "three.png", "Revised Three: eye +1.65 m, deck underside +0.30 m"),
            (out / "rgb.png", "Revised Blender"),
        ]
    ):
        x, y = i % 2 * 384, i // 2 * 276
        contact.paste(Image.open(file), (x, y))
        ImageDraw.Draw(contact).text((x + 4, y + 258), label, fill="black")
    contact.save(RD / "evidence/steep-recovery.jpg", quality=88)
result = dict(
    original_eye_clearance_m=old_eye,
    revised_eye_clearance_m=1.65,
    original_minimum_deck_top_clearance_m=old_top - high_ground,
    revised_minimum_deck_underside_clearance_m=min(v[2] for v in deck["vertices"]) - high_ground,
    revised_locked_building_iou=iou,
    revised_visible_building_pixels=[int(left.sum()), int(right.sum())],
    canonical_baseline_sha256=before,
    revised_camera=payload["camera"],
    revised_deck=deck,
)
(RD / "evidence/steep-recovery.json").write_text(json.dumps(result, indent=2) + "\n")
