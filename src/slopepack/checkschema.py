"""checks.json schema: one document per lot, one entry per option (SPEC section 6, extended).

Every number lives in a ``Quantity`` (value, optional low/high, sigma, unit, status and the
provenance keys it rests on). A value that cannot be given is ``None`` with status ``unknown``
and a reason: slopepack never guesses a pass. The document validates that every provenance key
resolves, so a number without provenance cannot be written.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from slopepack.provenance import Provenance
from slopepack.rules_model import RuleValue

Unit = Literal["m", "m2", "m3", "pct", "count"]
QStatus = Literal["measured", "inferred", "designed", "unknown"]
Check = Literal["pass", "fail", "unknown"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Quantity(_M):
    value: float | None
    low: float | None = None
    high: float | None = None
    sigma: float | None = None  # 1 sigma in `unit`; low/high are value -/+ 2 sigma when given
    unit: Unit
    status: QStatus
    prov: list[str]  # keys into ChecksDoc.provenance, or "rules.<group>.<name>"
    method: str
    reason: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "Quantity":
        if not self.prov:
            raise ValueError("a quantity needs at least one provenance key")
        if self.value is None:
            if self.status != "unknown" or not self.reason:
                raise ValueError("a missing value needs status 'unknown' and a reason")
            if any(v is not None for v in (self.low, self.high, self.sigma)):
                raise ValueError("an unknown value has no range")
            return self
        if self.status == "unknown":
            raise ValueError("status 'unknown' needs value None")
        if self.unit == "m3" and (self.low is None or self.high is None):
            raise ValueError("a volume is always reported as value with a low/high range")
        if self.low is not None and self.high is not None:
            if not (self.low <= self.value <= self.high):
                raise ValueError("low <= value <= high must hold")
        if self.sigma is not None and self.sigma < 0:
            raise ValueError("sigma must not be negative")
        return self


class TerraceCheck(_M):
    id: str
    surface: str
    level_m: Quantity
    area_m2: Quantity


class StampCheck(_M):
    """A Shape stamp or concept-brush stroke as checked (M3-11a). A concept stamp feeds no check."""

    id: str
    kind: str
    role: Literal["designed", "concept"]
    level_m: Quantity | None = None  # terrace pads only
    area_m2: Quantity | None = None  # the pad, before any batter
    daylit: bool | None = None  # False: the batter ran to the grid edge without reaching ground
    reason: str | None = None


class WallCheck(_M):
    id: str
    type: str
    length_m: Quantity
    max_height_m: Quantity
    at_chainage_m: Quantity
    combined_height_m: Quantity
    combined_with: list[str]
    permit: bool | None  # None = cannot say (within 2 sigma of the threshold, or no data)
    reason: str | None = None


class ConflictPolygon(_M):
    type: Literal["Polygon"]
    coordinates: list[list[tuple[float, float]]]


class ConflictMultiPolygon(_M):
    type: Literal["MultiPolygon"]
    coordinates: list[list[list[tuple[float, float]]]]


class Conflict(_M):
    kind: Literal["terrace_overlaps_keep", "terrace_overlaps_building", "terrace_outside_parcel"]
    a: str
    b: str
    overlap_m2: Quantity
    geometry_projected: ConflictPolygon | ConflictMultiPolygon | None = None
    status: Literal["fail", "unknown"]


class Drainage(_M):
    status: Check
    reason: str | None = None
    indicative: Check | None = None  # the result if the placeholder thresholds were right
    min_fall_pct: Quantity | None = None
    transects: Quantity | None = None
    failing: Quantity | None = None
    unknown_count: Quantity | None = None

    @model_validator(mode="after")
    def _unknown_has_a_reason(self) -> "Drainage":
        if self.status == "unknown" and not self.reason:
            raise ValueError("an unknown drainage status needs a reason")
        return self


class ObjectRuleCheck(_M):
    """One check of a design object. A check that rests on a placeholder rule is never pass or fail:
    it is `unknown`, and `indicative` shows what it would be if the placeholder were right."""

    name: str
    status: Check
    reason: str
    rule: str | None = None  # dotted rule name when the check depends on one
    rule_status: Literal["confirmed", "default", "placeholder"] | None = None
    indicative: Check | None = None
    prov: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _honest(self) -> "ObjectRuleCheck":
        if self.rule_status == "placeholder" and self.status != "unknown":
            raise ValueError(f"{self.name}: a check on a placeholder rule must be unknown")
        if self.indicative is not None and self.rule_status != "placeholder":
            raise ValueError(f"{self.name}: only a placeholder rule gives an indicative result")
        if not self.reason.strip():
            raise ValueError(f"{self.name}: a check needs a reason")
        return self


class ObjectCheck(_M):
    """Engine values and checks of one placed object (ADR 0023). Values come from the terrain
    surface, never from the viewer. `ground_*` and the deck values rest on the ground under it."""

    id: str
    kind: str
    footprint_area_m2: Quantity | None = None  # a fence has a length instead
    length_m: Quantity | None = None
    ground_height_m: Quantity
    ground_drop_m: Quantity
    floor_level_m: Quantity | None = None  # deck: ground at its near edge + top above ground
    clearance_min_m: Quantity | None = None  # deck: floor - the highest ground under it (ADR 0014)
    clearance_far_end_m: Quantity | None = None  # deck: floor - ground at the far edge midpoint
    soil_to_add_m3: Quantity | None = None  # planting bed, planter
    panel_tops_m: list[Quantity] | None = None  # fence with `follow`: top level of each panel
    max_height_above_ground_m: Quantity | None = None  # fence with `follow`
    pad_level_m: Quantity | None = None  # fire pit, shed pad, play area: balanced pad level
    pad_cut_m3: Quantity | None = None
    pad_fill_m3: Quantity | None = None
    checks: list[ObjectRuleCheck]


class Takeoff(_M):
    block_courses: Quantity
    base_gravel_m3: Quantity
    backfill_m3: Quantity


class StepsCheck(_M):
    """One steps line from the grading kernel. Count and riser are the layout; status is the
    riser rule. A placeholder rule stays unknown. The list is empty when the option has no steps.
    """

    id: str
    count: Quantity
    riser_m: Quantity
    status: Check
    reason: str
    indicative: Check | None = None
    rule: str | None = None
    rule_status: Literal["confirmed", "default", "placeholder"] | None = None

    @model_validator(mode="after")
    def _honest(self) -> "StepsCheck":
        if not self.reason.strip():
            raise ValueError(f"{self.id}: a steps check needs a reason")
        if self.rule_status == "placeholder" and self.status != "unknown":
            raise ValueError(f"{self.id}: a check on a placeholder rule must be unknown")
        if self.indicative is not None and self.rule_status != "placeholder":
            raise ValueError(f"{self.id}: only a placeholder rule gives an indicative result")
        return self


class PublicationFinding(_M):
    feature_id: str
    code: Literal["empty_design", "outside_parcel", "protected", "unsupported"]
    status: Literal["fail", "unknown"]
    reason: str
    geometry_projected: dict | None
    prov: list[str] = Field(min_length=1)


class CheckCounts(_M):
    """Counts as `count` quantities, so each carries provenance like every other number."""

    passed: Quantity
    failed: Quantity
    unknown: Quantity
    placeholder: Quantity  # of the unknowns, those that rest on a placeholder rule


class OptionSummary(_M):
    """What a homeowner compares: soil to add (range), usable area, check counts (ADR 0028)."""

    soil_to_add_m3: Quantity
    usable_area_m2: Quantity
    checks: CheckCounts
    wall_length_m: Quantity | None = None  # Compare (spec 7.1); absent in packs made before v8
    wall_max_height_m: Quantity | None = None
    wall_face_area_m2: Quantity | None = None  # height times plan length; absent before v10


class OptionChecks(_M):
    option: Literal["A", "B", "C"]
    terraces: list[TerraceCheck]
    cut_m3: Quantity
    fill_m3: Quantity
    changed_area_m2: Quantity
    inferred_area_m2: Quantity
    walls: list[WallCheck]
    conflicts: list[Conflict]
    publication_findings: list[PublicationFinding] = Field(default_factory=list)
    drainage: Drainage
    takeoff: Takeoff
    objects: list[ObjectCheck] = Field(default_factory=list)
    summary: OptionSummary | None = None
    stamps: list[StampCheck] = Field(default_factory=list)  # M3-11a; empty for older files
    concept_area_m2: Quantity | None = None  # ground reshaped by concept brushes, never checked
    steps: list[StepsCheck] = Field(default_factory=list)  # empty: no steps, not a pass


class ChecksDoc(_M):
    version: Literal[1] = 1
    provenance: dict[str, Provenance]
    rules: dict[str, RuleValue]
    not_checked: list[str]  # rules we do not check at all (setbacks, fences, ...)
    existing_drainage: Drainage | None = None  # the lot as it is, with no terraces
    options: list[OptionChecks]

    @model_validator(mode="after")
    def _every_prov_key_resolves(self) -> "ChecksDoc":
        findings = (finding for option in self.options for finding in option.publication_findings)
        rule_checks = (c for option in self.options for o in option.objects for c in o.checks)
        for q in [*_quantities(self), *findings, *rule_checks]:
            for key in q.prov:
                known = (
                    key[len("rules.") :] in self.rules
                    if key.startswith("rules.")
                    else key in self.provenance
                )
                if not known:
                    raise ValueError(f"provenance key {key!r} does not resolve")
        for option in self.options:
            for obj in option.objects:
                for c in obj.checks:
                    self._rule_check_matches_rules(c)
            for flight in option.steps:
                self._steps_rule_matches(flight)
        return self

    def _steps_rule_matches(self, flight: "StepsCheck") -> None:
        if flight.rule is None:
            return
        rule = self.rules.get(flight.rule)
        if rule is None:
            raise ValueError(f"{flight.id}: rule {flight.rule!r} is not in the rules")
        if flight.rule_status != rule.status:
            raise ValueError(
                f"{flight.id}: says its rule is {flight.rule_status}, the rules say {rule.status}"
            )
        if rule.status == "placeholder" and flight.status != "unknown":
            raise ValueError(f"{flight.id}: a check on a placeholder rule must be unknown")

    def _rule_check_matches_rules(self, c: "ObjectRuleCheck") -> None:
        """The rule a check cites must be in the rules and carry the status the check says; a
        check on a placeholder rule must be unknown (never pass)."""
        if c.rule is None:
            return
        rule = self.rules.get(c.rule)
        if rule is None:
            raise ValueError(f"{c.name}: rule {c.rule!r} is not in the rules")
        if c.rule_status != rule.status:
            raise ValueError(
                f"{c.name}: says its rule is {c.rule_status}, the rules say {rule.status}"
            )
        if rule.status == "placeholder" and c.status != "unknown":
            raise ValueError(f"{c.name}: a check on a placeholder rule must be unknown")


def _quantities(node: object) -> list[Quantity]:
    """Every Quantity inside a model, found by walking its fields."""
    out: list[Quantity] = []
    if isinstance(node, Quantity):
        out.append(node)
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            out.extend(_quantities(getattr(node, name)))
    elif isinstance(node, (list, tuple)):
        for item in node:
            out.extend(_quantities(item))
    elif isinstance(node, dict):
        for item in node.values():
            out.extend(_quantities(item))
    return out


def finite(x: float) -> bool:
    return math.isfinite(x)
