"""`specs_from_stamps` on a stored design: the fixture is shared with viewer/tests/yard/specs.test.ts."""

import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from shapely.geometry import shape

from slopepack.grading import BermSpec, specs_from_stamps

FIX = Path(__file__).parents[1] / "fixtures" / "yard" / "grading" / "specs_from_doc.json"


def _items(doc: dict) -> list[SimpleNamespace]:
    return [
        SimpleNamespace(
            id=s["id"], kind=s["kind"], option=s["option"], params=s["params"],
            geometry=shape(s["geometry_projected"]),
        )
        for s in [*doc["stamps"], *doc["brushes"]]
    ]  # fmt: skip


def test_specs_from_a_stored_design_match_the_shared_fixture() -> None:
    fx = json.loads(FIX.read_text())
    specs = specs_from_stamps(_items(fx["doc"]), fx["option"], tuple(fx["origin"]))
    got = [
        {"type": "berm" if isinstance(s, BermSpec) else "terrace", **asdict(s)} for s in specs
    ]
    assert json.loads(json.dumps(got)) == fx["expected"]
