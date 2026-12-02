"""The design-op schema (M1-01): the generated pydantic models vs the shared fixtures."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from slopepack.design_ops_models import DesignOp

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "schema"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def test_valid_add_is_accepted():
    assert DesignOp.model_validate(load("valid_add")).root.op == "add"


@pytest.mark.parametrize("name", ["extra_field", "unknown_op", "add_without_geometry"])
def test_bad_fixture_is_rejected(name):
    with pytest.raises(ValidationError):
        DesignOp.model_validate(load(name))
