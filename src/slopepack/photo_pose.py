"""Camera pose of a photo from point pairs (ADR 0026).

The homeowner pairs image points with 3D points on the model. This solves a camera pose: 6
parameters (rotation vector and position) when the focal length is known, 7 when it is not. It is
not a scan fit, so the 4-parameter scan rule does not apply. The pose is `inferred`, never
`measured`, and every result carries the label `illustrative`. When the points cannot support the
fit the status is `unknown` with a reason and no camera, so no overlay is drawn.

Model: camera coordinates are R (p - c), u = w/2 + f x/z, v = h/2 + f y/z, with no lens
distortion (the main lens only; an ultra-wide photo is `unknown`).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from slopepack.camera import Camera, Point3, pinhole_camera

MIN_PAIRS = 5  # 4 to fit and 1 held out
GATE_PX_AT_1600 = 10.0
GATE_LONG_SIDE_PX = 1600.0
COLLINEAR_RATIO = 1e-3
COPLANAR_RATIO = 0.05
_AZIMUTHS = 8
_ELEVATIONS_DEG = (15.0, 45.0)
_DISTANCES = (2.0, 4.0)
ULTRA_WIDE_35MM = 20.0  # the same threshold as slopepack.exif
_DIAGONAL_35MM = math.hypot(36.0, 24.0)
_FOCAL_SEEDS = (0.8, 1.2, 1.8)  # times the long side


@dataclass(frozen=True)
class Pair:
    u: float
    v: float
    point: Point3


@dataclass(frozen=True)
class PoseResult:
    status: Literal["inferred", "unknown"]
    reason: str | None
    camera: Camera | None
    params: Literal[6, 7]
    fit_rms_px: float | None
    held_out_px: float | None
    gate_px: float
    label: Literal["illustrative"] = "illustrative"

    def __post_init__(self) -> None:
        # An error that is not a finite number (a point behind the camera) is not reported as one.
        for name in ("fit_rms_px", "held_out_px"):
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                object.__setattr__(self, name, None)


def gate_px(w: int, h: int) -> float:
    """The held-out error limit: 10 px on a 1600 px long side, scaled for other sizes."""
    return GATE_PX_AT_1600 * max(w, h) / GATE_LONG_SIDE_PX


def _project(x: np.ndarray, points: np.ndarray, w: int, h: int, f: float) -> np.ndarray:
    rotation = Rotation.from_rotvec(x[:3]).as_matrix()
    cam = (points - x[3:6]) @ rotation.T
    return np.column_stack([w / 2 + f * cam[:, 0] / cam[:, 2], h / 2 + f * cam[:, 1] / cam[:, 2]])


def _depths(x: np.ndarray, points: np.ndarray) -> np.ndarray:
    return ((points - x[3:6]) @ Rotation.from_rotvec(x[:3]).as_matrix().T)[:, 2]


def _fit(
    x0: np.ndarray,
    points: np.ndarray,
    pixels: np.ndarray,
    w: int,
    h: int,
    f: float | None,
    *,
    tight: bool = True,
) -> tuple[np.ndarray, float | None, float]:
    """Least squares from a start. Returns pose, focal px (None if fixed) and the cost.
    A loose fit (for the many starts) is polished later; a tight one runs to machine precision."""

    def residual(p: np.ndarray) -> np.ndarray:
        focal = f if f is not None else math.exp(p[6])
        out = (_project(p, points, w, h, focal) - pixels).ravel()
        # A point at or behind the camera plane has no pixel: make that start expensive.
        return out if np.all(_depths(p, points) > 0) else np.full_like(out, 1e6)

    with np.errstate(all="ignore"):
        tol, evaluations = (1e-15, 2000) if tight else (1e-9, 150)
        fit = least_squares(
            residual, x0, method="lm", xtol=tol, ftol=tol, gtol=tol, max_nfev=evaluations
        )
    focal = None if f is not None else math.exp(fit.x[6])
    return fit.x, focal, float(fit.cost)


def _look_at(eye: np.ndarray, target: np.ndarray) -> np.ndarray:
    forward = target - eye
    forward = forward / np.linalg.norm(forward)
    right = np.cross(forward, (0.0, 0.0, 1.0))
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right = right / np.linalg.norm(right)
    return np.vstack([right, np.cross(forward, right), forward])


def _starts(points: np.ndarray, long_side: float, f: float | None) -> list[np.ndarray]:
    centroid = points.mean(axis=0)
    radius = max(float(np.linalg.norm(points - centroid, axis=1).max()), 1e-3)
    seeds = [math.log(s * long_side) for s in _FOCAL_SEEDS] if f is None else [None]
    out = []
    for k in range(_AZIMUTHS):
        azimuth = 2 * math.pi * k / _AZIMUTHS
        for elevation in map(math.radians, _ELEVATIONS_DEG):
            direction = np.array(
                [
                    math.cos(elevation) * math.cos(azimuth),
                    math.cos(elevation) * math.sin(azimuth),
                    math.sin(elevation),
                ]
            )
            for scale in _DISTANCES:
                eye = centroid + direction * scale * radius
                rotvec = Rotation.from_matrix(_look_at(eye, centroid)).as_rotvec()
                for seed in seeds:
                    x0 = [*rotvec, *eye] + ([] if seed is None else [seed])
                    out.append(np.array(x0))
    return out


def _unknown(
    reason: str,
    params: Literal[6, 7],
    limit: float,
    rms: float | None = None,
    held_out: float | None = None,
) -> PoseResult:
    return PoseResult("unknown", reason, None, params, rms, held_out, limit)


def _singular_values(points: np.ndarray) -> np.ndarray:
    return np.linalg.svd(points - points.mean(axis=0), compute_uv=False)


def solve_pose(
    pairs: Sequence[Pair],
    w: int,
    h: int,
    focal_px: float | None,
    *,
    ultra_wide: bool = False,
    camera_id: str = "photo:pose",
) -> PoseResult:
    """Fit the pose of a w x h photo from point pairs; `unknown` with a reason when it cannot."""
    params: Literal[6, 7] = 6 if focal_px is not None else 7
    limit = gate_px(w, h)
    if ultra_wide:
        return _unknown(
            "ultra-wide lens: lens distortion is not modelled, so no pose is solved", params, limit
        )
    if len(pairs) < MIN_PAIRS:
        return _unknown(
            f"at least {MIN_PAIRS} point pairs are needed (4 to fit, 1 held out); "
            f"{len(pairs)} given",
            params,
            limit,
        )
    points = np.array([p.point for p in pairs], dtype=np.float64)
    pixels = np.array([(p.u, p.v) for p in pairs], dtype=np.float64)
    s = _singular_values(points)
    if s[0] == 0 or s[1] < COLLINEAR_RATIO * s[0]:
        return _unknown("the 3D points are collinear", params, limit)
    if focal_px is None and s[2] < COPLANAR_RATIO * s[0]:
        return _unknown(
            "the 3D points are nearly coplanar, so the focal length cannot be solved; "
            "add a point off that plane or use a photo with a known focal length",
            params,
            limit,
        )
    long_side = float(max(w, h))
    best: tuple[float, np.ndarray, float | None] | None = None
    for x0 in _starts(points, long_side, focal_px):
        x, focal, cost = _fit(x0, points, pixels, w, h, focal_px, tight=False)
        if not np.all(_depths(x, points) > 0) or not math.isfinite(cost):
            continue
        if focal is not None and not 0.1 * long_side < focal < 20 * long_side:
            continue
        if best is None or cost < best[0]:
            best = (cost, x, focal)
    if best is None:
        return _unknown(
            "no camera pose places every paired point in front of the camera", params, limit
        )
    x, focal, _ = _fit(best[1], points, pixels, w, h, focal_px)
    used = focal_px if focal_px is not None else focal
    if focal_px is None and used * _DIAGONAL_35MM / math.hypot(w, h) < ULTRA_WIDE_35MM:
        return _unknown(
            "ultra-wide focal length fitted: lens distortion is not modelled", params, limit
        )
    residual = _project(x, points, w, h, used) - pixels
    rms = float(math.sqrt((residual**2).sum() / len(pairs)))
    held_out = 0.0
    for k in range(len(pairs)):
        keep = np.arange(len(pairs)) != k
        x_k, focal_k, _ = _fit(x, points[keep], pixels[keep], w, h, focal_px)
        used_k = focal_px if focal_px is not None else focal_k
        predicted = _project(x_k, points[k : k + 1], w, h, used_k)[0]
        error = float(np.linalg.norm(predicted - pixels[k]))
        if not math.isfinite(error) or _depths(x_k, points[k : k + 1])[0] <= 0:
            error = math.inf
        held_out = max(held_out, error)
    if held_out > limit:
        shown = "inf" if math.isinf(held_out) else f"{held_out:.1f}"
        return _unknown(
            f"held-out error {shown} px exceeds {limit:.1f} px", params, limit, rms, held_out
        )
    camera = pinhole_camera(camera_id, x[:3], x[3:6], used, w, h)
    return PoseResult("inferred", None, camera, params, rms, held_out, limit)
