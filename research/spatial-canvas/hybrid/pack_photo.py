"""Publish the local CC0 park appearance and a calibrated inspection camera."""

import argparse
import json
from pathlib import Path

import numpy as np
import pycolmap
from scipy.special import expit

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("scratch", type=Path)
args = parser.parse_args()
p = (args.scratch / "trained/export_1000.ply").read_bytes()
end = p.index(b"end_header\n") + len(b"end_header\n")
header = p[:end].decode().splitlines()
fields = [(r.split()[-1], "<f4") for r in header if r.startswith("property float")]
a = np.frombuffer(p[end:], dtype=fields)


def cols(names):
    return np.column_stack([a[n] for n in names])


color = np.clip(0.5 + 0.2820947918 * cols(["f_dc_0", "f_dc_1", "f_dc_2"]), 0, 1)
packed = np.empty((len(a), 32), dtype="uint8")
packed[:, :12] = (
    np.ascontiguousarray(cols(["x", "y", "z"]), dtype="<f4").view("uint8").reshape(-1, 12)
)
packed[:, 12:24] = (
    np.ascontiguousarray(np.exp(cols(["scale_0", "scale_1", "scale_2"])), dtype="<f4")
    .view("uint8")
    .reshape(-1, 12)
)
packed[:, 24:27] = np.round(color * 255)
packed[:, 27] = np.round(expit(a["opacity"]) * 255)
q = cols([f"rot_{i}" for i in range(4)])
q /= np.linalg.norm(q, axis=1)[:, None]
packed[:, 28:] = np.clip(128 + 128 * q, 0, 255).round()
(ROOT / "assets/aukerman.splat").write_bytes(packed.tobytes())
r = pycolmap.Reconstruction(args.scratch / "undistorted/sparse")
image = r.find_image_with_name("DSC00251.JPG")
c = image.camera
pose = image.cam_from_world().inverse().matrix()
matrix = np.eye(4)
matrix[:3, :] = pose
matrix = matrix @ np.diag([1, -1, -1, 1])
distance = np.median(
    [np.linalg.norm(v.xyz - image.projection_center()) for v in r.points3D.values()]
)
metadata = dict(
    c2w=matrix.tolist(),
    camera=image.name,
    width=c.width,
    height=c.height,
    fy=c.focal_length_y,
    fx=c.focal_length_x,
    cx=c.principal_point_x,
    cy=c.principal_point_y,
    orbit_distance=distance,
    units="arbitrary SfM frame",
    source="CC0 OpenDroneMap Aukerman",
)
(ROOT / "assets/aukerman-camera.json").write_text(json.dumps(metadata, indent=2) + "\n")
