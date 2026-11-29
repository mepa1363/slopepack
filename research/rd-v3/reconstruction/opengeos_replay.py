"""Replay pinned v2 tools in temporary folders; write fresh numbers only to the v3 evidence."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parents[1]


def replay(tool, asset):
    hashes = {
        "samgeo": "ec2df62732614e57411cdcf32a23ffdf28910380d03139ee0f4fcbe91eb8c912",
        "whitebox": "4aea9652b7f6f59937321e9af24d1770ed9d4e0aea586af4f20bc054a06ec39e",
    }
    if tool in hashes:
        if not asset:
            raise ValueError(f"Missing local {tool} asset")
        with Path(asset).open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != hashes[tool]:
                raise ValueError(f"Unexpected {tool} asset checksum")
    spatial = RESEARCH / "spatial-canvas"
    with tempfile.TemporaryDirectory() as temp:
        rd = Path(temp) / "spatial-canvas"
        evidence = rd / "evidence"
        evidence.mkdir(parents=True)
        (rd / "fixtures.json").symlink_to(spatial / "fixtures.json")
        (rd / "hybrid").mkdir()
        (rd / "hybrid/public").symlink_to(spatial / "hybrid/public", target_is_directory=True)
        (rd / "hybrid/evidence").mkdir()
        (rd / "field").mkdir()
        (rd.parent / "calgary-fusion").symlink_to(
            RESEARCH / "calgary-fusion", target_is_directory=True
        )
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join(
                filter(None, [str(RESEARCH.parent / "src"), os.getenv("PYTHONPATH")])
            ),
            HF_HUB_OFFLINE="1",
            HF_HUB_DISABLE_TELEMETRY="1",
        )
        if tool == "copc":
            target = rd / "hybrid/copc_window.py"
            args = []
            output = rd / "hybrid/evidence/copc-window.json"
        elif tool == "samgeo":
            target = rd / "hybrid/segmentation.py"
            args = [asset]
            output = rd / "hybrid/evidence/segmentation.json"
        elif tool == "whitebox":
            target = rd / "field/terrain_trials.py"
            shutil.copyfile(spatial / "field/wasi.mjs", rd / "field/wasi.mjs")
            args = [asset]
            output = evidence / "terrain.json"
        else:
            target = rd / "field/trees.py"
            shutil.copyfile(
                spatial / "hybrid/evidence/segmentation.json",
                rd / "hybrid/evidence/segmentation.json",
            )
            args = []
            output = evidence / "geoai-trees.json"
        shutil.copyfile(spatial / target.relative_to(rd), target)
        subprocess.run([sys.executable, str(target), *args], check=True, env=env)
        data = json.loads(output.read_bytes())
        if tool == "samgeo":
            import numpy as np
            from PIL import Image, ImageDraw

            for row in data["results"]:
                if row["prompt"] != "box":
                    continue
                name = row["candidate_class"]
                mask = np.asarray(Image.open(rd / f"hybrid/evidence/mask-{name}.png")) != 0
                truth = Image.new("1", (mask.shape[1], mask.shape[0]))
                ImageDraw.Draw(truth).polygon([tuple(p) for p in data["labels"][name]], fill=1)
                known = np.asarray(truth)
                tp = (known & mask).sum()
                row["precision"] = float(tp / mask.sum())
                row["recall"] = float(tp / known.sum())
        (HERE / f"evidence/{tool}-replay.json").write_text(
            json.dumps(data, indent=2, allow_nan=False) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tool", choices=["samgeo", "whitebox", "geoai", "copc"])
    parser.add_argument("asset", nargs="?")
    args = parser.parse_args()
    replay(args.tool, args.asset)
