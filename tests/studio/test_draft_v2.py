"""Draft version 2 (ADR 0023): objects, migration from version 1, and the refusal the other way."""

import json

import pytest
from pydantic import ValidationError
from shapely.geometry import mapping, shape

from slopepack import objects
from slopepack.options import load_options
from slopepack.studio import design, engine
from slopepack.studio.core import StudioError, migrate_draft_dict, studio_dir

SQUARE = [
    (705002.0, 5659022.0),
    (705012.0, 5659022.0),
    (705012.0, 5659030.0),
    (705002.0, 5659030.0),
    (705002.0, 5659022.0),
]
TERRACE = {"id": "a" * 32, "kind": "terrace", "option": "A", "material": "patio", "level_m": 1000.7,
           "geometry_projected": {"type": "Polygon", "coordinates": [SQUARE]}}  # fmt: skip
WALL_LINE = [(705012.0, 5659022.0), (705012.0, 5659030.0)]
WALL = {"id": "c" * 32, "kind": "wall", "option": "A", "material": "block", "level_m": None,
        "geometry_projected": {"type": "LineString", "coordinates": WALL_LINE}}  # fmt: skip
V1 = {"version": 1, "units": "m", "crs": "EPSG:2955", "vertical_datum": "CGVD2013",
      "options": {"A": "Patio"}, "features": [TERRACE, WALL]}  # fmt: skip


def deck_object(oid: str = "d" * 32, option: str = "A") -> dict:
    geometry = objects.build_geometry(
        "deck", 705_025.0, 5_659_025.0, 0.0, objects.default_params("deck")
    )
    return {
        "id": oid, "kind": "deck", "option": option, "heading_deg": 0.0,
        "geometry_projected": mapping(geometry),
        "params": objects.default_params("deck"), "status": "designed",
        "provenance": {"source": "studio", "method": "test", "acquired": "2026-12-01",
                       "status": "designed", "sigma_v_m": 0.1},
    }  # fmt: skip


def test_a_version_1_draft_opens_as_version_2_with_no_objects_and_nothing_else_changed() -> None:
    migrated = migrate_draft_dict(V1)
    assert migrated["version"] == 3 and migrated["objects"] == []  # v1 -> v2 -> v3 (ADR 0029)
    added = ("version", "objects", "stamps", "brushes", "plants", "paint", "tombstones")
    assert {k: v for k, v in migrated.items() if k not in added} == {
        k: v for k, v in V1.items() if k != "version"
    }
    draft = design.read_draft(V1)
    assert draft.version == 3 and draft.objects == []
    assert [f.model_dump(mode="json") for f in draft.features] == [
        design.Feature.model_validate(f).model_dump(mode="json") for f in V1["features"]
    ]


def test_a_version_2_draft_read_by_version_1_code_is_refused_loudly() -> None:
    v2 = {**V1, "version": 2, "objects": [deck_object()]}
    with pytest.raises(ValidationError) as err:
        design.DraftV1.model_validate(v2)
    assert "version" in str(err.value) and "objects" in str(err.value)
    assert design.read_draft(v2).objects[0].kind == "deck"  # while version 2 code reads it


def test_version_2_code_refuses_a_page_that_still_sends_version_1() -> None:
    with pytest.raises(ValidationError, match="version"):
        design.Draft.model_validate(V1)


def test_an_unknown_draft_version_is_refused() -> None:
    with pytest.raises(StudioError, match="version 4"):
        design.read_draft({**V1, "version": 4})


def test_stored_state_is_migrated_on_read_including_the_history(city_lot) -> None:
    lot, _ = city_lot
    studio_dir(lot).mkdir(exist_ok=True)
    engine.save_state(lot, {"revision": 3, "draft": V1, "undo": [V1], "redo": [V1]})
    current = engine.state(lot)
    for draft in (current["draft"], current["undo"][0], current["redo"][0]):
        assert draft["version"] == 3 and draft["objects"] == []
    assert (
        json.loads((studio_dir(lot) / "state.json").read_text())["draft"]["version"] == 1
    )  # file untouched


def test_objects_need_their_option_a_unique_id_and_a_matching_geometry() -> None:
    ok = {**V1, "version": 3, "objects": [deck_object()]}
    assert design.Draft.model_validate(ok).objects[0].provenance.sigma_v_m == 0.1
    with pytest.raises(ValidationError, match="alternative"):
        design.Draft.model_validate({**ok, "objects": [deck_object(option="B")]})
    with pytest.raises(ValidationError, match="unique"):
        design.Draft.model_validate({**ok, "objects": [deck_object(), deck_object()]})
    with pytest.raises(ValidationError, match="unique"):
        design.Draft.model_validate({**ok, "objects": [deck_object(oid="a" * 32)]})
    fence_as_polygon = {**deck_object(), "kind": "fence", "params": objects.default_params("fence")}
    with pytest.raises(ValidationError, match="fence"):
        design.Draft.model_validate({**ok, "objects": [fence_as_polygon]})
    bad_params = {**deck_object(), "params": {"rail": {"value": True, "source": "default"}}}
    with pytest.raises(ValidationError, match="missing"):
        design.Draft.model_validate({**ok, "objects": [bad_params]})


def test_objects_are_written_to_the_options_file_and_read_back(tmp_path) -> None:
    draft = design.Draft.model_validate({**V1, "version": 3, "objects": [deck_object()]})
    path = tmp_path / "options.gpkg"
    loaded, mapping_ = design.write_options(path, draft)
    (deck,) = loaded.objects
    assert deck.id == "d" * 32 and deck.studio_id == "d" * 32
    assert deck.geometry.area == pytest.approx(17.28)
    assert deck.params == objects.default_params("deck")
    assert deck.provenance.sigma_v_m == 0.1 and deck.heading_deg == 0.0
    assert mapping_ == {"A-T1": "a" * 32, "A-1": "c" * 32}  # objects do not enter the feature map
    # the terraces and the wall are what a version 1 file would hold
    assert len(loaded.terraces) == 1 and len(loaded.walls) == 1
    assert load_options(path).objects[0].id == "d" * 32


def test_a_design_of_only_objects_is_written_a_design_of_nothing_is_not(tmp_path) -> None:
    only = design.Draft.model_validate(
        {"version": 3, "options": {"A": "Deck"}, "objects": [deck_object()]}
    )
    loaded, _ = design.write_options(tmp_path / "options.gpkg", only)
    assert loaded.terraces == [] and len(loaded.objects) == 1
    with pytest.raises(StudioError, match="terrace, an object or a grading stamp"):
        design.write_options(tmp_path / "empty.gpkg", design.Draft.model_validate({"version": 3}))


def test_importing_options_brings_the_objects_back_as_a_version_2_draft(lot) -> None:
    from slopepack.studio.core import Projects

    draft = design.Draft.model_validate({**V1, "version": 3, "objects": [deck_object()]})
    design.write_options(lot.root / "options.gpkg", draft)
    Projects(lot.root.parent).record(lot)
    imported, _ = design.imported_options(lot)
    assert imported.version == 3
    (deck,) = imported.objects
    assert deck.id == "d" * 32 and shape(
        deck.geometry_projected.model_dump(mode="json")
    ).area == pytest.approx(17.28)
    assert deck.params == objects.default_params("deck")
