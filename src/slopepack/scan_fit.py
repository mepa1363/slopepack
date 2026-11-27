"""Huber point-to-plane ICP with an explicit four-column rigid-motion Jacobian."""

import math
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_RMS_M = 0.10
MIN_PAIRS = 20
MIN_COVERAGE = 0.5
MIN_SENSITIVITY = 1e-3


class Pose(BaseModel):
    """Translation after a right-handed rotation around the vertical axis."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    x: float
    y: float
    z: float
    heading_deg: float

    def rotation(self) -> np.ndarray:
        angle = math.radians(self.heading_deg)
        c, s = math.cos(angle), math.sin(angle)
        return np.array(((c, -s, 0), (s, c, 0), (0, 0, 1)), dtype="float64")

    def forward(self, points: np.ndarray) -> np.ndarray:
        return points @ self.rotation().T + np.array((self.x, self.y, self.z))


class ManualSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1, 2]
    crs: Literal["EPSG:2955"]
    vertical_datum: Literal["CGVD2013"]
    scan_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    parameters: Pose
    input_up_axis: Literal["Y", "Z"] | None = None

    @model_validator(mode="after")
    def _require_frame(self) -> "ManualSeed":
        if self.version == 2 and self.input_up_axis is None:
            raise ValueError("a version 2 seed requires the scan input up-axis")
        return self


@dataclass
class Fit:
    status: Literal["pass", "unknown"]
    pose: Pose | None
    reason: str | None
    rms_m: float | None
    inliers: int


def open3d_backend() -> Any:
    try:
        import open3d as o3d
    except ImportError as exc:
        raise ValueError("scan fusion requires Open3D. Run uv sync --extra scan.") from exc
    return o3d


def metric_z_up(points: np.ndarray, up_axis: Literal["Y", "Z"]) -> np.ndarray:
    """ARKit Y-up XYZ becomes right-handed X, -Z, Y. Units remain metres."""
    points = np.asarray(points, dtype="float64")
    if up_axis == "Y":
        return points[:, [0, 2, 1]] * [1, -1, 1]
    return points.copy()


class Correspondences:
    def __init__(self, target: np.ndarray) -> None:
        o3d = open3d_backend()
        self.o3d = o3d
        self.index = o3d.core.nns.NearestNeighborSearch(
            o3d.core.Tensor(target, dtype=o3d.core.Dtype.Float64)
        )
        self.index.knn_index()

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        query = self.o3d.core.Tensor(points, dtype=self.o3d.core.Dtype.Float64)
        indices, squared = self.index.knn_search(query, 1)
        return indices.numpy().ravel(), squared.numpy().ravel()


def _cloud(points: np.ndarray, label: str) -> np.ndarray:
    points = np.asarray(points, dtype="float64")
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError(f"{label} must have finite XYZ coordinates")
    return points


def fit_rigid(
    scan: np.ndarray,
    target: np.ndarray,
    normals: np.ndarray,
    initial: Pose,
    *,
    max_distance_m: float,
    huber_m: float,
    index: Correspondences | None = None,
) -> Fit:
    scan, target, normals = (
        _cloud(scan, "scan"),
        _cloud(target, "controls"),
        _cloud(normals, "normals"),
    )
    if (
        len(normals) != len(target)
        or not np.isfinite([max_distance_m, huber_m]).all()
        or (max_distance_m <= 0 or huber_m <= 0)
    ):
        raise ValueError(
            "registration needs one unit normal per control and positive fit distances"
        )
    if min(len(scan), len(target)) < MIN_PAIRS:
        return Fit("unknown", None, "too few scan or control points", None, 0)
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths == 0):
        raise ValueError("control normals must be nonzero")
    normals = normals / lengths[:, None]
    index = index or Correspondences(target)
    pose = initial
    rms = None
    for _ in range(60):
        rotated = scan @ pose.rotation().T
        positioned = rotated + np.array((pose.x, pose.y, pose.z))
        match, squared = index.nearest(positioned)
        valid = squared <= max_distance_m**2
        count = int(valid.sum())
        if count < max(MIN_PAIRS, MIN_COVERAGE * len(scan)):
            return Fit("unknown", None, "insufficient scan overlap with the controls", None, count)
        q = target[match[valid]]
        n = normals[match[valid]]
        r = np.einsum("ij,ij->i", positioned[valid] - q, n)
        point = rotated[valid]
        jacobian = np.column_stack((n, -n[:, 0] * point[:, 1] + n[:, 1] * point[:, 0]))
        weights = np.sqrt(np.minimum(1, huber_m / np.maximum(np.abs(r), 1e-15)))
        weighted = jacobian * weights[:, None]
        # Express yaw as metres of motion at the RMS horizontal lever arm, so its
        # sensitivity can be compared with translation without erasing weak columns.
        lever = float(np.sqrt(np.mean(np.sum(point[:, :2] ** 2, axis=1))))
        rms = float(np.sqrt(np.mean(r * r)))
        if lever == 0 or len(np.unique(match[valid])) < MIN_PAIRS:
            return Fit(
                "unknown", None, "four parameters are not observable from the controls", rms, count
            )
        weighted[:, 3] /= lever
        delta, _, rank, _ = np.linalg.lstsq(weighted, -r * weights, rcond=MIN_SENSITIVITY)
        if rank != 4:
            return Fit(
                "unknown", None, "four parameters are not observable from the controls", rms, count
            )
        dx, dy, dz, heading_motion = delta
        heading = heading_motion / lever
        if max(abs(dx), abs(dy), abs(dz), abs(heading)) < 1e-7:
            if rms > MAX_RMS_M:
                return Fit("unknown", None, "registration RMS exceeds 0.10 m", rms, count)
            return Fit("pass", pose, None, rms, count)
        pose = Pose(
            x=pose.x + dx,
            y=pose.y + dy,
            z=pose.z + dz,
            heading_deg=(pose.heading_deg + math.degrees(heading)) % 360,
        )
    return Fit("unknown", None, "registration did not converge", rms, count)


def search_headings(
    scan: np.ndarray,
    target: np.ndarray,
    normals: np.ndarray,
    rough: Pose,
    *,
    max_distance_m: float,
    huber_m: float,
) -> Fit:
    """Score every integral grid yaw and refine spatially separate candidates."""
    if min(len(scan), len(target)) < MIN_PAIRS:
        return Fit("unknown", None, "too few scan or control points", None, 0)
    sample = scan[:: max(1, math.ceil(len(scan) / 2_000))]
    index = Correspondences(target)
    scores = []
    for angle in range(360):
        pose = rough.model_copy(update={"heading_deg": float(angle)})
        _, distances = index.nearest(pose.forward(sample))
        scores.append((float(np.mean(np.minimum(distances, max_distance_m**2))), angle))
    candidates = []
    for _, angle in sorted(scores):
        if all(abs((angle - prior + 180) % 360 - 180) >= 15 for prior in candidates):
            candidates.append(angle)
        if len(candidates) == 4:
            break
    outcomes = [
        fit_rigid(
            scan,
            target,
            normals,
            rough.model_copy(update={"heading_deg": float(angle)}),
            max_distance_m=max_distance_m,
            huber_m=huber_m,
            index=index,
        )
        for angle in candidates
    ]
    accepted = sorted((fit for fit in outcomes if fit.pose is not None), key=lambda fit: fit.rms_m)
    if not accepted:
        return outcomes[0]
    best = accepted[0]
    for other in accepted[1:]:
        yaw = abs((other.pose.heading_deg - best.pose.heading_deg + 180) % 360 - 180)
        translation = math.dist(
            (other.pose.x, other.pose.y, other.pose.z),
            (best.pose.x, best.pose.y, best.pose.z),
        )
        if (yaw > 0.2 or translation > 0.02) and other.rms_m - best.rms_m < 0.01:
            return Fit(
                "unknown",
                None,
                "separate alignments fit the controls equally well",
                best.rms_m,
                best.inliers,
            )
    return best
