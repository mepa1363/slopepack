"""The closed schema of chat edit operations (ADR 0025, homeowner P4).

The model may return only these shapes. Every number is an `Amount` that names where it comes
from: the user's text (with the user's own unit) or a named engine fact. Anything else, an
unknown operation or an extra field, fails validation and nothing is applied.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from slopepack import objects
from slopepack.grounding import Unit

FACTS = ("lot_width_m", "lot_depth_m", "house_width_m", "house_depth_m")
PLACEHOLDER_RULES = (
    "deck.min_setback_m",
    "deck.rail_height_m",
    "pergola.max_height_m",
    "fire_pit.min_clearance_to_house_m",
    "fire_pit.min_clearance_to_fence_m",
)
ParamName = Literal[
    "length_m",
    "width_m",
    "diameter_m",
    "height_m",
    "top_m_above_ground",
    "rail_height_m",
    "post_spacing_m",
    "mature_height_m",
]
ObjectRef = Annotated[
    str, StringConstraints(pattern=r"^(deck|pergola|fire_pit|planting|fence)-[1-9][0-9]?$")
]
Anchor = Literal["yard_centre", "against_house", "next_to"]
RefusalCode = Literal[
    "ungrounded_number",
    "unit_missing",
    "unit_mismatch",
    "compound_unit",
    "unknown_object",
    "not_a_param",
    "not_supported",
    "not_positive",
    "out_of_range",
    "not_parametric",
    "no_anchor",
    "no_option",
    "invalid_reply",
    "engine_refused",
    "clarify",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Amount(_Strict):
    """A number with where it came from. Copy it exactly as the user wrote it, in their unit."""

    value: float
    unit: Unit
    source: Literal["text", "fact"] = "text"
    fact: Literal["lot_width_m", "lot_depth_m", "house_width_m", "house_depth_m"] | None = None

    @model_validator(mode="after")
    def _fact_if_and_only_if_fact(self) -> "Amount":
        if (self.source == "fact") != (self.fact is not None):
            raise ValueError("`fact` is set if and only if source is 'fact'")
        return self


class SetSize(_Strict):
    param: ParamName
    to: Amount | None = None  # a new size
    by: Amount | None = None  # a change; negative for smaller

    @model_validator(mode="after")
    def _one_of(self) -> "SetSize":
        if (self.to is None) == (self.by is None):
            raise ValueError("give exactly one of `to` and `by`")
        return self


class AddObject(_Strict):
    op: Literal["add_object"]
    kind: objects.ChatKind
    near: Anchor = "yard_centre"
    ref: ObjectRef | None = None  # the object it goes next to
    sizes: list[SetSize] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _ref(self) -> "AddObject":
        if (self.near == "next_to") != (self.ref is not None):
            raise ValueError("`ref` is set if and only if near is 'next_to'")
        if any(s.by is not None for s in self.sizes):
            raise ValueError("a new object takes sizes with `to`, not `by`")
        return self


class MoveObject(_Strict):
    op: Literal["move_object"]
    ref: ObjectRef
    direction: (
        Literal["north", "south", "east", "west", "toward_house", "away_from_house"] | None
    ) = None
    distance: Amount | None = None
    near: Anchor | None = None
    near_ref: ObjectRef | None = None

    @model_validator(mode="after")
    def _one_way(self) -> "MoveObject":
        by_distance = self.direction is not None and self.distance is not None
        by_anchor = self.near is not None
        if by_distance == by_anchor or (self.direction is None) != (self.distance is None):
            raise ValueError("give a direction with a distance, or `near`")
        if (self.near == "next_to") != (self.near_ref is not None):
            raise ValueError("`near_ref` is set if and only if near is 'next_to'")
        return self


class ResizeObject(_Strict):
    op: Literal["resize_object"]
    ref: ObjectRef
    change: SetSize


class RemoveObject(_Strict):
    op: Literal["remove_object"]
    ref: ObjectRef


class AskRule(_Strict):
    op: Literal["ask_rule"]
    topic: Literal[
        "deck.min_setback_m",
        "deck.rail_height_m",
        "pergola.max_height_m",
        "fire_pit.min_clearance_to_house_m",
        "fire_pit.min_clearance_to_fence_m",
        "other",
    ]


class Clarify(_Strict):
    op: Literal["clarify"]
    why: Literal["no_object_named", "ambiguous_object", "not_an_edit", "unsupported_change"]


EditOp = Annotated[
    AddObject | MoveObject | ResizeObject | RemoveObject | AskRule | Clarify,
    Field(discriminator="op"),
]


class ModelReply(_Strict):
    ops: list[EditOp] = Field(min_length=1, max_length=6)


class Refusal(BaseModel):
    op_index: int | None = None
    code: RefusalCode
    message: str
    quote: str | None = None


class RuleAnswer(BaseModel):
    rule: str
    status: Literal["unknown", "confirmed", "default"]  # never pass or fail
    text: str
