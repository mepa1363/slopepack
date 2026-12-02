"""The design-op schema (M1-01): the generated pydantic models vs the shared fixtures."""

import json
from pathlib import Path

import pytest

from slopepack.design_ops import OpInvalid, parse_op

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "schema"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def test_valid_add_is_accepted():
    assert parse_op(load("valid_add")) == load("valid_add")


@pytest.mark.parametrize("name", ["extra_field", "unknown_op", "add_without_geometry"])
def test_bad_fixture_is_rejected(name):
    with pytest.raises(OpInvalid):
        parse_op(load(name))


@pytest.mark.parametrize(
    "change",
    [
        {"constructor": 1},
        {"heading_deg": "45"},
        {"heading_deg": True},
        {"note": None},
        {"at": "2026-13-45"},
        {"values": {"constructor": "garbage"}},
        {"geometry_projected": {"type": "Point", "coordinates": ["700000", "5660000"]}},
        {"geometry_projected": {"type": "Point", "coordinates": [float("inf"), 1]}},
    ],
)
def test_hostile_ops_are_rejected_like_the_typescript_validator(change):
    with pytest.raises(OpInvalid):
        parse_op({**load("valid_add"), **change})
