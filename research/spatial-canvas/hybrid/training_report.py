"""Compare the four held-out RGB images with the Brush reconstructions."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("frames", type=Path)
parser.add_argument("trained", type=Path)
parser.add_argument("--wall-s", type=float, required=True)
parser.add_argument("--steps", type=int, default=450)
args = parser.parse_args()
montage = Image.new("RGB", (720, 390), "#172523")
canvas = ImageDraw.Draw(montage)
stats = {}
for i, img in enumerate(sorted((args.trained / f"eval_{args.steps}").glob("*.png"))):
    original = Image.open(args.frames / img.name).convert("RGB")
    result = Image.open(img).convert("RGB")
    mse = np.square(np.asarray(original).astype(float) - np.asarray(result)).mean()
    stats[img.stem] = float(10 * np.log10(255**2 / mse))
    montage.paste(original, (180 * i, 0))
    montage.paste(result, (180 * i, 180))
    canvas.text((180 * i + 6, 367), f"{img.stem}   {stats[img.stem]:.1f} dB", fill="white")
assert len(stats) == 4
montage.save(ROOT / "evidence/training-heldout.jpg", quality=92)
p = (args.trained / f"export_{args.steps}.ply").read_bytes()
header = p[: p.index(b"end_header")].decode()
jsonout = dict(
    steps=args.steps,
    wall_s=args.wall_s,
    frame_count=24,
    training_frames=20,
    held_out_psnr_db=stats,
    ply_sha256=hashlib.sha256(p).hexdigest(),
    splats=int(
        next(line.split()[-1] for line in header.splitlines() if line.startswith("element vertex"))
    ),
)
(ROOT / "evidence/training.json").write_text(json.dumps(jsonout, indent=2) + "\n")
