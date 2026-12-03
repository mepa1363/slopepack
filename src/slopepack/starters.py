"""Starter layouts: three deterministic ideas for a new yard (spec §7.3).

Each layout is a list of design ops with `origin: "template"`. The same lot, seed and day give
the same ops, byte for byte. Ids come from a hash of the seed, the layout and the role of the
item, never from a clock or a random source.

What it uses: the parcel, the house footprints and the ground surface. The yard side is the side
of the house with the most free parcel area (ties: south, west, east, north). Terrace levels are
the mean ground under each footprint, so they come from the data and carry `src: "engine"`.
It does not use the sun map, the slope classes or a back door yet (spec §7.3 names them): the
ground heights, the largest footprint and the parcel decide today.

Starters are ideas, not designs checked against rules: every op's note says so. When the ground
has no data under a layout, that layout carries no ops and says why (never a guessed level).
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon, box, mapping
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack import objects
from slopepack.canonical import canonical_json
from slopepack.design import Surface

SIDES = ("S", "W", "E", "N")  # tie order: south yards get the most sun
GAP_TO_HOUSE_M = 0.3  # a terrace stays this far from the house wall
GAP_BETWEEN_M = 0.5  # room between two terraces for a wall
PARCEL_MARGIN_M = 0.5  # nothing is placed closer than this to the parcel edge
MIN_STAMP_AREA_M2 = 4.0
LEVEL_DIGITS = 2  # terrace levels are rounded to 0.01 m, finer than the ground data can claim


@dataclass(frozen=True)
class Starter:
    key: str
    title: str
    blurb: str
    ops: tuple[dict[str, Any], ...]
    reason: str | None = None  # why there are no ops (unknown, never guessed)


@dataclass(frozen=True)
class _Frame:
    """The yard side as a frame: `u` runs along the house edge, `v` runs out from it."""

    side: str
    edge: float  # coordinate of the house wall on the side's axis
    centre: float  # coordinate of the middle of the house along the other axis

    def rect(self, u0: float, u1: float, v0: float, v1: float) -> Polygon:
        c = self.centre
        if self.side == "N":
            return box(c + u0, self.edge + v0, c + u1, self.edge + v1)
        if self.side == "S":
            return box(c + u0, self.edge - v1, c + u1, self.edge - v0)
        if self.side == "E":
            return box(self.edge + v0, c + u0, self.edge + v1, c + u1)
        return box(self.edge - v1, c + u0, self.edge - v0, c + u1)

    def point(self, u: float, v: float) -> tuple[float, float]:
        x, y = self.rect(u, u, v, v).bounds[:2]
        return (x, y)

    @property
    def heading_along_edge(self) -> float:
        return 90.0 if self.side in ("N", "S") else 0.0


def ops_sha256(ops: Sequence[dict[str, Any]]) -> str:
    """The hash of an op list: canonical JSON, so it is the same in every language."""
    return hashlib.sha256(canonical_json(list(ops)).encode()).hexdigest()


def _mint(seed: int, salt: str, slot: str, key: str, role: str) -> str:
    text = f"slopepack-starter:{seed}:{salt}:{slot}:{key}:{role}"
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _free_area(parcel: BaseGeometry, house: BaseGeometry, side: str) -> float:
    pa, ha = parcel.bounds, house.bounds
    region = {
        "N": box(pa[0], ha[3], pa[2], pa[3]),
        "S": box(pa[0], pa[1], pa[2], ha[1]),
        "E": box(ha[2], pa[1], pa[2], pa[3]),
        "W": box(pa[0], pa[1], ha[0], pa[3]),
    }[side]
    return parcel.intersection(region).area


def _frame(parcel: BaseGeometry, house: BaseGeometry | None) -> _Frame:
    if house is None:  # no house known: lay out from the parcel's south edge
        b = parcel.bounds
        return _Frame("N", b[1] + PARCEL_MARGIN_M, (b[0] + b[2]) / 2)
    side = max(SIDES, key=lambda s: (_free_area(parcel, house, s), -SIDES.index(s)))
    b = house.bounds
    edge = {"N": b[3], "S": b[1], "E": b[2], "W": b[0]}[side]
    centre = (b[0] + b[2]) / 2 if side in ("N", "S") else (b[1] + b[3]) / 2
    return _Frame(side, edge, centre)


def _largest(geometry: BaseGeometry) -> Polygon | None:
    parts = [g for g in getattr(geometry, "geoms", [geometry]) if isinstance(g, Polygon)]
    return max(parts, key=lambda p: p.area, default=None)


def _mean_ground(surface: Surface, geometry: BaseGeometry) -> float | None:
    """The mean of the ground heights of the cells whose centres are inside the shape."""
    t, (rows, cols) = surface.transform, surface.z.shape
    x0, y0, x1, y1 = geometry.bounds
    c0, c1 = max(0, int((x0 - t.c) / t.a) - 1), min(cols, int((x1 - t.c) / t.a) + 2)
    r0, r1 = max(0, int((t.f - y1) / t.a) - 1), min(rows, int((t.f - y0) / t.a) + 2)
    if c0 >= c1 or r0 >= r1:
        return None
    ci, ri = np.meshgrid(np.arange(c0, c1), np.arange(r0, r1))
    xs, ys = t.c + (ci + 0.5) * t.a, t.f - (ri + 0.5) * t.a
    inside = contains_xy(geometry, xs, ys)
    z, mask = surface.z[r0:r1, c0:c1], surface.mask[r0:r1, c0:c1]
    usable = inside & (mask > 0) & np.isfinite(z)
    if not usable.any():
        return None
    return round(float(z[usable].mean()), LEVEL_DIGITS)


class _Builder:
    def __init__(
        self,
        key: str,
        title: str,
        seed: int,
        salt: str,
        day: str,
        slot: str,
        parcel: BaseGeometry,
        house: BaseGeometry | None,
        surface: Surface,
    ) -> None:
        self.key, self.title, self.seed, self.salt = key, title, seed, salt
        self.day, self.slot = day, slot
        self.surface = surface
        self.ops: list[dict[str, Any]] = []
        self.stamps: list[Polygon] = []
        self.things: list[BaseGeometry] = []
        self.blocked: BaseGeometry = (
            house.buffer(GAP_TO_HOUSE_M) if house is not None else Polygon()
        )
        self.allowed = parcel.buffer(-PARCEL_MARGIN_M)
        self.problem: str | None = None

    def _meta(self, role: str, note: str) -> dict[str, Any]:
        return {
            "op_id": _mint(self.seed, self.salt, self.slot, self.key, f"op:{role}"),
            "origin": "template",
            "at": self.day,
            "note": note,
        }

    def option(self, create: bool) -> None:
        self.ops.append(
            {
                "op": "set_option",
                **self._meta("option", f"Starter idea: {self.title}"),
                "action": "create" if create else "rename",
                "slot": self.slot,
                "name": self.title,
            }
        )

    def _fit(self, shape: Polygon, taken: Sequence[BaseGeometry]) -> Polygon | None:
        free = shape.intersection(self.allowed).difference(self.blocked)
        for other in taken:
            free = free.difference(other.buffer(GAP_BETWEEN_M / 2))
        return _largest(free)

    def stamp(self, role: str, shape: Polygon) -> bool:
        fitted = self._fit(shape, self.stamps)
        if fitted is None or fitted.area < MIN_STAMP_AREA_M2:
            return False
        level = _mean_ground(self.surface, fitted)
        if level is None:
            self.problem = "There is no ground data under this layout, so its levels are unknown."
            return False
        self.stamps.append(fitted)
        self.ops.append(
            {
                "op": "add",
                **self._meta(role, f"Starter idea: {self.title}, {role}"),
                "target": "stamp",
                "id": _mint(self.seed, self.salt, self.slot, self.key, role),
                "kind": "terrace",
                "option": self.slot,
                "geometry_projected": mapping(fitted.normalize()),
                "values": {"level_m": {"v": level, "src": "engine"}},
            }
        )
        return True

    def thing(self, role: str, kind: str, at: tuple[float, float], heading: float) -> bool:
        params = objects.default_params(kind)
        geometry = objects.build_geometry(kind, at[0], at[1], heading, params)
        taken = [*self.stamps, *self.things]
        if not self.allowed.contains(geometry) or geometry.intersects(self.blocked):
            return False
        if any(geometry.intersects(t) for t in taken):
            return False
        self.things.append(geometry)
        self.ops.append(
            {
                "op": "add",
                **self._meta(role, f"Starter idea: {self.title}, {role}"),
                "target": "object",
                "id": _mint(self.seed, self.salt, self.slot, self.key, role),
                "kind": kind,
                "option": self.slot,
                "heading_deg": heading,
                "geometry_projected": mapping(geometry.normalize()),
                "values": {n: {"v": p["value"], "src": "default"} for n, p in params.items()},
            }
        )
        return True

    def done(self, blurb: str) -> Starter:
        if self.problem or not self.stamps:
            reason = self.problem or "There is no room beside the house for this layout."
            return Starter(self.key, self.title, blurb, (), reason)
        return Starter(self.key, self.title, blurb, tuple(self.ops))


def layouts(
    parcel: BaseGeometry,
    houses: Sequence[BaseGeometry],
    surface: Surface,
    *,
    seed: int,
    day: str,
    slot: str = "A",
    create: bool = False,
    salt: str = "",
) -> list[Starter]:
    """The three starters for a lot. With `create`, each starts by creating `slot` (a free slot);
    otherwise it renames the existing `slot`. `day` is the op date (YYYY-MM-DD). `salt` is mixed
    into every id: pass a hash of the draft so a second application (another slot, or after the
    items were removed) gets new ids. The yard side comes from the largest footprint; all
    footprints keep the layouts clear."""
    house = unary_union(list(houses)) if houses else None
    main = (
        max(houses, key=lambda h: h.area) if houses else None
    )  # detached garages do not set the yard side
    f = _frame(parcel, main)
    along = f.heading_along_edge
    out: list[Starter] = []

    def start(key: str, title: str) -> _Builder:
        b = _Builder(key, title, seed, salt, day, slot, parcel, house, surface)
        b.option(create)
        return b

    b = start("level_patio", "Level patio by the house")
    b.stamp("patio", f.rect(-2.5, 2.5, GAP_TO_HOUSE_M, 4.8))
    b.thing("planting bed", "planting", f.point(0, 5.8), along)
    b.thing("fire pit", "fire_pit", f.point(0, 8.5), 0.0)
    out.append(b.done("A flat patio next to the house, with a planting bed and a fire pit."))

    b = start("terraced_garden", "Terraced garden")
    b.stamp("upper terrace", f.rect(-4, 4, GAP_TO_HOUSE_M, 3.8))
    b.stamp("lower terrace", f.rect(-4, 4, 4.3, 8.3))
    b.thing("planting bed", "planting", f.point(0, 9.6), along)
    out.append(
        b.done("Two terraces that follow the slope down from the house, with a planting bed.")
    )

    b = start("low_maintenance", "Low-maintenance")
    b.stamp("small patio", f.rect(-1.75, 1.75, GAP_TO_HOUSE_M, 3.8))
    b.thing("planting bed left", "planting", f.point(-2.0, 4.8), along)
    b.thing("planting bed right", "planting", f.point(2.0, 4.8), along)
    out.append(b.done("A small patio with two planting beds that need little care."))
    return out
