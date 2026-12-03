"""Shared synthetic camera for the photo-overlay tests (ADR 0026): exact projections."""

import math

import numpy as np
from scipy.spatial.transform import Rotation

W, H, F = 1600, 1200, 1400.0
EYE = (3.0, -12.0, 4.5)
TARGET = (1.0, 2.0, 0.5)
POINTS = [
    (0.0, 0.0, 0.0),
    (6.0, 0.0, 0.0),
    (6.0, 4.0, 0.0),
    (0.0, 4.0, 0.0),
    (0.0, 0.0, 2.5),
    (6.0, 4.0, 3.0),
]


def look_at(eye, target, up=(0.0, 0.0, 1.0)) -> np.ndarray:
    """World-to-camera rotation (x right, y down, z forward) for a camera looking at target."""
    forward = np.subtract(target, eye, dtype=float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, up)
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    return np.vstack([right, down, forward])


def true_rotvec() -> np.ndarray:
    return Rotation.from_matrix(look_at(EYE, TARGET)).as_rotvec()


def project(point, f=F, w=W, h=H) -> tuple[float, float]:
    rotation = look_at(EYE, TARGET)
    x, y, z = rotation @ (np.asarray(point, dtype=float) - np.asarray(EYE))
    return (w / 2 + f * x / z, h / 2 + f * y / z)


def true_forward() -> np.ndarray:
    return look_at(EYE, TARGET)[2]


def distance(a, b) -> float:
    return math.dist(a, b)
