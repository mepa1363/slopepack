"""checks.json: every number carries provenance (CLAUDE.md), enforced by the schema."""

import math
from typing import Any

import pytest
from pydantic import ValidationError

from slopepack.checkschema import ChecksDoc, Quantity
from slopepack.provenance import Provenance
from slopepack.rules_model import BUNDLED, load_rules

PROV = Provenance(
    source="City of Calgary DEM 20 cm",
    method="test",
    acquired="2022",
    status="measured",
    sigma_v_m=0.1,
    sigma_from="assumed",
    dims=3,
)


def q(value, unit="m", status="measured", prov=("dem.measured",), **kw) -> dict[str, Any]:
    d = {"value": value, "unit": unit, "status": status, "prov": list(prov), "method": "m"}
    if value is None:
        d["reason"] = "no data"
        d["status"] = "unknown"
    return d | kw


def drainage() -> dict[str, Any]:
    return {"status": "unknown", "reason": "footprints are rooflines (ADR 0001)"}


def doc(**over) -> dict[str, Any]:
    option = {
        "option": "A",
        "terraces": [{"id": "A-T1", "surface": "lawn", "level_m": q(1000.0, status="designed"),
                      "area_m2": q(80.0, "m2")}],
        "cut_m3": q(10.0, "m3", low=8.0, high=12.0),
        "fill_m3": q(5.0, "m3", low=4.0, high=6.0),
        "changed_area_m2": q(60.0, "m2"),
        "inferred_area_m2": q(0.0, "m2"),
        "walls": [], "conflicts": [], "drainage": drainage(),
        "takeoff": {
            "block_courses": q(0, "count"),
            "base_gravel_m3": q(0.0, "m3", low=0.0, high=0.0),
            "backfill_m3": q(0.0, "m3", low=0.0, high=0.0),
        },
    }  # fmt: skip
    base = {
        "provenance": {"dem.measured": PROV.model_dump(mode="json")},
        "rules": {k: v.model_dump() for k, v in load_rules(BUNDLED).flat().items()},
        "not_checked": ["property-line setbacks"],
        "options": [option],
    }
    return base | over


def test_a_complete_document_validates() -> None:
    ChecksDoc.model_validate(doc())


def test_every_number_in_a_valid_document_sits_in_a_quantity_or_a_record() -> None:
    """Walk the JSON: a numeric leaf is allowed only inside a Quantity, a provenance record or a
    rule value. A bare number anywhere else is a provenance gap."""

    def walk(node: Any, path: str, ctx: str | None, bad: list[str]) -> None:
        if isinstance(node, dict):
            kind = (
                "quantity" if {"value", "unit", "prov"} <= node.keys()
                else ctx
            )  # fmt: skip
            for k, v in node.items():
                nxt = "record" if k in ("provenance", "rules") else kind
                walk(v, f"{path}.{k}", nxt, bad)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]", ctx, bad)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            if ctx is None and path != "$.version":
                bad.append(path)

    d = ChecksDoc.model_validate(doc()).model_dump(mode="json")
    bad: list[str] = []
    walk(d, "$", None, bad)
    assert bad == []
    # the walker catches a bare number
    d["options"][0]["note_m"] = 3.0
    walk(d, "$", None, bad)
    assert bad == ["$.options[0].note_m"]


def test_the_schema_rejects_a_bare_number_field() -> None:
    d = doc()
    d["options"][0]["extra_total_m3"] = 5.0
    with pytest.raises(ValidationError):
        ChecksDoc.model_validate(d)  # extra="forbid": no place for a number without provenance


def test_unresolved_provenance_keys_are_refused() -> None:
    d = doc()
    d["options"][0]["cut_m3"]["prov"] = ["nope"]
    with pytest.raises(ValidationError, match="does not resolve"):
        ChecksDoc.model_validate(d)
    d["options"][0]["cut_m3"]["prov"] = ["rules.retaining_wall.permit_height_m"]
    ChecksDoc.model_validate(d)  # rule keys resolve through `rules`
    d["options"][0]["cut_m3"]["prov"] = ["rules.takeoff.unknown_rule"]
    with pytest.raises(ValidationError, match="does not resolve"):
        ChecksDoc.model_validate(d)


def test_a_quantity_needs_provenance() -> None:
    with pytest.raises(ValidationError, match="at least one provenance key"):
        Quantity.model_validate(q(1.0, prov=()))


def test_volumes_always_carry_a_range_and_the_range_must_contain_the_value() -> None:
    with pytest.raises(ValidationError, match="low/high range"):
        Quantity.model_validate(q(1.0, "m3"))
    with pytest.raises(ValidationError, match="low <= value <= high"):
        Quantity.model_validate(q(1.0, "m3", low=2.0, high=3.0))
    Quantity.model_validate(q(1.0, "m3", low=0.5, high=1.5))


def test_unknown_is_none_with_a_reason_and_never_a_number() -> None:
    assert Quantity.model_validate(q(None)).reason == "no data"
    with pytest.raises(ValidationError, match="needs value None"):
        Quantity.model_validate(q(1.0, status="unknown"))
    with pytest.raises(ValidationError, match="reason"):
        Quantity.model_validate(
            {"value": None, "unit": "m", "status": "unknown", "prov": ["x"], "method": "m"}
        )
    with pytest.raises(ValidationError, match="no range"):
        Quantity.model_validate(q(None, low=1.0))


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_numbers_are_refused(bad) -> None:
    with pytest.raises(ValidationError):
        Quantity.model_validate(q(bad))
    assert math.isfinite(1.0)


def test_unknown_drainage_must_say_why() -> None:
    d = doc()
    d["options"][0]["drainage"] = {"status": "unknown"}
    with pytest.raises(ValidationError, match="needs a reason"):
        ChecksDoc.model_validate(d)
