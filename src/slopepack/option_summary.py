"""The homeowner summary of one option: soil to add, usable area and check counts (ADR 0028).

Pure and exact. The definitions below are definitions, not rules, and are stated in ADR 0028:

- **Soil to add** is the terrace fill plus the soil of each planting bed. Ranges are added end
  to end (low with low, high with high): the worst case, not a statistical sum.
- **Usable area** is the area of lawn and patio terraces plus deck and pergola footprints,
  counted once where they overlap, inside the parcel and outside the house.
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
)
from slopepack.objects import DesignObject

USABLE_TERRACE_SURFACES = ("lawn", "patio")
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
            "lawn and patio terraces plus deck and pergola footprints, counted once, inside the "
            "parcel and outside the house (ADR 0028)"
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
) -> OptionSummary:
    return OptionSummary(
        soil_to_add_m3=soil_to_add(fill, object_checks),
        usable_area_m2=usable_area(terraces, objects, parcel, roofs, area_prov),
        checks=counts(object_checks, conflicts, findings, drainage, area_prov[:1]),
    )
