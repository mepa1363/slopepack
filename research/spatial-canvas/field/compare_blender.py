"""Run the repository Blender control renderer and compare all twelve registered pairs."""

import argparse
import json
import subprocess
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

RD = Path(__file__).resolve().parents[1]
fixture = json.loads((RD / "fixtures.json").read_bytes())
args = argparse.ArgumentParser()
args.add_argument("bpy_python", type=Path)
args.add_argument("output", type=Path)
opts = args.parse_args()
out = Image.new("RGB", (4 * 384, 3 * 276), "white")
rows = []
for i, site in enumerate(fixture["slope_dz_de"]):
    for j, view in enumerate(fixture["cameras"]):
        case = opts.output / site / view
        render = case / "blender"
        render.mkdir(exist_ok=True)
        start = perf_counter()
        subprocess.run(
            [
                str(opts.bpy_python),
                str(RD.parents[1] / "src/slopepack/blender_scene.py"),
                "--",
                str(case / "input.json"),
                str(render),
                "cycles",
                "cpu",
            ],
            check=True,
            capture_output=True,
        )
        run = json.loads((render / "blender-run.json").read_bytes())
        ai = np.fromfile(case / "object-id.u32", dtype="<u4")
        bi = np.fromfile(render / "ids.raw", dtype="<u4")
        ad = np.fromfile(case / "depth.f32", dtype="<f4")
        bd = np.fromfile(render / "depth.raw", dtype="<f4")
        comparable = (ai == bi) & (ai != 0)
        building_iou = ((ai == 2) & (bi == 2)).sum() / ((ai == 2) | (bi == 2)).sum()
        rows.append(
            dict(
                site=site,
                view=view,
                wall_s=perf_counter() - start,
                **run,
                id_agreement=float((ai == bi).mean()),
                locked_building_iou=float(building_iou),
                p95_depth_disagreement_m=float(
                    np.percentile(abs(ad[comparable] - bd[comparable]), 95)
                ),
            )
        )
        out.paste(Image.open(render / "rgb.png"), (j * 384, i * 276))
        ImageDraw.Draw(out).text((j * 384 + 5, i * 276 + 257), site + " / " + view, fill="black")
out.save(RD / "evidence/blender-cameras.jpg", quality=87)
(RD / "evidence/render-pairs.json").write_text(json.dumps(rows, indent=2) + "\n")
