"""M6-02: the committed Compare fixture is a valid checks document (the TS test reads it).

Regenerate with `SLOPEPACK_UPDATE_GOLDENS=1 uv run pytest tests/yard/test_compare_fixture.py`.
"""

import json
import os
from pathlib import Path

from slopepack.checkschema import ChecksDoc

FIXTURE = Path(__file__).parents[1] / "fixtures" / "yard" / "compare" / "checks.json"


def q(value, unit="m", low=None, high=None, status="designed", reason=None, sigma=None):
    return {
        "value": value,
        "low": low,
        "high": high,
        "sigma": sigma,
        "unit": unit,
        "status": status if value is not None else "unknown",
        "prov": ["options"],
        "method": "fixture",
        "reason": reason,
    }


def wall(wid, length, height):
    return {
        "id": wid,
        "type": "block",
        "length_m": q(length),
        "max_height_m": q(height, low=height - 0.1, high=height + 0.1),
        "at_chainage_m": q(0.0),
        "combined_height_m": q(height),
        "combined_with": [],
        "permit": None,
        "reason": None,
    }


def option(slot, cut, fill, walls, soil, usable, passed, failed, unknown):
    heights = [w["max_height_m"] for w in walls]
    return {
        "option": slot,
        "terraces": [],
        "cut_m3": q(cut, "m3", cut - 1, cut + 1),
        "fill_m3": q(fill, "m3", fill - 1, fill + 1),
        "changed_area_m2": q(10.0, "m2"),
        "inferred_area_m2": q(0.0, "m2"),
        "walls": walls,
        "conflicts": [],
        "publication_findings": [],
        "drainage": {"status": "unknown", "reason": "fixture"},
        "takeoff": {
            "block_courses": q(0.0, "count"),
            "base_gravel_m3": q(0.0, "m3", 0, 0),
            "backfill_m3": q(0.0, "m3", 0, 0),
        },
        "objects": [],
        "summary": {
            "soil_to_add_m3": q(soil, "m3", soil - 2, soil + 3),
            "usable_area_m2": q(usable, "m2"),
            "checks": {
                "passed": q(passed, "count"),
                "failed": q(failed, "count"),
                "unknown": q(unknown, "count"),
                "placeholder": q(0, "count"),
            },
            "wall_length_m": q(sum(w["length_m"]["value"] for w in walls)),
            "wall_max_height_m": max(heights, key=lambda h: h["value"])
            if heights
            else q(0.0, sigma=0.0, low=0.0, high=0.0),
        },
    }


def build() -> dict:
    return {
        "version": 1,
        "provenance": {
            "options": {
                "source": "fixture",
                "method": "fixture",
                "acquired": "2026-12-02",
                "status": "designed",
                "sigma_v_m": 0.1,
                "sigma_from": "assumed",
            }
        },
        "rules": {},
        "not_checked": [],
        "existing_drainage": None,
        "options": [
            option(
                "A", 12.0, 30.0, [wall("a", 10.0, 0.8), wall("b", 5.0, 1.2)], 31.5, 160.0, 3, 0, 1
            ),
            option("B", 4.0, 6.5, [], 6.5, 90.0, 2, 1, 0),
        ],
    }


def test_the_fixture_is_current_and_a_valid_checks_document() -> None:
    data = build()
    if os.environ.get("SLOPEPACK_UPDATE_GOLDENS"):
        FIXTURE.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    assert json.loads(FIXTURE.read_text()) == data
    ChecksDoc.model_validate(data)
