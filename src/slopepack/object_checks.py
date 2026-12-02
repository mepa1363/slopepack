"""Engine values and checks for design objects (ADR 0023, ADR 0014, homeowner P2).

Every number about an object that depends on the ground comes from here, from the terrain
surface: the viewer and Studio never compute their own. Ground heights are bilinear samples of the
accepted surface (CGVD2013), each with the sigma of the cell class it sits on. A difference of two
ground heights uses hypot of their sigmas, an upper bound when the errors are correlated.

Status is pass | fail | unknown. A check that rests on a rule whose status is `placeholder` is
always `unknown` and carries an `indicative` result (what it would be if the placeholder were
right). A check that rests on a confirmed or default rule is decided only outside twice the
positional or vertical uncertainty; inside it, the answer is `unknown`.
"""

import math
from dataclasses import dataclass

import numpy as np
from shapely import contains_xy
from shapely.geometry import LineString, Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack import objects as obj
from slopepack.checkschema import ObjectCheck, ObjectRuleCheck, Quantity
from slopepack.design import Surface, _coverage, cut_fill
from slopepack.objects import DesignObject
from slopepack.options import Terrace
from slopepack.provenance import Provenance, Status
from slopepack.rules_model import RuleValue
from slopepack.terrain import sample_bilinear

OVERLAP_TOL_M2 = 0.01  # area (or, for a fence, length in m) of overlap below which it is touching
OUTSIDE_TOL = 1e-6  # numerical tolerance for "inside", not a survey tolerance
DEM_KEYS = ["dem.measured", "dem.inferred"]
RULE_PREFIX = "rules."


@dataclass(frozen=True)
class Sample:
    x: float
    y: float
    z: float  # NaN where the ground is unknown
    inferred: bool


@dataclass
class Ground:
    samples: list[Sample]
    surface: Surface

    @property
    def known(self) -> list[Sample]:
        return [s for s in self.samples if math.isfinite(s.z)]

    @property
    def n_missing(self) -> int:
        return len(self.samples) - len(self.known)

    @property
    def n_inferred(self) -> int:
        return sum(s.inferred for s in self.known)

    def sigma_of(self, s: Sample) -> float:
        return self.surface.sigmas.inferred if s.inferred else self.surface.sigmas.measured

    @property
    def sigma(self) -> float | None:
        """The sigma of the worst cell class under the object, None when no ground is known."""
        if not self.known:
            return None
        return self.surface.sigmas.inferred if self.n_inferred else self.surface.sigmas.measured


def _inferred_at(surface: Surface, x: float, y: float) -> bool:
    fc, fr = (~surface.transform) @ (x, y)
    c0, r0 = math.floor(fc - 0.5), math.floor(fr - 0.5)
    h, w = surface.mask.shape
    block = surface.mask[max(r0, 0) : min(r0 + 2, h), max(c0, 0) : min(c0 + 2, w)]
    return bool((block == 2).any())


def sample_point(surface: Surface, x: float, y: float) -> Sample:
    z = sample_bilinear(surface.z, surface.transform, x, y)
    return Sample(x, y, z, math.isfinite(z) and _inferred_at(surface, x, y))


def _along(geometry: BaseGeometry, step: float) -> list[tuple[float, float]]:
    """Points along a line or a ring, at most ``step`` apart, including every vertex."""
    out: list[tuple[float, float]] = []
    coords = list(geometry.coords)
    for (x0, y0), (x1, y1) in zip(coords[:-1], coords[1:], strict=True):
        n = max(1, math.ceil(math.dist((x0, y0), (x1, y1)) / step))
        out.extend((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n))
    out.append(coords[-1][:2])
    return out


def sample_ground(surface: Surface, geometry: BaseGeometry) -> Ground:
    """Ground samples over an object: its outline every half cell, and for a polygon its inside on
    a grid one cell apart. The surface is linear between cell centres, so on a plane the extremes
    sit at the vertices and are found exactly."""
    step = surface.cell / 2
    if isinstance(geometry, LineString):
        points = _along(geometry, step)
    else:
        points = _along(geometry.exterior, step)
        x0, y0, x1, y1 = geometry.bounds
        xs, ys = np.meshgrid(
            np.arange(x0, x1 + surface.cell, surface.cell),
            np.arange(y0, y1 + surface.cell, surface.cell),
        )
        inside = contains_xy(geometry, xs.ravel(), ys.ravel())
        points += list(zip(xs.ravel()[inside], ys.ravel()[inside], strict=True))
    return Ground([sample_point(surface, float(x), float(y)) for x, y in points], surface)


def _size(geometry: BaseGeometry) -> float:
    return geometry.length if isinstance(geometry, LineString) else geometry.area


def _unit(geometry: BaseGeometry) -> str:
    return "m" if isinstance(geometry, LineString) else "m²"


def _quantity(
    value: float | None,
    unit: str,
    method: str,
    prov: list[str],
    *,
    sigma: float | None = None,
    status: str = "designed",
    reason: str | None = None,
    low: float | None = None,
    high: float | None = None,
) -> Quantity:
    if value is None:
        return Quantity(
            value=None, unit=unit, status="unknown", prov=prov, method=method,  # type: ignore[arg-type]
            reason=reason or "no data",
        )  # fmt: skip
    if sigma is not None and low is None:
        low, high = value - 2 * sigma, value + 2 * sigma
    return Quantity(
        value=value, low=low, high=high, sigma=sigma, unit=unit, status=status,  # type: ignore[arg-type]
        prov=prov, method=method,
    )  # fmt: skip


def _z_quantity(
    value: float | None, method: str, prov: list[str], sigma: float | None, inferred: bool, why: str
) -> Quantity:
    if value is None or sigma is None:
        return _quantity(None, "m", method, prov, reason=why)
    return _quantity(
        value, "m", method, prov, sigma=sigma, status="inferred" if inferred else "designed"
    )


def _pass_fail(ok: bool) -> str:
    return "pass" if ok else "fail"


def _decide(value: float, threshold: float, sigma: float, at_least: bool) -> str:
    """pass or fail only when the value is clear of the threshold by 2 sigma, else unknown."""
    margin = 2 * sigma
    if at_least:
        return (
            "pass"
            if value - margin >= threshold
            else "fail"
            if value + margin < threshold
            else "unknown"
        )
    return (
        "pass"
        if value + margin <= threshold
        else "fail"
        if value - margin > threshold
        else "unknown"
    )


def _rule_check(
    name: str,
    rule_key: str,
    rules: dict[str, RuleValue],
    value: float | None,
    *,
    at_least: bool,
    sigma: float | None,
    says: str,
    why_unknown: str,
    base: list[str],
) -> ObjectRuleCheck:
    """A check against one rule; ``says`` states the measured value (e.g. 3.2 m to the lot line)."""
    rule = rules.get(rule_key)
    if rule is None:
        return ObjectRuleCheck(
            name=name, status="unknown", prov=base,
            reason=f"The rule {rule_key} is not in the rules file, so this cannot be checked.",
        )  # fmt: skip
    prov = [*base, RULE_PREFIX + rule_key]
    if value is None:
        return ObjectRuleCheck(
            name=name, status="unknown", rule=rule_key, rule_status=rule.status, prov=prov,
            reason=why_unknown,
        )  # fmt: skip
    word = "at least" if at_least else "at most"
    plain = _pass_fail(value >= rule.value if at_least else value <= rule.value)
    if rule.status == "placeholder":
        return ObjectRuleCheck(
            name=name, status="unknown", rule=rule_key, rule_status="placeholder", prov=prov,
            indicative=plain,  # type: ignore[arg-type]
            reason=f"{says}. The rule {rule_key} ({rule.value:g}, {word}) is a placeholder, so "
            f"this check cannot pass or fail. It would be {plain} if the placeholder were right.",
        )  # fmt: skip
    if sigma is None:
        return ObjectRuleCheck(
            name=name, status="unknown", rule=rule_key, rule_status=rule.status, prov=prov,
            reason=f"{says}, but the positional uncertainty is not recorded, so it is not "
            f"compared with {rule.value:g} ({word}).",
        )  # fmt: skip
    status = _decide(value, rule.value, sigma, at_least)
    tail = (
        f"within 2 sigma ({2 * sigma:.2f}) of {rule.value:g}, so it cannot be decided"
        if status == "unknown"
        else f"{word} {rule.value:g} required"
    )
    return ObjectRuleCheck(
        name=name, status=status, rule=rule_key, rule_status=rule.status, prov=prov,  # type: ignore[arg-type]
        reason=f"{says}; {tail}.",
    )  # fmt: skip


def _reference_points(
    geometry: BaseGeometry, roofs: BaseGeometry | None, deck: bool
) -> tuple[tuple[float, float], tuple[float, float] | None]:
    """(near, far): where the ground height is read and, for a deck, the far-edge midpoint.

    ADR 0014: a deck starts at the midpoint of the edge nearest the house and is read again at
    the opposite edge. With no house outline, or for any other kind, the near point is the centre
    (a fence's midpoint) and there is no far point.
    """
    if isinstance(geometry, LineString):
        mid = geometry.interpolate(0.5, normalized=True)
        return (mid.x, mid.y), None
    centre = (geometry.centroid.x, geometry.centroid.y)
    if not deck or roofs is None or roofs.is_empty:
        return centre, None
    ring = list(geometry.exterior.coords)[:-1]
    mids = [
        ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True)
    ]
    near = min(range(len(mids)), key=lambda i: Point(mids[i]).distance(roofs))
    return mids[near], mids[(near + 2) % len(mids)] if len(mids) == 4 else None


def _object_provenance(
    o: DesignObject, ground: Ground, dem_prov: dict[str, Provenance]
) -> Provenance:
    sigma = ground.sigma
    cls = dem_prov["dem.inferred" if ground.n_inferred else "dem.measured"]
    return Provenance(
        source="Studio design object (placed on the terrain by the homeowner)",
        method=f"{o.provenance.method}. Values come from the accepted surface under it.",
        acquired=o.provenance.acquired,
        status=Status.designed,
        sigma_v_m=sigma,
        sigma_from=cls.sigma_from,
        dims=3 if sigma is not None else 2,
    )


def _ground_values(
    o: DesignObject, ground: Ground, roofs: BaseGeometry | None, key: str
) -> dict[str, Quantity | None]:
    prov = [key, *DEM_KEYS]
    inferred = ground.n_inferred > 0
    near_xy, far_xy = _reference_points(o.geometry, roofs, o.kind == "deck")
    near = sample_point(ground.surface, *near_xy)
    no_ground = "no ground data under the object, so there is no height to give"
    partial = ground.n_missing > 0 and bool(ground.known)
    partial_why = (
        f"{ground.n_missing} of {len(ground.samples)} sample points have no ground data, so a "
        "value from the rest of the footprint would be a guess"
    )
    # A drop or a clearance over the whole footprint needs every sample: part of it is not enough.
    z_known = [] if ground.n_missing else [s.z for s in ground.known]
    why_footprint = partial_why if partial else no_ground
    ref_sigma = ground.sigma_of(near) if math.isfinite(near.z) else None
    ref_method = (
        "bilinear ground height at the edge midpoint nearest the house (ADR 0014)"
        if far_xy
        else "bilinear ground height at the centre of the object"
    )
    out: dict[str, Quantity | None] = {
        "ground_height_m": _z_quantity(
            near.z if math.isfinite(near.z) else None, ref_method, prov, ref_sigma, near.inferred,
            no_ground,
        )
    }  # fmt: skip
    drop = (max(z_known) - min(z_known)) if z_known and ground.sigma is not None else None
    if drop is None:
        out["ground_drop_m"] = _quantity(
            None, "m", "highest minus lowest ground under it", prov, reason=why_footprint
        )
    else:
        spread = math.hypot(ground.sigma, ground.sigma)  # type: ignore[arg-type]
        out["ground_drop_m"] = _quantity(
            drop, "m", "highest minus lowest ground sampled under the footprint", prov,
            sigma=spread, status="inferred" if inferred else "designed",
            low=max(0.0, drop - 2 * spread), high=drop + 2 * spread,
        )  # fmt: skip
    if o.kind != "deck":
        return out
    top = float(o.params["top_m_above_ground"]["value"])
    floor = near.z + top if ref_sigma is not None else None
    out["floor_level_m"] = _z_quantity(
        floor,
        "ground at the near edge plus top_m_above_ground",
        prov,
        ref_sigma,
        near.inferred,
        no_ground,
    )
    diff_sigma = (
        math.hypot(ref_sigma, ground.sigma)
        if ref_sigma is not None and ground.sigma is not None
        else None
    )
    out["clearance_min_m"] = _z_quantity(
        floor - max(z_known) if floor is not None and z_known else None,
        "deck floor minus the highest ground under the footprint (ADR 0014, full footprint)",
        prov, diff_sigma, inferred, why_footprint,
    )  # fmt: skip
    far = sample_point(ground.surface, *far_xy) if far_xy else None
    far_ok = far is not None and math.isfinite(far.z) and floor is not None
    out["clearance_far_end_m"] = _z_quantity(
        floor - far.z if far_ok else None,  # type: ignore[union-attr,operator]
        "deck floor minus the ground at the far edge midpoint (ADR 0014)",
        prov,
        math.hypot(ref_sigma, ground.sigma_of(far)) if far_ok and ref_sigma is not None else None,  # type: ignore[arg-type]
        bool(far and far.inferred) or near.inferred,
        "there is no house outline or no ground at the far edge, so the far end is not read"
        if far is None or not math.isfinite(far.z)
        else no_ground,
    )  # fmt: skip
    return out


def _soil(o: DesignObject, key: str) -> Quantity:
    area = o.geometry.area
    depth, tol = obj.PLANTING_BED_DEPTH_M, obj.PLANTING_BED_DEPTH_TOLERANCE_M
    return _quantity(
        area * depth, "m3",
        f"footprint area x bed depth {depth:g} m, a default (confirm with a contractor), "
        f"range for the depth +- {tol:g} m (assumed)",
        [key], low=area * (depth - tol), high=area * (depth + tol),
    )  # fmt: skip


def _pad_values(o: DesignObject, ground: Ground, key: str) -> dict[str, Quantity]:
    """Level, cut and fill of the implicit pad under a fire pit, shed pad or play area.

    The level is the coverage-weighted mean of the ground cells under the pad, so cut equals fill:
    a balanced pad. That choice is a default, not a design rule (confirm with a contractor).
    """
    geom = obj.pad_geometry(o)
    surface = ground.surface
    prov = [key, *DEM_KEYS]
    what = "balanced pad level: coverage-weighted mean ground under the pad (a default)"
    rows, cols, frac = _coverage(surface, geom)  # type: ignore[arg-type]
    h, w = surface.z.shape
    ok = (rows >= 0) & (rows < h) & (cols >= 0) & (cols < w)
    zs = np.full(rows.size, np.nan)
    zs[ok] = surface.z[rows[ok], cols[ok]]
    if not np.isfinite(zs).all() or ground.sigma is None:
        why = "ground under the pad is missing or outside the terrain, so there is no pad level"
        return {
            "pad_level_m": _quantity(None, "m", what, prov, reason=why),
            "pad_cut_m3": _quantity(None, "m3", "cut from the pad level", prov, reason=why),
            "pad_fill_m3": _quantity(None, "m3", "fill to the pad level", prov, reason=why),
        }
    level = float((frac * zs).sum() / frac.sum())
    vol = cut_fill(surface, Terrace(o.id, o.fid, o.option, level, "pad", geom), None)  # type: ignore[arg-type]
    inferred = vol.inferred_area > 0  # the pad's own cells, margin included
    status = "inferred" if inferred else "designed"
    out = {"pad_level_m": _z_quantity(level, what, prov, ground.sigma, inferred, "no ground")}
    for name, v, sig, rng, unit in (
        ("pad_cut_m3", vol.cut, vol.sigma_cut, vol.cut_range, "cut down to the pad level"),
        ("pad_fill_m3", vol.fill, vol.sigma_fill, vol.fill_range, "fill up to the pad level"),
    ):  # fmt: skip
        out[name] = _quantity(
            v,
            "m3",
            f"{unit} (engine cut/fill, 2 sigma range)",
            prov,
            sigma=sig,
            status=status,
            low=rng[0] if rng else None,
            high=rng[1] if rng else None,
            reason=vol.reason,
        )
    return out


def _planter_soil(o: DesignObject, ground: Ground, key: str) -> Quantity:
    """Soil to fill the planter to its top: the top is the highest ground under it plus height."""
    prov = [key, *DEM_KEYS]
    method = "fill from the ground up to the planter top (highest ground under it + height_m)"
    if ground.n_missing or ground.sigma is None:
        return _quantity(None, "m3", method, prov, reason="no ground data under the planter")
    top = max(s.z for s in ground.known) + float(o.params["height_m"]["value"])
    vol = cut_fill(ground.surface, Terrace(o.id, o.fid, o.option, top, "pad", o.geometry), None)
    return _quantity(
        vol.fill, "m3", method, prov, sigma=vol.sigma_fill,
        status="inferred" if ground.n_inferred else "designed",
        low=vol.fill_range[0] if vol.fill_range else None,
        high=vol.fill_range[1] if vol.fill_range else None, reason=vol.reason,
    )  # fmt: skip


def _fence_values(o: DesignObject, ground: Ground, key: str) -> dict:
    """Panel tops and the greatest height above ground of a fence that has `follow` set."""
    prov = [key, *DEM_KEYS]
    follow = o.params["follow"]["value"]
    height = float(o.params["height_m"]["value"])
    panel_m = float(o.params.get("panel_m", {}).get("value", obj.FENCE_PANEL_M))
    method = f"{follow} fence, {panel_m:g} m panels: height_m above the ground at the post"
    if follow == "rake":
        return {
            "max_height_above_ground_m": _quantity(
                height, "m", "rake fence follows the ground: height_m everywhere", prov, sigma=0.0
            )
        }
    tops, worst, sigma, inferred = [], 0.0, ground.sigma, False
    step = ground.surface.cell / 2
    for a, b in obj.fence_panels(o.geometry.length, panel_m):
        pa, pb = (o.geometry.interpolate(d) for d in (a, b))
        za, zb = (sample_point(ground.surface, p.x, p.y) for p in (pa, pb))
        # lowest ground along the panel, every half cell: a swale between posts counts
        n = max(1, math.ceil((b - a) / step))
        pts = [o.geometry.interpolate(a + (b - a) * k / n) for k in range(n + 1)]
        along = [sample_point(ground.surface, p.x, p.y) for p in pts]
        if not all(math.isfinite(s.z) for s in along) or sigma is None:
            why = "no ground data at a fence post, so panel tops are unknown"
            return {
                "panel_tops_m": None,
                "max_height_above_ground_m": _quantity(None, "m", method, prov, reason=why),
            }
        top = max(za.z, zb.z) + height  # level top: the uphill post sets it
        panel_inferred = any(s.inferred for s in along)
        inferred = inferred or panel_inferred
        tops.append(
            _quantity(top, "m", "level top of a panel: ground at its uphill post + height_m",
                      prov, sigma=sigma, status="inferred" if panel_inferred else "designed")
        )  # fmt: skip
        worst = max(worst, top - min(s.z for s in along))
    return {
        "panel_tops_m": tops,
        "max_height_above_ground_m": _quantity(
            worst,
            "m",
            method + "; highest above the lowest ground sampled under a panel",
            prov,
            sigma=math.hypot(sigma, sigma),
            status="inferred" if inferred else "designed",
        ),
    }


def _site_sigma_h(site: dict, name: str) -> float | None:
    value = site.get("provenance", {}).get(name, {}).get("sigma_h_m")
    return float(value) if value is not None else None


def _margin_inside(geometry: BaseGeometry, region: BaseGeometry) -> float:
    """Signed distance (m): how far the object is inside ``region`` (positive: its closest
    approach to the edge) or outside it (negative: its farthest point from the region)."""
    outside = geometry.difference(region)
    if _size(outside) <= OUTSIDE_TOL:
        return float(region.boundary.distance(geometry))
    points = [Point(c[:2]) for part in getattr(outside, "geoms", [outside]) for c in _coords(part)]
    return -float(max(region.distance(p) for p in points))


def _margin_clear(geometry: BaseGeometry, roofs: BaseGeometry) -> float:
    """Signed distance (m): positive is the gap to ``roofs``; negative is how deep the object
    reaches into them (its deepest vertex from the roof edge)."""
    overlap = geometry.intersection(roofs)
    if _size(overlap) <= OVERLAP_TOL_M2:
        return float(geometry.distance(roofs))
    points = [Point(c[:2]) for part in getattr(overlap, "geoms", [overlap]) for c in _coords(part)]
    return -float(max(roofs.boundary.distance(p) for p in points))


def _coords(part: BaseGeometry) -> list[tuple[float, ...]]:
    if isinstance(part, LineString):
        return list(part.coords)
    return list(part.exterior.coords) if hasattr(part, "exterior") else []


def _geometry_checks(
    o: DesignObject,
    parcel: BaseGeometry,
    roofs: BaseGeometry | None,
    key: str,
    has_roofs: bool,
    site: dict,
) -> list[ObjectRuleCheck]:
    """Inside the lot and clear of the house. The parcel and roof outlines are good only to
    `sigma_h_m`, so a result within 2 sigma of the line is `unknown`, like every other check."""
    unit = _unit(o.geometry)
    margin = _margin_inside(o.geometry, parcel)
    inside = _margin_check(
        "inside_lot", margin, _site_sigma_h(site, "parcel"), [key, "parcel"],
        pass_text=f"Inside the parcel, {margin:.2f} m from the nearest line",
        fail_text=f"{_size(o.geometry.difference(parcel)):.2f} {unit} of it lies outside the "
        f"parcel (up to {-margin:.2f} m past the line)",
        what="the parcel line",
    )  # fmt: skip
    if roofs is None or roofs.is_empty:
        return [
            inside,
            ObjectRuleCheck(
                name="clear_of_house", status="unknown", prov=[key],
                reason="There is no house outline in the site data to check against.",
            ),
        ]  # fmt: skip
    gap = _margin_clear(o.geometry, roofs)
    overlap = _size(o.geometry.intersection(roofs))
    clear = _margin_check(
        "clear_of_house", gap, _site_sigma_h(site, "footprints"),
        [key, "footprints"] if has_roofs else [key],
        pass_text=f"Clear of the house outline by {gap:.2f} m",
        fail_text=f"{overlap:.2f} {unit} of it is inside the house outline (the roof outline, "
        f"eaves included), up to {-gap:.2f} m deep",
        what="the house outline",
    )  # fmt: skip
    return [inside, clear]


def _margin_check(
    name: str,
    margin: float,
    sigma_h: float | None,
    prov: list[str],
    *,
    pass_text: str,
    fail_text: str,
    what: str,
) -> ObjectRuleCheck:
    """pass or fail only when ``margin`` (metres, positive is the good side) is clear of 0 by
    2 sigma of the outline's position; otherwise, or with no sigma recorded, `unknown`."""
    if sigma_h is None:
        return ObjectRuleCheck(
            name=name, status="unknown", prov=prov,
            reason=f"The position of {what} has no recorded uncertainty, so the margin "
            f"({margin:+.2f} m) is not decided.",
        )  # fmt: skip
    status = _decide(margin, 0.0, sigma_h, True)
    if status == "pass":
        reason = f"{pass_text} (2 sigma {2 * sigma_h:.2f} m)."
    elif status == "fail":
        reason = f"{fail_text} (2 sigma {2 * sigma_h:.2f} m)."
    else:
        reason = (
            f"Within 2 sigma ({2 * sigma_h:.2f} m) of {what}: {margin:+.2f} m, so it cannot be "
            "decided."
        )
    return ObjectRuleCheck(name=name, status=status, prov=prov, reason=reason)  # type: ignore[arg-type]


def _ground_check(o: DesignObject, ground: Ground, key: str) -> ObjectRuleCheck:
    prov = [key, *DEM_KEYS]
    total = len(ground.samples)
    if ground.n_missing:
        return ObjectRuleCheck(
            name="ground_under_object", status="unknown", prov=prov,
            reason=f"{ground.n_missing} of {total} sample points have no ground data (outside "
            "the terrain or unsupported), so the ground values are unknown or partial.",
        )  # fmt: skip
    if ground.n_inferred:
        return ObjectRuleCheck(
            name="ground_under_object", status="unknown", prov=prov,
            reason=f"{ground.n_inferred} of {total} sample points are on inferred ground (under "
            "a roof or a tree), not measured ground.",
        )  # fmt: skip
    return ObjectRuleCheck(
        name="ground_under_object", status="pass", prov=prov,
        reason=f"Measured ground under all {total} sample points.",
    )  # fmt: skip


def _deck_above_ground(clearance: Quantity, key: str) -> ObjectRuleCheck:
    prov = [key, *DEM_KEYS]
    if clearance.value is None:
        return ObjectRuleCheck(
            name="deck_above_ground", status="unknown", prov=prov,
            reason=clearance.reason or "The ground under the deck is unknown.",
        )  # fmt: skip
    c, sigma = clearance.value, clearance.sigma or 0.0
    status = _decide(c, 0.0, sigma, True)
    says = f"Deck floor is {c:.2f} m above the highest ground under it (2 sigma {2 * sigma:.2f} m)"
    reason = {
        "pass": f"{says}: the deck is clear of the ground.",
        "fail": f"{says}: the deck floor would be below the ground.",
        "unknown": f"{says}: within the ground's uncertainty, so it cannot be decided.",
    }[status]
    return ObjectRuleCheck(name="deck_above_ground", status=status, prov=prov, reason=reason)  # type: ignore[arg-type]


def _rule_checks(
    o: DesignObject,
    parcel: BaseGeometry,
    roofs: BaseGeometry | None,
    fences: list[DesignObject],
    rules: dict[str, RuleValue],
    key: str,
    site: dict,
    fence_height: float | None = None,
    fence_sigma: float | None = None,
) -> list[ObjectRuleCheck]:
    out: list[ObjectRuleCheck] = []
    geom = o.geometry
    if o.kind == "deck":
        line = parcel.boundary.distance(geom) if parcel.covers(geom) else 0.0
        out.append(_rule_check(
            "deck_min_setback", "deck.min_setback_m", rules, line, at_least=True,
            sigma=_site_sigma_h(site, "parcel"), base=[key, "parcel"], why_unknown="",
            says=f"The deck is {line:.2f} m from the lot line",
        ))  # fmt: skip
        has_rail = bool(o.params["rail"]["value"])
        rail = float(o.params["rail_height_m"]["value"]) if has_rail else 0.0
        out.append(_rule_check(
            "deck_rail_height", "deck.rail_height_m", rules, rail, at_least=True, sigma=0.0,
            base=[key], why_unknown="",
            says=f"The deck's rail is {rail:.2f} m high" + ("" if has_rail else " (no rail)"),
        ))  # fmt: skip
    elif o.kind == "pergola":
        height = float(o.params["height_m"]["value"])
        out.append(_rule_check(
            "pergola_max_height", "pergola.max_height_m", rules, height, at_least=False,
            sigma=0.0, base=[key], why_unknown="", says=f"The pergola is {height:.2f} m high",
        ))  # fmt: skip
    elif o.kind == "fence" and "follow" in o.params:
        # the placeholder rule: unknown with an indicative result
        out.append(_rule_check(
            "fence_max_height", "fence.max_height_m", rules, fence_height, at_least=False,
            sigma=fence_sigma, base=[key, *DEM_KEYS],
            why_unknown="The ground under the fence is unknown, so its height is not known.",
            says=f"The fence stands up to {fence_height or 0.0:.2f} m above the ground",
        ))  # fmt: skip
    elif o.kind == "shed_pad":
        area = geom.area
        out.append(_rule_check(
            "shed_pad_max_area", "shed_pad.max_area_m2", rules, area, at_least=False, sigma=0.0,
            base=[key], why_unknown="", says=f"The shed pad is {area:.2f} m2",
        ))  # fmt: skip
        line = parcel.boundary.distance(geom) if parcel.covers(geom) else 0.0
        out.append(_rule_check(
            "shed_pad_min_setback", "shed_pad.min_setback_m", rules, line, at_least=True,
            sigma=_site_sigma_h(site, "parcel"), base=[key, "parcel"], why_unknown="",
            says=f"The shed pad is {line:.2f} m from the lot line",
        ))  # fmt: skip
    elif o.kind == "fire_pit":
        to_house = None if roofs is None or roofs.is_empty else geom.distance(roofs)
        out.append(_rule_check(
            "fire_pit_clear_of_house", "fire_pit.min_clearance_to_house_m", rules, to_house,
            at_least=True, sigma=_site_sigma_h(site, "footprints"), base=[key, "footprints"],
            why_unknown="There is no house outline in the site data to measure from.",
            says=f"The fire pit is {to_house or 0.0:.2f} m from the house outline",
        ))  # fmt: skip
        to_fence = min((geom.distance(f.geometry) for f in fences), default=None)
        out.append(_rule_check(
            "fire_pit_clear_of_fence", "fire_pit.min_clearance_to_fence_m", rules, to_fence,
            at_least=True, sigma=0.0, base=[key],
            why_unknown="There is no fence in this option and the lot's existing fences are not "
            "in the data, so no fence is known near the fire pit.",
            says=f"The fire pit is {to_fence or 0.0:.2f} m from the nearest fence",
        ))  # fmt: skip
    return out


def check_objects(
    objs: list[DesignObject],
    surface: Surface,
    site: dict,
    rules: dict[str, RuleValue],
    prov: dict[str, Provenance],
) -> list[ObjectCheck]:
    """Values and checks for the objects of one option. Adds each object's provenance (and the
    parcel's and footprints', which the checks cite) to ``prov``."""
    if not objs:
        return []
    parcel = shape(site["parcel"]["geometry"])
    footprints = [shape(f["geometry"]) for f in site["footprints"]]
    roofs = unary_union(footprints) if footprints else None
    has_roofs = "footprints" in site.get("provenance", {})
    if "parcel" not in prov:
        prov["parcel"] = Provenance.model_validate(site["provenance"]["parcel"])
    if has_roofs and "footprints" not in prov:
        prov["footprints"] = Provenance.model_validate(site["provenance"]["footprints"])
    fences = [o for o in objs if o.kind == obj.FENCE]
    dem_prov = {k: prov[k] for k in DEM_KEYS}
    out: list[ObjectCheck] = []
    for o in objs:
        if o.kind in obj.DECORATIVE_KINDS:
            continue  # props get no checks and no quantities (spec section 11)
        key = f"object.{o.id}"
        ground = sample_ground(surface, o.geometry)
        prov[key] = _object_provenance(o, ground, dem_prov)
        values = _ground_values(o, ground, roofs, key)
        is_line = isinstance(o.geometry, LineString)
        size = _quantity(
            _size(o.geometry), "m" if is_line else "m2",
            "length of the drawn line" if is_line else "polygon area of the footprint", [key],
        )  # fmt: skip
        checks = [
            *_geometry_checks(o, parcel, roofs, key, has_roofs, site),
            _ground_check(o, ground, key),
        ]
        if o.kind == "deck":
            checks.append(_deck_above_ground(values["clearance_min_m"], key))  # type: ignore[arg-type]
        extra: dict = {}
        if o.kind == obj.FENCE and "follow" in o.params:
            extra = _fence_values(o, ground, key)
        if o.kind in obj.PAD_KINDS:
            extra = _pad_values(o, ground, key)
        height = extra.get("max_height_above_ground_m")
        checks.extend(
            _rule_checks(
                o,
                parcel,
                roofs,
                fences,
                rules,
                key,
                site,
                height.value if height else None,
                (height.sigma or 0.0) if height else None,
            )  # fmt: skip
        )
        out.append(
            ObjectCheck(
                id=o.id,
                kind=o.kind,
                footprint_area_m2=None if is_line else size,
                length_m=size if is_line else None,
                soil_to_add_m3=(
                    _soil(o, key)
                    if o.kind == "planting"
                    else _planter_soil(o, ground, key)
                    if o.kind == "planter"
                    else None
                ),
                checks=checks,
                **extra,
                **values,  # type: ignore[arg-type]
            )
        )
    return out
