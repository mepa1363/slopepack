"""The Calgary rule pack as a typed model. Every value carries its status and source."""

import math
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

BUNDLED = Path(__file__).parent / "rules" / "calgary.yaml"


class RulesError(ValueError):
    """The rules file is missing or invalid."""


class RuleValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float
    status: Literal["confirmed", "default", "placeholder"]
    source: str
    # The confirmation record: all three, or none. Only the user records a confirmation
    # (docs/RULES_CONFIRMATION.md); an agent never sets `confirmed`.
    confirmed_on: date | None = None
    confirmed_by: str | None = None
    citation: str | None = None

    @field_validator("value")
    @classmethod
    def _positive_finite(cls, v: float) -> float:
        if not math.isfinite(v) or v <= 0:
            raise ValueError("must be a positive, finite number")
        return v

    @field_validator("source")
    @classmethod
    def _has_source(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("every rule value needs a source")
        return v

    @model_validator(mode="after")
    def _confirmation_record(self) -> "RuleValue":
        record = {
            "confirmed_on": self.confirmed_on,
            "confirmed_by": self.confirmed_by,
            "citation": self.citation,
        }
        if self.status != "confirmed":
            if any(v is not None for v in record.values()):
                raise ValueError(
                    f"only a confirmed rule carries a confirmation record (status is {self.status})"
                )
            return self
        missing = [k for k, v in record.items() if v is None]
        if missing:
            raise ValueError(
                "a confirmed rule needs confirmed_on, confirmed_by and citation "
                f"(missing: {', '.join(missing)})"
            )
        if self.confirmed_on > date.today():  # type: ignore[operator]
            raise ValueError("confirmed_on must not be in the future")
        for k in ("confirmed_by", "citation"):
            if not record[k].strip():  # type: ignore[union-attr]
                raise ValueError(f"{k} must not be blank")
        return self


class RetainingWallRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permit_height_m: RuleValue
    combine_within_m: RuleValue


class DrainageRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_m: RuleValue
    min_slope_pct: RuleValue
    foundation_offset_m: RuleValue | None = None  # unknown today: the check returns `unknown`


class TakeoffRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_course_m: RuleValue
    base_depth_m: RuleValue
    base_width_m: RuleValue
    drain_zone_m: RuleValue


class DeckRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_setback_m: RuleValue
    rail_height_m: RuleValue


class PergolaRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_height_m: RuleValue


class FirePitRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_clearance_to_house_m: RuleValue
    min_clearance_to_fence_m: RuleValue


class StepsRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_riser_m: RuleValue


class FenceRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_height_m: RuleValue


class ShedPadRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_area_m2: RuleValue
    min_setback_m: RuleValue


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retaining_wall: RetainingWallRules
    foundation_drainage: DrainageRules
    takeoff: TakeoffRules
    # Design objects (ADR 0023). Optional so a rules file written before P2 still loads; a check
    # that needs an absent rule returns `unknown`.
    deck: DeckRules | None = None
    pergola: PergolaRules | None = None
    fire_pit: FirePitRules | None = None
    # Yard Designer grading stamps (M3). Optional, same rule: absent means `unknown`.
    steps: StepsRules | None = None
    fence: FenceRules | None = None
    shed_pad: ShedPadRules | None = None

    def flat(self) -> dict[str, RuleValue]:
        """Every rule value by a dotted name, e.g. ``retaining_wall.permit_height_m``."""
        out: dict[str, RuleValue] = {}
        for group, model in (
            ("retaining_wall", self.retaining_wall),
            ("foundation_drainage", self.foundation_drainage),
            ("takeoff", self.takeoff),
            ("deck", self.deck),
            ("pergola", self.pergola),
            ("fire_pit", self.fire_pit),
            ("steps", self.steps),
            ("fence", self.fence),
            ("shed_pad", self.shed_pad),
        ):
            if model is None:
                continue
            for name in type(model).model_fields:
                v = getattr(model, name)
                if v is not None:
                    out[f"{group}.{name}"] = v
        return out


def resolve_rules_path(spec: str | Path, lot_root: Path | None = None) -> Path:
    """An absolute path, else relative to the lot folder, else the bundled rule pack."""
    p = Path(spec)
    candidates = [p] if p.is_absolute() else []
    if lot_root is not None and not p.is_absolute():
        candidates.append(lot_root / p)
    candidates.append(BUNDLED.parent / p.name)
    for c in candidates:
        if c.is_file():
            return c
    raise RulesError(f"rules file {spec} not found (looked in: {', '.join(map(str, candidates))})")


def load_rules(path: Path) -> Rules:
    if not path.is_file():
        raise RulesError(f"rules file {path} not found")
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Rules.model_validate(doc)
    except (yaml.YAMLError, ValueError) as e:
        raise RulesError(f"{path.name}: {e}") from e
