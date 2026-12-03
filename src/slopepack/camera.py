"""The portable camera and its pixel projection (ADR 0015, moved here by ADR 0021).

`slopepack.scene_contract` re-exports everything public here. This module imports nothing from
the scene contract, so Studio's photo overlay (ADR 0026) can use a camera without loading it.
"""

from math import atan, degrees, radians, tan
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy.spatial.transform import Rotation

Point3 = tuple[float, float, float]
StableID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]+:[A-Za-z0-9_.:-]+$")]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Perspective(_Contract):
    type: Literal["perspective"]
    vertical_fov_deg: float = Field(gt=0, lt=180)


class Orthographic(_Contract):
    type: Literal["orthographic"]
    vertical_span_m: float = Field(gt=0)


def _direction(vector: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm == 0:
        raise ValueError("camera eye-to-target and up vectors must have finite nonzero length")
    return vector / norm


class Camera(_Contract):
    id: StableID
    eye: Point3
    target: Point3
    up: Point3
    near_m: float = Field(gt=0)
    far_m: float = Field(gt=0)
    width_px: int = Field(gt=0, strict=True)
    height_px: int = Field(gt=0, strict=True)
    projection: Perspective | Orthographic = Field(discriminator="type")

    @model_validator(mode="after")
    def _validate_pose(self) -> "Camera":
        if self.near_m >= self.far_m:
            raise ValueError("camera near plane must precede far plane")
        self.basis()
        return self

    def basis(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return right, corrected up and forward unit vectors in ENU."""
        forward = _direction(np.subtract(self.target, self.eye, dtype=np.float64))
        right = np.cross(forward, _direction(np.asarray(self.up, dtype=np.float64)))
        if np.linalg.norm(right) < 1e-8:
            raise ValueError("camera aim and up vectors are collinear or nearly collinear")
        right = _direction(right)
        return right, np.cross(right, forward), forward

    @property
    def aspect(self) -> float:
        return self.width_px / self.height_px


def project_to_pixel(point: Point3, camera: Camera) -> Point3 | None:
    """Return continuous column, row and axial depth; None beyond the clipping planes."""
    right, up, forward = camera.basis()
    offset = np.subtract(point, camera.eye, dtype=np.float64)
    depth = float(offset @ forward)
    if not camera.near_m <= depth <= camera.far_m:
        return None
    projection = camera.projection
    if isinstance(projection, Perspective):
        half_height = depth * tan(radians(projection.vertical_fov_deg) / 2)
    else:
        half_height = projection.vertical_span_m / 2
    pixels_per_m = camera.height_px / (2 * half_height)
    return (
        camera.width_px / 2 + float(offset @ right) * pixels_per_m,
        camera.height_px / 2 - float(offset @ up) * pixels_per_m,
        depth,
    )


def pinhole_camera(
    id: str,
    rotvec: tuple[float, float, float] | np.ndarray,
    center: Point3 | np.ndarray,
    f_px: float,
    w: int,
    h: int,
    *,
    near_m: float = 0.1,
    far_m: float = 10_000.0,
) -> Camera:
    """The camera of the pinhole model u = w/2 + f x/z, v = h/2 + f y/z.

    The camera frame has x to the right, y down and z forward; a world point p has camera
    coordinates R (p - center), where R is the rotation of the vector ``rotvec``. So the forward
    direction is R^T z and image up is -R^T y. The vertical field of view is 2 atan(h / 2 / f),
    so `project_to_pixel` gives the same pixels as the pinhole formula.
    """
    rotation = Rotation.from_rotvec(np.asarray(rotvec, dtype=np.float64)).as_matrix()
    eye = np.asarray(center, dtype=np.float64)
    forward = rotation.T @ np.array([0.0, 0.0, 1.0])
    up = -(rotation.T @ np.array([0.0, 1.0, 0.0]))
    return Camera(
        id=id,
        eye=tuple(float(v) for v in eye),
        target=tuple(float(v) for v in eye + forward),
        up=tuple(float(v) for v in up),
        near_m=near_m,
        far_m=far_m,
        width_px=w,
        height_px=h,
        projection=Perspective(
            type="perspective", vertical_fov_deg=degrees(2 * atan(h / 2 / f_px))
        ),
    )
