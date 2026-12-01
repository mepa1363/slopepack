"""Delivery and design objects: an objects-only option is refused, a mixed one says objects are
left out, and the homeowner's tree and eave decisions reach the staged pack."""

import json
from datetime import date

import pytest
from tests.studio.conftest import _job

from slopepack.studio import delivery, design, engine
from slopepack.studio import objects as studio_objects
from slopepack.studio.core import StudioError, studio_dir

SQUARE = [
    (705002.0, 5659022.0), (705012.0, 5659022.0), (705012.0, 5659030.0),
    (705002.0, 5659030.0), (705002.0, 5659022.0),
]  # fmt: skip
TERRACE = {
    "id": "a" * 32, "kind": "terrace", "option": "A", "material": "patio", "level_m": 998.5,
    "geometry_projected": {"type": "Polygon", "coordinates": [SQUARE]},
}  # fmt: skip
DAY = date(2026, 12, 1)


@pytest.fixture
def two_options(lot_at_2):
    """Option A has a terrace and a deck; option B has only a pergola. Checks are current."""
    lot = lot_at_2
    sha = design.draft_state(lot)["source_options_sha"]
    draft = design.Draft(options={"A": "Patio", "B": "Pergola"}, features=[TERRACE])
    design.save_draft(lot, 2, draft, "edit", sha)
    studio_objects.add_object(
        lot, _job(lot), 3, kind="deck", option="A", x=705_025.0, y=5_659_030.0,
        object_id="d" * 32, today=DAY,
    )  # fmt: skip
    studio_objects.add_object(
        lot, _job(lot), 4, kind="pergola", option="B", x=705_025.0, y=5_659_035.0,
        object_id="e" * 32, today=DAY,
    )  # fmt: skip
    return lot


def generate(lot, slots, formats=("dxf",)):
    return delivery.generate(
        lot, _job(lot), engine.state(lot)["revision"], list(slots), list(formats),
        slots[0] if slots else None, "", "", True,
    )  # fmt: skip


def test_an_option_of_only_objects_is_refused_with_its_name(two_options) -> None:
    with pytest.raises(StudioError) as err:
        generate(two_options, ["B"])
    assert err.value.code == "objects_only"
    assert "Option B" in str(err.value) and "no terrace" in str(err.value)
    assert not list((studio_dir(two_options) / "deliveries").glob("*/manifest.json"))


def test_a_mixed_option_is_delivered_and_the_pack_says_objects_are_not_in_it(two_options) -> None:
    manifest = generate(two_options, ["A"], ("viewer", "dxf"))
    assert manifest["options"] == ["A"]
    assert manifest["notes"] == [delivery.OBJECTS_NOT_INCLUDED]
    html = (studio_dir(two_options) / "deliveries" / manifest["id"] / "index.html").read_text()
    assert delivery.OBJECTS_NOT_INCLUDED in html


def test_a_delivery_with_no_objects_has_no_such_note(lot_at_2) -> None:
    sha = design.draft_state(lot_at_2)["source_options_sha"]
    design.save_draft(
        lot_at_2, 2, design.Draft(options={"A": "P"}, features=[TERRACE]), "edit", sha
    )
    from slopepack.studio.design import recalculate

    recalculate(lot_at_2, _job(lot_at_2), 3)
    assert generate(lot_at_2, ["A"])["notes"] == []


def test_tree_and_eave_decisions_are_staged_with_the_pack(two_options, monkeypatch) -> None:
    lot = two_options
    (lot.root / "eave.json").write_text(json.dumps({"version": 1, "confirmations": {}}))
    (lot.root / "trees.json").write_text(json.dumps({"version": 1, "decisions": {}}))
    seen = {}
    real = delivery.package

    def spy(stage, **kw):
        seen["files"] = sorted(p.name for p in stage.root.glob("*.json"))
        return real(stage, **kw)

    monkeypatch.setattr(delivery, "package", spy)
    generate(lot, ["A"])
    assert "eave.json" in seen["files"] and "trees.json" in seen["files"]
