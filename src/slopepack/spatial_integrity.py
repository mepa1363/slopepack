"""Shared physical constraints for the portable compiler and packaged editor."""

import math
from collections.abc import Iterable

import numpy as np
from affine import Affine
from rasterio.features import shapes
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack.design import Surface, effective_geometry
from slopepack.options import Options, Terrace
from slopepack.packschema import Origin
from slopepack.scene_geometry import ground_height, surface_mesh

# Numerical tolerance for geometry operations in local metres, not a survey tolerance.
ROUND_OFF_M = 1e-6


def supported_region(surface: Surface) -> BaseGeometry:
    """Plan coverage of fully measured quads, including holes and the half-cell outer inset."""
    valid = np.isfinite(surface.z) & (surface.mask == 1)
    cells = valid[1:, 1:] & valid[1:, :-1] & valid[:-1, 1:] & valid[:-1, :-1]
    if not cells.any():
        return GeometryCollection()
    transform = surface.transform @ Affine.translation(0.5, 0.5)
    return unary_union(
        [shape(g) for g, _ in shapes(cells.astype("uint8"), mask=cells, transform=transform)]
    )


def validate_grading(
    options: Options, site: dict, surface: Surface, selection: str | None = None
) -> None:
    parcel = shape(site["parcel"]["geometry"])
    roofs = [shape(f["geometry"]) for f in site["footprints"]]
    keep_union = unary_union([k.geometry for k in options.keep])
    for obj in [*options.terraces, *options.walls]:
        if selection is not None and obj.option != selection:
            continue
        footprint = (
            effective_geometry(obj, keep_union) if isinstance(obj, Terrace) else obj.geometry
        )
        if footprint.is_empty:
            raise ValueError(f"{obj.id}: protected cutouts leave an empty design")
        if not parcel.covers(footprint):
            raise ValueError(f"{obj.id} extends outside the parcel")
        if any(obj.geometry.intersects(roof) for roof in roofs):
            raise ValueError(f"{obj.id} intersects a protected roofline")
    support = supported_region(surface)
    for terrace in options.terraces:
        if selection is None or terrace.option == selection:
            footprint = effective_geometry(terrace, keep_union)
            if not support.covers(footprint):
                raise ValueError(f"{terrace.id}: missing or inferred ground under terrace")
    # Terrace construction subtracts keep polygons. Wall centre lines have no such cutout.
    for wall in options.walls:
        if selection is None or wall.option == selection:
            # A sample on the edge of measured coverage may select an unmeasured quad.
            if not support.contains_properly(wall.geometry):
                raise ValueError(f"{wall.id}: missing or inferred ground along wall")
            for keep in options.keep:
                if wall.geometry.intersects(keep.geometry):
                    raise ValueError(f"{wall.id} intersects protected {keep.id}")


def validate_exploration_ground(
    surface: Surface,
    origin: Origin,
    features: Iterable[tuple[str, BaseGeometry]],
    keep: list[tuple[str, BaseGeometry]],
    deck_start: tuple[float, float],
) -> None:
    failures = []
    support = translate(supported_region(surface), -origin.e, -origin.n)
    for name, geometry in features:
        for ident, protected in keep:
            overlap = geometry.intersection(protected)
            if not overlap.is_empty:
                failures.append(f"{name} intersects protected {ident} ({overlap.area:.2f} m²)")
        if not support.covers(geometry):
            failures.append(f"{name}: missing or inferred ground under the geometry")
            continue
        if name == "deck":
            top = ground_height(surface, origin, deck_start)
            # A linear face reaches its maximum at a clipped vertex. surface_mesh also
            # checks complete support, including holes that contain no deck corners.
            floor = surface_mesh(surface, origin, geometry, clip_inside=True, label=name)
            clearance = top - max(vertex[2] for vertex in floor.vertices)
            if not math.isfinite(clearance):
                failures.append("deck height is unknown")
            elif clearance < -ROUND_OFF_M:
                failures.append(f"minimum full-footprint deck clearance {clearance:.2f} m")
    if failures:
        raise ValueError("Unsafe exploration: " + ", ".join(failures))
