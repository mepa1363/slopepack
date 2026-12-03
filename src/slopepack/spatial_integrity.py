"""Shared physical constraints for the portable compiler and packaged editor."""

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from affine import Affine
from rasterio.features import shapes
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, MultiPoint, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack.design import Surface, effective_geometry
from slopepack.grading import (
    ROLE_DESIGNED,
    TerraceSpec,
    grid_of,
    rasterize_stamps,
    specs_from_stamps,
)
from slopepack.options import OPTIONS, Options, Terrace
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


@dataclass(frozen=True)
class GradingIssue:
    feature_id: str
    code: str
    message: str
    geometry: BaseGeometry


def grading_issues(
    options: Options, site: dict, surface: Surface, selection: str | None = None
) -> Iterable[GradingIssue]:
    parcel = shape(site["parcel"]["geometry"])
    roofs = unary_union([shape(f["geometry"]) for f in site["footprints"]])
    keep_union = unary_union([k.geometry for k in options.keep])
    footprints = [
        (obj, effective_geometry(obj, keep_union) if isinstance(obj, Terrace) else obj.geometry)
        for obj in [*options.terraces, *options.walls]
        if selection is None or obj.option == selection
    ]
    for obj, footprint in footprints:
        if footprint.is_empty:
            yield GradingIssue(
                obj.id, "empty_design", "protected cutouts leave an empty design", obj.geometry
            )
            continue
        outside = footprint.difference(parcel)
        if not outside.is_empty:
            yield GradingIssue(obj.id, "outside_parcel", "extends outside the parcel", outside)
        overlap = obj.geometry.intersection(roofs)
        if not overlap.is_empty:
            yield GradingIssue(obj.id, "protected", "intersects a protected roofline", overlap)
    support = supported_region(surface)
    yield from stamp_issues(options, site, surface, selection, support)
    for obj, footprint in footprints:
        if footprint.is_empty:
            continue
        if isinstance(obj, Terrace):
            missing = footprint.difference(support)
            if not missing.is_empty:
                yield GradingIssue(
                    obj.id, "unsupported", "missing or inferred ground under terrace", missing
                )
            continue
        # A sample on the edge of measured coverage may select an unmeasured quad.
        if not support.contains_properly(footprint):
            missing = footprint.difference(support).union(footprint.intersection(support.boundary))
            yield GradingIssue(
                obj.id, "unsupported", "missing or inferred ground along wall", missing
            )
        for keep in options.keep:
            overlap = footprint.intersection(keep.geometry)
            if not overlap.is_empty:
                yield GradingIssue(obj.id, "protected", f"intersects protected {keep.id}", overlap)


def _batter_region(surface: Surface, spec: TerraceSpec) -> BaseGeometry:
    """The batter of one terrace stamp as the centres of its cells (a cell is in the batter by
    its centre, so the edge can be one cell off; a cell square would overstate it by half a cell
    and refuse a design that is fine), or an empty geometry."""
    grid = grid_of(surface.transform, surface.z.shape)
    result = rasterize_stamps(surface.z, grid, [spec])
    mask = (result.role == ROLE_DESIGNED) & (result.owner == -1)
    if not mask.any():
        return GeometryCollection()
    x, y = grid.centres()
    return MultiPoint(list(zip(x[mask].tolist(), y[mask].tolist(), strict=True)))


def stamp_issues(
    options: Options,
    site: dict,
    surface: Surface,
    selection: str | None = None,
    support: BaseGeometry | None = None,
) -> Iterable[GradingIssue]:
    """Terrace stamps (pad and batter) against the parcel, the rooflines, keep areas and the
    measured ground. Concept brushes make no issues: they feed no check."""
    parcel = shape(site["parcel"]["geometry"])
    roofs = unary_union([shape(f["geometry"]) for f in site["footprints"]])
    support = support if support is not None else supported_region(surface)
    for opt in OPTIONS:
        if selection is not None and opt != selection:
            continue
        for spec in specs_from_stamps(options.stamps, opt):
            if not isinstance(spec, TerraceSpec):
                continue
            pad = Polygon(spec.ring)
            region = unary_union([pad, _batter_region(surface, spec)])
            outside = region.difference(parcel)
            if not outside.is_empty:
                yield GradingIssue(spec.id, "outside_parcel", "extends outside the parcel", outside)
            overlap = region.intersection(roofs)
            if not overlap.is_empty:
                yield GradingIssue(spec.id, "protected", "intersects a protected roofline", overlap)
            for keep in options.keep:
                overlap = region.intersection(keep.geometry)
                if not overlap.is_empty:
                    yield GradingIssue(
                        spec.id, "protected", f"intersects protected {keep.id}", overlap
                    )
            missing = region.difference(support)
            if not missing.is_empty:
                yield GradingIssue(
                    spec.id, "unsupported", "missing or inferred ground under terrace", missing
                )


def validate_grading(
    options: Options, site: dict, surface: Surface, selection: str | None = None
) -> None:
    if issue := next(iter(grading_issues(options, site, surface, selection)), None):
        separator = " " if issue.code in {"outside_parcel", "protected"} else ": "
        raise ValueError(f"{issue.feature_id}{separator}{issue.message}")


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
