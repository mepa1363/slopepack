"""Generate calibrated synthetic RGB frames of the shared yard for a separate local trainer."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 180
FOV = np.deg2rad(51)
XMIN, XMAX = -12, 12
YMIN, YMAX = -10, 10
SLOPE = 0.12


def render(eye):
    # Nerfstudio / OpenGL camera looks down -Z with +Y up. World is site ENU.
    back = eye / np.linalg.norm(eye)
    right = np.cross([0.0, 0.0, 1.0], back)
    right /= np.linalg.norm(right)
    up = np.cross(back, right)
    rotation = np.stack([right, up, back], axis=1)
    v, u = np.indices((SIZE, SIZE), dtype=np.float64)
    focal = SIZE / (2 * np.tan(FOV / 2))
    rays = (
        np.stack(
            [(u + 0.5 - SIZE / 2) / focal, -(v + 0.5 - SIZE / 2) / focal, -np.ones_like(u)], -1
        )
        @ rotation.T
    )
    t = (SLOPE * eye[0] - eye[2]) / (rays[:, :, 2] - SLOPE * rays[:, :, 0])
    hits = eye + t[:, :, None] * rays
    ground = (t > 0) & (abs(hits[:, :, 0]) <= 12) & (abs(hits[:, :, 1]) <= 10)
    depth = np.where(ground, t, np.inf)
    image = np.full((SIZE, SIZE, 3), [30, 40, 43], dtype=float)
    lawn_texture = np.sin(hits[:, :, 0] * 2.1) * 6 + np.cos(hits[:, :, 1] * 0.7) * 4
    image[ground] = np.array([100, 133, 74]) + lawn_texture[ground, None]
    # Box spans the wall and level roof. Z below the ground is occluded by terrain.
    low, high = np.array([-10, 3, -1.4]), np.array([-4, 9, 4])
    with np.errstate(divide="ignore"):
        t0 = (low - eye) / rays
        t1 = (high - eye) / rays
    entry = np.min([t0, t1], axis=0).max(axis=2)
    leave = np.max([t0, t1], axis=0).min(axis=2)
    house = (entry > 0) & (entry < leave) & (entry < depth)
    p = eye + entry[:, :, None] * rays
    image[house] = [201, 176, 142]
    roof = house & (abs(p[:, :, 2] - 4) < 0.0001)
    image[roof] = np.array([110, 65, 50]) + (np.mod(p[:, :, 1], 0.55) < 0.07)[roof, None] * 20
    pose = np.eye(4)
    pose[:3, :3] = rotation
    pose[:3, 3] = eye
    return Image.fromarray(image.clip(0, 255).astype("uint8")), pose


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    frames = []
    for n in range(24):
        a = n * np.pi / 12
        eye = np.array([24 * np.cos(a), 24 * np.sin(a), 12 + 3 * np.sin(2 * a)])
        image, pose = render(eye)
        path = f"frame-{n:02}.png"
        image.save(folder / path, compress_level=0)
        frames.append(dict(file_path=path, transform_matrix=pose.tolist()))
    (folder / "transforms.json").write_text(
        json.dumps(dict(camera_angle_x=FOV, frames=frames), indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output)
