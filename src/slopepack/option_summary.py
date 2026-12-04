"""The homeowner summary of one option: soil to add, usable area and check counts (ADR 0028).

Pure and exact. The definitions below are definitions, not rules, and are stated in ADR 0028:

- **Soil to add** is the terrace fill plus the soil of each planting bed. Ranges are added end
  to end (low with low, high with high): the worst case, not a statistical sum.
- **Usable area** is the area of lawn and patio terraces plus deck and pergola footprints,
  counted once where they overlap, inside the parcel and outside the house.
- **Wall length** is the sum of the option's wall lengths. **Tallest wall** is the engine's own
  maximum-height quantity of the tallest wall, unchanged; if any wall's height is unknown it is
  unknown with that reason. With no walls both are 0 (nothing is built, so nothing is unknown).
- **Wall face area** is the sum of each wall's height times its plan length. The range adds each
  wall's height range times its length, end to end. If any height or length is unknown the area
  is unknown with that reason: no partial total. With no walls the area is 0.
- **Counts** tally every object check, conflict and publication finding, plus drainage when the
  option has terraces. A wall's permit flag is a screening flag and is not counted.
"""

from collections.abc import Sequence

from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack.checkschema import (
    CheckCounts,
    Conflict,
    Drainage,
    ObjectCheck,
    OptionSummary,
    PublicationFinding,
    Quantity,
    WallCheck,
)
from slopepack.objects import DesignObject

USABLE_TERRACE_SURFACES = ("lawn", "patio", "unset")  # unset: a stamp pad, surface not chosen
USABLE_OBJECT_KINDS = ("deck", "pergola")


def soil_to_add(fill: Quantity, object_checks: Sequence[ObjectCheck]) -> Quantity:
    beds = [o.soil_to_add_m3 for o in object_checks if o.soil_to_add_m3 is not None]
    method = (
        "terrace fill plus the soil of each planting bed; ranges are added end to end "
        "(low with low, high with high), the worst case"
    )
    parts = [fill, *beds]
    unknown = [q for q in parts if q.value is None]
    prov = list(dict.fromkeys(k for q in parts for k in q.prov))
    if unknown:
        return Quantity(
            value=None,
            unit="m3",
            status="unknown",
            prov=prov,
            method=method,
            reason="; ".join(dict.fromkeys(q.reason or "no data" for q in unknown)),
        )
    value = sum(q.value for q in parts)  # type: ignore[misc]
    low = sum(q.low if q.low is not None else q.value for q in parts)  # type: ignore[misc]
    high = sum(q.high if q.high is not None else q.value for q in parts)  # type: ignore[misc]
    status = "inferred" if any(q.status == "inferred" for q in parts) else "designed"
    return Quantity(
        value=value, low=low, high=high, unit="m3", status=status, prov=prov, method=method
    )


def wall_totals(walls: Sequence[WallCheck], prov: list[str]) -> tuple[Quantity, Quantity]:
    """Total wall length and the tallest wall's height, from the walls' own quantities."""
    if not walls:
        none = "no walls in this option"
        zero = dict(value=0.0, sigma=0.0, low=0.0, high=0.0, status="designed", prov=prov)
        return (
            Quantity(unit="m", method=none, **zero),
            Quantity(unit="m", method=none, **zero),
        )
    keys = list(dict.fromkeys(k for w in walls for k in w.max_height_m.prov))
    lengths = [w.length_m for w in walls]
    length_keys = list(dict.fromkeys(k for q in lengths for k in q.prov))
    if any(q.value is None for q in lengths):
        reason = "; ".join(dict.fromkeys(q.reason or "no data" for q in lengths if q.value is None))
        length = Quantity(
            value=None, unit="m", status="unknown", prov=length_keys,
            method="sum of the drawn wall lengths", reason=reason,
        )  # fmt: skip
    else:
        length = Quantity(
            value=sum(q.value for q in lengths),  # type: ignore[misc]
            unit="m",
            status="designed",
            prov=length_keys,
            method="sum of the drawn wall lengths",
        )
    heights = [w.max_height_m for w in walls]
    unknown = [h for h in heights if h.value is None]
    if unknown:
        return length, Quantity(
            value=None,
            unit="m",
            status="unknown",
            prov=keys,
            method="height of the tallest wall",
            reason="; ".join(dict.fromkeys(h.reason or "no data" for h in unknown)),
        )
    return length, max(heights, key=lambda h: h.value or 0.0)


def wall_face_area(walls: Sequence[WallCheck]) -> Quantity:
    """Sum of each wall's height times its plan length. Unknown height or length: unknown, whole."""
    method = "sum of each wall's height times its plan length"
    if not walls:
        return Quantity(
            value=0.0, low=0.0, high=0.0, sigma=0.0, unit="m2", status="designed",
            prov=["options"], method="no walls in this option",
        )  # fmt: skip
    pairs = [(w.max_height_m, w.length_m) for w in walls]
    prov = list(
        dict.fromkeys(k for height, length in pairs for q in (height, length) for k in q.prov)
    )
    unknown = [q for height, length in pairs for q in (height, length) if q.value is None]
    if unknown:
        return Quantity(
            value=None, unit="m2", status="unknown", prov=prov, method=method,
            reason="; ".join(dict.fromkeys(q.reason or "no data" for q in unknown)),
        )  # fmt: skip
    value = sum(height.value * length.value for height, length in pairs)  # type: ignore[misc]
    low = (
        sum(height.low * length.value for height, length in pairs)  # type: ignore[misc]
        if all(height.low is not None for height, _length in pairs)
        else None
    )
    high = (
        sum(height.high * length.value for height, length in pairs)  # type: ignore[misc]
        if all(height.high is not None for height, _length in pairs)
        else None
    )
    sigma = (
        sum(height.sigma * length.value for height, length in pairs)  # type: ignore[misc]
        if all(height.sigma is not None for height, _length in pairs)
        else None
    )
    status = (
        "inferred" if any(height.status == "inferred" for height, _length in pairs) else "designed"
    )
    return Quantity(
        value=value, low=low, high=high, sigma=sigma, unit="m2", status=status,  # type: ignore[arg-type]
        prov=prov, method=method,
    )  # fmt: skip


def usable_area(
    terraces: Sequence[tuple[str, BaseGeometry]],
    objects: Sequence[DesignObject],
    parcel: BaseGeometry,
    roofs: BaseGeometry | None,
    prov: list[str],
) -> Quantity:
    shapes = [g for surface, g in terraces if surface in USABLE_TERRACE_SURFACES]
    shapes += [o.geometry for o in objects if o.kind in USABLE_OBJECT_KINDS]
    area = 0.0
    if shapes:
        usable = unary_union(shapes).intersection(parcel)
        if roofs is not None:
            usable = usable.difference(roofs)
        area = usable.area
    return Quantity(
        value=area,
        unit="m2",
        status="designed",
        prov=prov,
        method=(
            "lawn and patio terraces (and stamp pads whose surface is not chosen yet) plus deck "
            "and pergola footprints, counted once, inside the parcel and outside the house "
            "(ADR 0028)"
        ),
    )


def counts(
    object_checks: Sequence[ObjectCheck],
    conflicts: Sequence[Conflict],
    findings: Sequence[PublicationFinding],
    drainage: Drainage | None,
    prov: list[str],
) -> CheckCounts:
    statuses: list[str] = [c.status for o in object_checks for c in o.checks]
    statuses += [c.status for c in conflicts]
    statuses += [f.status for f in findings]
    if drainage is not None:
        statuses.append(drainage.status)
    placeholder = sum(
        1 for o in object_checks for c in o.checks
        if c.status == "unknown" and c.rule_status == "placeholder"
    )  # fmt: skip

    def n(value: int) -> Quantity:
        return Quantity(
            value=float(value),
            unit="count",
            status="designed",
            prov=prov,
            method="count of this option's checks by status",
        )

    return CheckCounts(
        passed=n(statuses.count("pass")),
        failed=n(statuses.count("fail")),
        unknown=n(statuses.count("unknown")),
        placeholder=n(placeholder),
    )


def summarise(
    *,
    terraces: Sequence[tuple[str, BaseGeometry]],
    objects: Sequence[DesignObject],
    parcel: BaseGeometry,
    roofs: BaseGeometry | None,
    fill: Quantity,
    object_checks: Sequence[ObjectCheck],
    conflicts: Sequence[Conflict],
    findings: Sequence[PublicationFinding],
    drainage: Drainage | None,
    area_prov: list[str],
    walls: Sequence[WallCheck] = (),
) -> OptionSummary:
    wall_length, wall_max_height = wall_totals(walls, area_prov[:1])
    return OptionSummary(
        soil_to_add_m3=soil_to_add(fill, object_checks),
        usable_area_m2=usable_area(terraces, objects, parcel, roofs, area_prov),
        checks=counts(object_checks, conflicts, findings, drainage, area_prov[:1]),
        wall_length_m=wall_length,
        wall_max_height_m=wall_max_height,
        wall_face_area_m2=wall_face_area(walls),
    )
