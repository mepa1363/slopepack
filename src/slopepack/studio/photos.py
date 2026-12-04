"""The homeowner's own photos, and the design drawn over them (ADR 0026).

A photo is private to the lot folder: it is stored under `.studio/photos/` by its SHA-256 and no
pipeline step, check, export or delivery reads it. The overlay is an illustration. The camera pose
is `inferred` from point pairs the homeowner makes, and the result always says `illustrative`.
When the pose is `unknown` there are no outlines.
"""

import hashlib
import math
import os
import re
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

from slopepack import paint as ground_paint
from slopepack.camera import Camera, project_to_pixel
from slopepack.exif import Intrinsics, read_jpeg_intrinsics
from slopepack.object_checks import sample_point
from slopepack.photo_pose import Pair, PoseResult, solve_pose
from slopepack.project import LotPaths
from slopepack.steps.check import _surface
from slopepack.studio import engine
from slopepack.studio.core import StudioError, studio_dir, trusted
from slopepack.studio.design import imported_options

PHOTO_DIR = "photos"
OMITTED = ("features", "plants")  # design parts the overlay does not draw
MAX_PHOTO = 25 * 1024 * 1024
PHOTO_ID = r"[0-9a-f]{64}"
SEGMENT_M = 0.5  # outlines are cut into pieces this long so a slope shows in the line
PIXEL_DECIMALS = 3

Ground = Callable[[float, float], float]  # absolute height at EPSG:2955 x, y; NaN when unknown
Line = list[tuple[float, float]]


def _folder(lot: LotPaths) -> Path:
    return studio_dir(lot) / PHOTO_DIR


def store_photo(lot: LotPaths, data: bytes) -> dict:
    """Save a JPEG by its hash. The id is the SHA-256, so the same photo is stored once."""
    try:
        intrinsics = read_jpeg_intrinsics(data)
    except ValueError as err:
        raise StudioError("file_type", f"Choose a JPEG photo. {err}.") from err
    digest = hashlib.sha256(data).hexdigest()
    folder = _folder(lot)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{digest}.jpg"
    if not path.is_file():
        # A unique temporary name, so two uploads of the same bytes cannot write one file.
        handle, name = tempfile.mkstemp(dir=folder, prefix=f"{digest}.", suffix=".tmp")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            os.replace(name, path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
    return {
        "id": digest,
        "width_px": intrinsics.width_px,
        "height_px": intrinsics.height_px,
        "focal_px": intrinsics.focal_px,
        "focal_35mm": intrinsics.focal_35mm,
        "lens_model": intrinsics.lens_model,
        "orientation": intrinsics.orientation,
        "ultra_wide": intrinsics.ultra_wide,
    }


def photo_path(lot: LotPaths, photo_id: str) -> Path:
    if not re.fullmatch(PHOTO_ID, photo_id):
        raise KeyError("photo")
    path = _folder(lot) / f"{photo_id}.jpg"
    if not path.is_file() or path.is_symlink():
        raise KeyError("photo")
    return path


def _origin(pairs: Sequence[dict]) -> tuple[float, float, float]:
    """A whole-metre local origin near the paired points, so the solve works in small numbers."""
    points = np.array([p["point"] for p in pairs], dtype=np.float64)
    return tuple(float(v) for v in np.round(points.mean(axis=0)))  # type: ignore[return-value]


def solve(
    data: bytes, pairs: Sequence[dict]
) -> tuple[Intrinsics, tuple[float, float, float], PoseResult]:
    """Solve the pose in a local frame (the origin subtracted from EPSG:2955 and CGVD2013)."""
    try:
        intrinsics = read_jpeg_intrinsics(data)
    except ValueError as err:
        raise StudioError("file_type", f"This photo cannot be read. {err}.") from err
    origin = _origin(pairs) if pairs else (0.0, 0.0, 0.0)
    local = [
        Pair(p["u"], p["v"], tuple(c - o for c, o in zip(p["point"], origin, strict=True)))
        for p in pairs
    ]
    result = solve_pose(
        local,
        intrinsics.width_px,
        intrinsics.height_px,
        intrinsics.focal_px,
        ultra_wide=intrinsics.ultra_wide,
    )
    return intrinsics, origin, result


def _summary(result: PoseResult) -> dict:
    return {
        "status": result.status,
        "reason": result.reason,
        "label": result.label,
        "params": result.params,
        "fit_rms_px": result.fit_rms_px,
        "held_out_px": result.held_out_px,
        "gate_px": result.gate_px,
        "lines": [],
        "omitted": list(OMITTED),
    }


def _outline_lines(geometry, segment: float = SEGMENT_M) -> list[Line]:
    """Coordinate sequences to draw for a line or polygon (every ring), cut into short pieces."""
    cut = shapely.segmentize(geometry, segment)
    if cut.geom_type in ("Polygon", "MultiPolygon"):
        cut = shapely.boundary(cut)
    return [list(part.coords) for part in shapely.get_parts(cut) if part.geom_type == "LineString"]


def _paint_outlines(paint: dict) -> dict[str, list[Line]]:
    cell = ground_paint.CELL_M
    boxes: dict[int, list] = {}
    for j, i0, n, c in paint["runs"]:
        boxes.setdefault(c, []).append(
            shapely.box(i0 * cell, j * cell, (i0 + n) * cell, (j + 1) * cell)
        )
    return {
        f"paint:{ground_paint.CLASSES[c]}": _outline_lines(shapely.union_all(items))
        for c, items in sorted(boxes.items())
    }


def overlay_lines(
    camera: Camera,
    origin: tuple[float, float, float],
    draft: dict,
    option: str,
    ground: Ground,
) -> list[dict]:
    """Outlines of the option's objects, terrace stamps and the paint, in photo pixels.

    Objects and paint sit on the ground at their outline; a stamp sits at its own level. The
    outline is not the object's height. A line is split where a point is behind the camera or the
    ground there is unknown.
    """
    oe, on, oh = origin

    def project(x: float, y: float, z: float) -> tuple[float, float] | None:
        if not math.isfinite(z):
            return None
        hit = project_to_pixel((x - oe, y - on, z - oh), camera)
        return (
            None if hit is None else (round(hit[0], PIXEL_DECIMALS), round(hit[1], PIXEL_DECIMALS))
        )

    def lines(
        identifier: str, kind: str, outlines: list[Line], height: Callable[[float, float], float]
    ) -> list[dict]:
        out = []
        for coords in outlines:
            piece: list[list[float]] = []
            for x, y, *_ in coords:
                pixel = project(x, y, height(x, y))
                if pixel is None:
                    if len(piece) >= 2:
                        out.append({"id": identifier, "kind": kind, "points": piece})
                    piece = []
                else:
                    piece.append([pixel[0], pixel[1]])
            if len(piece) >= 2:
                out.append({"id": identifier, "kind": kind, "points": piece})
        return out

    result: list[dict] = []
    for item in draft.get("objects", []):
        if item["option"] == option:
            outlines = _outline_lines(shape(item["geometry_projected"]))
            result += lines(item["id"], "object", outlines, ground)
    for stamp in draft.get("stamps", []):
        if stamp["option"] == option and stamp.get("kind") == "terrace":
            level = float(stamp["params"]["level_m"]["value"])
            outlines = _outline_lines(shape(stamp["geometry_projected"]))
            result += lines(stamp["id"], "stamp", outlines, lambda _x, _y, z=level: z)
    if draft.get("paint"):
        for identifier, outlines in _paint_outlines(draft["paint"]).items():
            result += lines(identifier, "paint", outlines, ground)
    return result


def compute_pose(
    data: bytes, pairs: Sequence[dict], draft: dict, option: str, ground: Ground
) -> dict:
    """Solve the pose and, when it is `inferred`, draw the option over the photo."""
    _, origin, result = solve(data, pairs)
    response = _summary(result)
    if result.camera is not None:
        response["lines"] = overlay_lines(result.camera, origin, draft, option, ground)
    return response


def pose(lot: LotPaths, photo_id: str, option: str, pairs: Sequence[dict]) -> dict:
    """The pose route. The design and the ground are read only when the pose is `inferred`."""
    data = photo_path(lot, photo_id).read_bytes()
    _, origin, result = solve(data, pairs)
    response = _summary(result)
    if result.camera is None:
        return response
    trusted(lot)
    current = engine.state(lot)
    fused, _ = engine.require_spatial_surface(lot, current)
    with engine.engine_errors():
        surface, _ = _surface(lot, fused)
    draft = current.get("draft") or imported_options(lot)[0].model_dump(mode="json")
    response["lines"] = overlay_lines(
        result.camera, origin, draft, option, lambda x, y: sample_point(surface, x, y).z
    )
    return response
