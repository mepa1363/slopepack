"""Path, berm and steps stamps store the op's geometry and parameters.

A wall stamp stays refused.
"""

import json
from pathlib import Path

import pytest
from shapely.geometry import LineString

from slopepack.design_ops import OpRefused, apply
from slopepack.grading import BermSpec, PathSpec, StepsSpec, specs_from_stamps
from slopepack.studio.design import Draft

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "fixtures/yard/ops/stamps.json").read_text())["base"]
LINE = [[705000, 5659000], [705012, 5659000], [705012, 5659006]]


def _op(kind: str, ident: str, values: dict, note: str) -> dict:
    return {
        "op": "add",
        "op_id": "b" * 32,
        "origin": "hand",
        "at": "2026-12-04",
        "target": "stamp",
        "id": ident,
        "kind": kind,
        "option": "A",
        "note": note,
        "geometry_projected": {"type": "LineString", "coordinates": LINE},
        "values": values,
    }


def test_a_path_berm_and_steps_are_stored_and_the_draft_accepts_them() -> None:
    doc = apply(
        BASE,
        _op(
            "path",
            "a" * 32,
            {
                "width_m": {"v": 1, "src": "default"},
                "max_cross_slope_pct": {"v": 2, "src": "default"},
                "regrade": {"v": False, "src": "default"},
            },
            "drawn path",
        ),
    )
    doc = apply(
        doc,
        _op(
            "berm",
            "c" * 32,
            {
                "height_m": {"v": 0.5, "src": "default"},
                "width_m": {"v": 2, "src": "default"},
            },
            "drawn mound or swale",
        ),
    )
    doc = apply(
        doc,
        _op(
            "steps",
            "d" * 32,
            {
                "max_riser_m": {"v": 0.17, "src": "default"},
                "tread_m": {"v": 0.3, "src": "default"},
                "width_m": {"v": 1, "src": "default"},
                "landing_every_n": {"v": 0, "src": "default"},
            },
            "drawn steps",
        ),
    )
    assert [s["kind"] for s in doc["stamps"]] == ["path", "berm", "steps"]
    assert doc["stamps"][0]["params"] == {
        "width_m": {"value": 1, "source": "default"},
        "max_cross_slope_pct": {"value": 2, "source": "default"},
        "regrade": {"value": False, "source": "default"},
    }
    assert doc["stamps"][0]["geometry_projected"]["coordinates"] == LINE
    assert doc["stamps"][1]["params"]["height_m"] == {"value": 0.5, "source": "default"}
    assert doc["stamps"][2]["params"]["max_riser_m"] == {"value": 0.17, "source": "default"}
    assert doc["stamps"][2]["params"]["landing_every_n"] == {"value": 0, "source": "default"}
    Draft.model_validate(doc)


def test_a_wall_stamp_is_still_refused() -> None:
    op = _op("wall", "e" * 32, {"level_m": {"v": 1000, "src": "default"}}, "a wall")
    op["geometry_projected"] = {"type": "Polygon", "coordinates": [LINE + [LINE[0]]]}
    with pytest.raises(OpRefused) as err:
        apply(BASE, op)
    assert err.value.code == "not_supported"


def test_specs_from_stamps_grades_a_path_and_a_berm_and_returns_steps() -> None:
    def item(kind: str, params: dict) -> object:
        return type(
            "S",
            (),
            {
                "id": kind,
                "option": "A",
                "kind": kind,
                "params": params,
                "geometry": LineString(LINE),
            },
        )()

    specs = specs_from_stamps(
        [
            item(
                "path",
                {
                    "width_m": {"value": 1},
                    "max_cross_slope_pct": {"value": 2},
                    "regrade": {"value": False},
                },
            ),
            item("berm", {"height_m": {"value": -0.5}, "width_m": {"value": 2}}),
            item(
                "steps",
                {
                    "max_riser_m": {"value": 0.17},
                    "tread_m": {"value": 0.3},
                    "width_m": {"value": 1},
                    "landing_every_n": {"value": 0},
                },
            ),
        ],
        "A",
        (705000, 5659000),
    )
    assert specs == [
        PathSpec("path", [(0, 0), (12, 0), (12, 6)], 1.0, 2.0, None, False, "designed"),
        BermSpec("berm", [(0, 0), (12, 0), (12, 6)], -0.5, 2.0, "designed"),
        StepsSpec("steps", [(0, 0), (12, 0), (12, 6)], 0.17, 0.3, 1.0, 0),
    ]
