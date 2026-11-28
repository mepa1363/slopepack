"""Float64 scene geometry in local ENU, shared by all transport writers."""

import math
from collections.abc import Iterable, Iterator
from typing import Literal

import numpy as np
from shapely import constrained_delaunay_triangles, prepare
from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack.design import Surface
from slopepack.packschema import Origin
from slopepack.scene_contract import Geometry, Point3
from slopepack.terrain import sample_bilinear

Point2 = tuple[float, float]
Face = tuple[Point3, Point3, Point3]


class Mesh:
    def __init__(self) -> None:
        self.positions: dict[Point3, int] = {}
        self.indices: list[int] = []

    def add(self, vertices: Iterable[Point3]) -> None:
        self.indices.extend(
            self.positions.setdefault(point, len(self.positions)) for point in vertices
        )

    def geometry(
        self, label: str, primitive: Literal["triangles", "lines"] = "triangles"
    ) -> Geometry:
        if not self.indices:
            raise ValueError(f"{label}: missing geometry")
        return Geometry(primitive=primitive, vertices=list(self.positions), indices=self.indices)


def terrain_faces(surface: Surface, origin: Origin) -> Iterator[Face]:
    # Match the viewer's cell-centre mesh, including the SW–NE diagonal and nodata gaps.
    z = surface.z
    valid = np.isfinite(z) & (surface.mask > 0)
    rows, cols = np.nonzero(valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:])
    t = surface.transform
    east = t.c - origin.e + t.a * (np.arange(z.shape[1], dtype=np.float64) + 0.5)
    north = t.f - origin.n + t.e * (np.arange(z.shape[0], dtype=np.float64) + 0.5)
    for r, c in zip(rows, cols, strict=True):
        e, next_e = float(east[c]), float(east[c + 1])
        n, next_n = float(north[r]), float(north[r + 1])
        a = (e, n, float(z[r, c]) - origin.h)
        b = (next_e, n, float(z[r, c + 1]) - origin.h)
        d = (e, next_n, float(z[r + 1, c]) - origin.h)
        f = (next_e, next_n, float(z[r + 1, c + 1]) - origin.h)
        yield a, d, b
        yield b, d, f


def _polygons(geometry: BaseGeometry) -> Iterator[Polygon]:
    if geometry.is_empty:
        return
    if isinstance(geometry, Polygon):
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from _polygons(part)


def _triangles(geometry: BaseGeometry) -> Iterator[tuple[Point2, Point2, Point2]]:
    for polygon in _polygons(geometry):
        for face in constrained_delaunay_triangles(polygon).geoms:
            a, b, c, _ = face.exterior.coords
            if not face.exterior.is_ccw:
                b, c = c, b
            yield a, b, c


def level_mesh(geometry: BaseGeometry, height: float, label: str) -> Geometry:
    mesh = Mesh()
    for triangle in _triangles(geometry):
        mesh.add((x, y, height) for x, y in triangle)
    return mesh.geometry(label)


def _clip_height(face: Face, points: Iterable[Point2]) -> Iterator[Point3]:
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = face
    ux, uy = bx - ax, by - ay
    vx, vy = cx - ax, cy - ay
    area = ux * vy - uy * vx
    for x, y in points:
        u = ((x - ax) * vy - (y - ay) * vx) / area
        v = (ux * (y - ay) - uy * (x - ax)) / area
        yield x, y, az + u * (bz - az) + v * (cz - az)


def surface_mesh(
    surface: Surface,
    origin: Origin,
    region: BaseGeometry | None = None,
    *,
    clip_inside: bool = False,
    label: str = "terrain",
) -> Geometry:
    """Clip original faces in plan, keeping their original piecewise planar elevations."""
    mesh = Mesh()
    if region is not None:
        prepare(region)
    covered_area = 0.0
    for face in terrain_faces(surface, origin):
        if region is None:
            mesh.add(face)
            continue
        plan = Polygon([(p[0], p[1]) for p in face])
        if not region.intersects(plan):
            if not clip_inside:
                mesh.add(face)
            continue
        intersection = region.intersection(plan)
        covered_area += intersection.area
        clipped = intersection if clip_inside else plan.difference(region)
        for triangle in _triangles(clipped):
            mesh.add(_clip_height(face, triangle))
    if region is not None and not math.isclose(covered_area, region.area, abs_tol=1e-6):
        raise ValueError(f"{label}: missing ground under part of the geometry")
    return mesh.geometry(label)


def ground_height(surface: Surface, origin: Origin, point: Point2) -> float:
    x, y = point
    return sample_bilinear(surface.z, surface.transform, x + origin.e, y + origin.n) - origin.h


def draped_lines(
    surface: Surface, origin: Origin, lines: Iterable[LineString], label: str
) -> Geometry:
    mesh = Mesh()
    for line in lines:
        for a, b in zip(line.coords[:-1], line.coords[1:], strict=True):
            count = max(1, math.ceil(math.dist(a, b) / (surface.cell / 2)))
            points = []
            for k in range(count + 1):
                frac = k / count
                x, y = (a[0] + frac * (b[0] - a[0]), a[1] + frac * (b[1] - a[1]))
                z = ground_height(surface, origin, (x, y))
                if not math.isfinite(z):
                    raise ValueError(f"{label}: missing ground for line geometry")
                points.append((x, y, z))
            for start, end in zip(points[:-1], points[1:], strict=True):
                mesh.add((start, end))
    return mesh.geometry(label, "lines")


def outlines(geometry: BaseGeometry) -> Iterator[LineString]:
    for polygon in _polygons(geometry):
        for ring in (polygon.exterior, *polygon.interiors):
            yield LineString(ring.coords)


def grading_region(terraces: Iterable[BaseGeometry]) -> BaseGeometry:
    region = unary_union(list(terraces))
    if region.is_empty:
        raise ValueError("selected manual option has no effective terrace geometry")
    return region
