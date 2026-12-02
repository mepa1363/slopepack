"""Design ops: parse (and, from M1-03, validate and apply) the hand-edit op log (ADR 0029)."""

import json
from typing import Any

from pydantic import ValidationError

from slopepack.design_ops_models import DesignOp


class OpInvalid(ValueError):
    """The value is not a design op under schema/design_ops.schema.json."""


def _has_null(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, dict):
        return any(_has_null(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_null(v) for v in value)
    return False


def parse_op(raw: Any) -> dict:
    """The op as plain JSON data, or OpInvalid. The same accept/reject as the TypeScript
    validator: no coercion (a string is not a number), no NaN or infinity, no null (the schema
    has no null; leave an optional field out). The raw JSON is what the log keeps, not a model
    dump, so numbers and key order are not rewritten."""
    if _has_null(raw):
        raise OpInvalid("null is not allowed; leave an optional field out")
    try:
        text = json.dumps(raw, allow_nan=False)
        DesignOp.model_validate_json(text)
    except (ValidationError, ValueError, TypeError) as err:
        raise OpInvalid(str(err)) from err
    return json.loads(text)
