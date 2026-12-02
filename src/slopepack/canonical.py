"""Canonical JSON: the one byte string a document has, in Python and in TypeScript.

Keys are sorted, there are no spaces, a float with no fraction is written as an integer, and
NaN, infinity, numbers with 0 < |x| < 1e-4 and numbers of 1e15 or more are refused. The last two
are where Python and JavaScript write exponents differently, so refusing them keeps the two
writers byte-identical (see viewer/src/yard/doc/canonical.ts).
"""

import json
import math
from typing import Any

MIN_ABS = 1e-4
MAX_ABS = 1e15


class CanonicalError(ValueError):
    """The value has no canonical form."""


def _number(value: float) -> str:
    if isinstance(value, bool):
        raise CanonicalError("bool is not a number")
    if isinstance(value, int):
        if abs(value) >= MAX_ABS:
            raise CanonicalError(f"{value} is too large to write the same in every language")
        return str(value)
    if not math.isfinite(value):
        raise CanonicalError(f"{value} is not a finite number")
    magnitude = abs(value)
    if 0 < magnitude < MIN_ABS or magnitude >= MAX_ABS:
        raise CanonicalError(f"{value} is outside the range written the same in every language")
    return str(int(value)) if value == int(value) else repr(value)


def _write(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_write(item) for item in value) + "]"
    if isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise CanonicalError("object keys must be strings")
        return (
            "{"
            + ",".join(
                f"{json.dumps(k, ensure_ascii=False)}:{_write(value[k])}" for k in sorted(value)
            )
            + "}"
        )
    raise CanonicalError(f"{type(value).__name__} is not JSON data")


def canonical_json(value: Any) -> str:
    return _write(value)
