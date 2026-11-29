"""Make three view-matched diagnostic inputs from one public held-out Aukerman park frame."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pycolmap
from PIL import Image, ImageDraw
from scipy.spatial import Delaunay

RD = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("reconstruction", type=Path)
parser.add_argument("render_root", type=Path)
args = parser.parse_args()
frame = "DSC00229"
root = args.reconstruction
model = pycolmap.Reconstruction(root / "undistorted/sparse")
camera = model.find_image_with_name(frame + ".JPG")
dims = (320, 240)
photo = (
    Image.open(root / f"undistorted/images/{frame}.JPG")
    .convert("RGB")
    .resize(dims, Image.Resampling.LANCZOS)
)
splat = Image.open(root / f"trained/eval_1000/{frame}.png").convert("RGB")
assert splat.size == dims
observations = [p for p in camera.points2D if p.has_point3D()]
xy = np.array([p.xy for p in observations]) * (
    np.array(dims) / [camera.camera.width, camera.camera.height]
)
colors = np.array([model.point3D(p.point3D_id).color for p in observations])
depth = np.array(
    [(camera.cam_from_world() * model.point3D(p.point3D_id).xyz)[2] for p in observations]
)
mesh = Image.new("RGB", dims, "#889098")
draw = ImageDraw.Draw(mesh)
triangles = 0
for face in Delaunay(xy).simplices:
    pts = xy[face]
    # Approximate only within close projected observations of similar depth.
    if (
        np.linalg.norm(pts - np.roll(pts, 1, axis=0), axis=1).max() > 48
        or np.ptp(depth[face]) > 0.35
    ):
        continue
    draw.polygon([tuple(p) for p in pts], fill=tuple(colors[face].mean(axis=0).astype(int)))
    triangles += 1
mask = Image.new("L", dims, 0)
ImageDraw.Draw(mask).ellipse((48, 104, 94, 136), fill=255)
edge = Image.new("L", dims, 0)
ImageDraw.Draw(edge).ellipse((48, 104, 94, 136), outline=1, width=1)
out = {}
for name, rgb in [("photo", photo), ("sparse", mesh), ("splat", splat)]:
    path = args.render_root / ("park-" + name) / frame
    path.mkdir(parents=True, exist_ok=False)
    rgb.save(path / "rgb.png")
    mask.save(path / "edit-mask.png")
    (path / "edges.u8").write_bytes(edge.tobytes())
    (path / "conditioning.json").write_text(
        json.dumps({"control_encoding": "conceptual lawn-bed outline in image coordinates"})
    )
    out[name] = hashlib.sha256(rgb.tobytes()).hexdigest()
contact = Image.new("RGB", (960, 260), "white")
for i, (img, label) in enumerate(
    [
        (photo, "Source photograph"),
        (mesh, "View-local sparse triangulation; gray = withheld"),
        (splat, "Held-out Gaussian view"),
    ]
):
    contact.paste(img, (i * 320, 0))
    ImageDraw.Draw(contact).text((i * 320 + 3, 242), label, fill="black")
contact.save(RD / "evidence/park-conditioning.jpg", quality=92)
(RD / "evidence/park-conditioning.json").write_text(
    json.dumps(
        dict(
            source="OpenDroneMap/odm_data_aukerman",
            revision="4e8031630f4193494c79b1c1d3524108826d1ba9",
            license="CC0-1.0",
            frame=frame,
            source_size=dims,
            observations=len(xy),
            retained_triangles=triangles,
            image_xy_ellipse=[48, 104, 94, 136],
            reference_rgb_sha256=out,
            limitations=(
                "Single camera, no metric registration or residential control. "
                "Local triangulation uses projected SfM observations only."
            ),
        ),
        indent=2,
    )
    + "\n"
)
