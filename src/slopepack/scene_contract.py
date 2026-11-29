"""Version 1 of the read-only portable scene and camera contract (ADR 0015)."""

from math import radians, tan
from typing import Annotated, Literal

import numpy as np
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from slopepack.packschema import Origin
from slopepack.provenance import Provenance, Status

Point3 = tuple[float, float, float]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
StableID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]+:[A-Za-z0-9_.:-]+$")]
Description = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class AssetRef(_Contract):
    path: str
    sha256: Digest

    @field_validator("path")
    @classmethod
    def _relative_path(cls, value: str) -> str:
        if (
            any(part in ("", ".", "..") for part in value.split("/"))
            or any(char in value for char in "\\:%?#")
            or any(ord(char) < 32 for char in value)
        ):
            raise ValueError("asset path must be a bundle-relative POSIX path")
        return value


class Geometry(_Contract):
    """Local ENU positions and explicitly indexed primitives."""

    primitive: Literal["triangles", "lines"]
    vertices: list[Point3] = Field(min_length=2)
    indices: list[Annotated[int, Field(ge=0, strict=True)]] = Field(min_length=2)

    @model_validator(mode="after")
    def _index_buffer(self) -> "Geometry":
        stride = 3 if self.primitive == "triangles" else 2
        if len(self.indices) % stride or max(self.indices) >= len(self.vertices):
            raise ValueError("geometry index buffer must contain complete, in-bounds primitives")
        return self


class SurfaceMask(_Contract):
    role: Literal["surface_status", "surface_source"]
    asset: AssetRef
    classes: dict[str, Annotated[int, Field(ge=0, le=255, strict=True)]] = Field(min_length=1)

    @model_validator(mode="after")
    def _distinct_codes(self) -> "SurfaceMask":
        if len(set(self.classes.values())) != len(self.classes):
            raise ValueError("surface mask codes must be distinct")
        return self


class SceneObject(_Contract):
    id: StableID
    kind: Literal[
        "terrain",
        "parcel",
        "building",
        "keep",
        "terrace",
        "wall",
        "deck",
        "planting",
        "play",
        "route",
        "prop",
        "unsupported",
    ]
    role: Literal["existing", "proposed", "decorative"]
    protected: bool = False
    provenance: list[Description] = Field(min_length=1)
    geometry: AssetRef | None = None
    visible_geometry: AssetRef | None = None
    height_basis: Literal["confirmed", "assumed", "unavailable"] | None = None
    height_provenance: Description | None = None
    height_reason: Description | None = None
    omission_reason: Description | None = None

    @model_validator(mode="after")
    def _disclosure(self) -> "SceneObject":
        if self.visible_geometry is not None and (self.kind != "terrain" or self.geometry is None):
            raise ValueError("visible geometry override applies to existing terrain")
        if self.geometry is None or self.kind == "unsupported":
            if self.geometry is not None or self.omission_reason is None:
                raise ValueError("omitted geometry requires an omission reason and no geometry")
        elif self.omission_reason is not None:
            raise ValueError("rendered geometry cannot have an omission reason")
        if self.kind == "building":
            if self.height_basis is None:
                raise ValueError("building requires a height basis")
            if self.height_basis in ("assumed", "unavailable") and self.height_reason is None:
                raise ValueError("assumed or unavailable building height requires a height reason")
            if self.height_basis == "unavailable":
                if self.height_provenance is not None:
                    raise ValueError("unavailable heights cannot carry height provenance")
            elif self.height_provenance not in self.provenance:
                raise ValueError(
                    "building height provenance must be an object provenance reference"
                )
        elif any((self.height_basis, self.height_reason, self.height_provenance)):
            raise ValueError("height fields apply to buildings")
        if self.role == "decorative" and self.protected:
            raise ValueError("decorative objects cannot be protected")
        return self


class DesignRevision(_Contract):
    kind: Literal["manual", "exploration"]
    selection: Description
    source_sha256: Digest
    deck_depth_m: float | None = Field(default=None, gt=0)
    checks: AssetRef | None = None

    @model_validator(mode="after")
    def _source_fields(self) -> "DesignRevision":
        if self.kind == "manual":
            if self.selection not in ("A", "B", "C"):
                raise ValueError("manual selection must be A, B or C")
            if self.deck_depth_m is not None:
                raise ValueError("deck depth applies to exploration revisions")
        else:
            if self.selection not in ("deck", "garden", "hybrid"):
                raise ValueError("exploration selection must be deck, garden or hybrid")
            if (self.selection in ("deck", "hybrid")) != (self.deck_depth_m is not None):
                raise ValueError("effective deck depth is required for deck and hybrid only")
            if self.checks is not None:
                raise ValueError("manual check output does not apply to exploration revisions")
        return self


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


class SceneManifest(_Contract):
    version: Literal[1]
    origin: Origin
    field_observations: AssetRef | None = None
    object_identities: AssetRef | None = None
    surface_observations: AssetRef | None = None
    accepted_surface_sha256: Digest
    design: DesignRevision | None = None
    provenance: dict[Description, Provenance]
    objects: list[SceneObject] = Field(min_length=1)
    surface_masks: list[SurfaceMask] = Field(default_factory=list)
    cameras: list[Camera] = Field(min_length=1)
    glb: AssetRef | None = None

    @model_validator(mode="after")
    def _references(self) -> "SceneManifest":
        ids = [entry.id for entry in (*self.objects, *self.cameras)]
        if len(set(ids)) != len(ids):
            raise ValueError("object and camera IDs must be unique")
        terrain = [item for item in self.objects if item.kind == "terrain"]
        if len(terrain) != 1 or terrain[0].role != "existing" or terrain[0].geometry is None:
            raise ValueError("scene requires exactly one existing terrain object with geometry")
        if terrain[0].visible_geometry is not None and (
            self.design is None or self.design.kind != "manual"
        ):
            raise ValueError("trimmed terrain requires a manual grading revision")
        roles = [mask.role for mask in self.surface_masks]
        if len(set(roles)) != len(roles):
            raise ValueError("surface mask roles must be unique")
        for item in self.objects:
            if any(key not in self.provenance for key in item.provenance):
                raise ValueError(f"{item.id}: provenance reference does not resolve")
            if item.kind == "terrain" and any(
                self.provenance[key].dims != 3 or self.provenance[key].status == Status.designed
                for key in item.provenance
            ):
                raise ValueError("accepted terrain requires 3D existing-ground provenance")
            if item.role == "proposed" and self.design is None:
                raise ValueError(f"{item.id}: proposed geometry requires a design revision")
            if item.height_provenance is not None:
                record = self.provenance[item.height_provenance]
                allowed = (
                    (Status.inferred,)
                    if item.height_basis == "assumed"
                    else (Status.measured, Status.user_confirmed)
                )
                if record.dims != 3 or record.status not in allowed:
                    raise ValueError(f"{item.id}: height provenance conflicts with height basis")
        return self


def project_to_local(point: Point3, origin: Origin) -> Point3:
    e, n, h = point
    return e - origin.e, n - origin.n, h - origin.h


def to_project(point: Point3, origin: Origin) -> Point3:
    e, n, h = point
    return e + origin.e, n + origin.n, h + origin.h


def to_three(point: Point3) -> Point3:
    e, n, h = point
    return e, h, -n


def three_to_local(point: Point3) -> Point3:
    x, y, z = point
    return x, -z, y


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
