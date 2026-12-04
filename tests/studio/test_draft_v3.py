"""Draft version 3 (ADR 0029 D2, D15): stamps, plants, paint and tombstones; migration; refusals."""
# ruff: noqa: E501

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from shapely.geometry import box

from slopepack import objects
from slopepack.canonical import canonical_json
from slopepack.checkschema import Quantity
from slopepack.option_summary import summarise
from slopepack.options import load_options
from slopepack.studio import design
from slopepack.studio.core import StudioError, migrate_draft_dict

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "yard" / "drafts"
V1 = json.loads((FIXTURES / "v1.json").read_text())
V2 = json.loads((FIXTURES / "v2.json").read_text())
EMPTY_V3 = {"stamps": [], "brushes": [], "plants": [], "paint": None, "tombstones": []}


_RING = V2["features"][0]["geometry_projected"]["coordinates"][0]
EDGES = {  # the params a terrace stamp is stored with besides its level
    "edges": {"value": "w" * (len(_RING) - 1), "source": "default"},
    "batter_ratio": {"value": 3.0, "source": "default"},
}


def test_the_v2_fixture_opens_as_v3_with_every_feature_and_object_unchanged() -> None:
    draft = design.read_draft(V2)
    assert draft.version == 3
    dumped = draft.model_dump(mode="json")
    assert len(dumped["features"]) == len(V2["features"]) == 3
    for got, want in zip(dumped["features"], V2["features"], strict=True):
        assert got == want
    assert [o["kind"] for o in dumped["objects"]] == ["deck", "planting"]  # beds stay objects (D2)
    for got, want in zip(dumped["objects"], V2["objects"], strict=True):
        assert got == want
    assert {k: dumped[k] for k in EMPTY_V3} == EMPTY_V3
    assert dumped["options"] == V2["options"]


def test_a_v1_fixture_reaches_the_same_result() -> None:
    draft = design.read_draft(V1).model_dump(mode="json")
    from_v2 = design.read_draft(V2).model_dump(mode="json")
    assert draft["version"] == 3 and draft["objects"] == []
    assert {k: v for k, v in draft.items() if k != "objects"} == {
        k: v for k, v in from_v2.items() if k != "objects"
    }


def test_migration_is_a_chain_of_exact_steps() -> None:
    assert migrate_draft_dict(V2) == {**V2, "version": 3, **EMPTY_V3}
    assert migrate_draft_dict(V1) == {**V1, "version": 3, "objects": [], **EMPTY_V3}
    v3 = {**V2, "version": 3, **EMPTY_V3}
    assert migrate_draft_dict(v3) == v3


def test_a_stamp_stored_before_edges_gains_them_once_labelled_default() -> None:
    old = {
        "id": "1" * 32, "kind": "terrace", "option": "A",
        "geometry_projected": V2["features"][0]["geometry_projected"],
        "params": {"level_m": {"value": 1091.9, "source": "user-set"}}, "status": "designed",
        "provenance": {"source": "studio", "method": "t", "acquired": "2026-12-02",
                       "status": "designed", "sigma_v_m": None},
    }  # fmt: skip
    migrated = migrate_draft_dict({**V2, "version": 3, "stamps": [old], "plants": [],
                                   "paint": None, "tombstones": []})  # fmt: skip
    params = migrated["stamps"][0]["params"]
    assert migrated["brushes"] == []
    assert params["level_m"] == old["params"]["level_m"]  # the user's number is untouched
    assert params["edges"] == EDGES["edges"] and params["batter_ratio"] == EDGES["batter_ratio"]
    assert design.read_draft({**V2, "version": 3, "stamps": [old], "plants": [],
                              "paint": None, "tombstones": []}).stamps[0].params == params  # fmt: skip
    assert migrate_draft_dict(migrated) == migrated  # a second pass changes nothing


def test_version_4_is_refused_with_a_clear_message() -> None:
    with pytest.raises(StudioError) as err:
        design.read_draft({**V2, "version": 4})
    assert str(err.value) == "This draft is version 4; Studio reads 1, 2 and 3."


def test_a_v3_file_read_by_v2_code_is_refused() -> None:
    v3 = design.read_draft(V2).model_dump(mode="json")
    with pytest.raises(ValidationError) as err:
        design.DraftV2.model_validate(v3)
    assert "version" in str(err.value) and "stamps" in str(err.value)
    assert design.DraftV2.model_validate(V2).version == 2


def test_stamps_plants_paint_and_tombstones_validate() -> None:
    stamp = {
        "id": "1" * 32, "kind": "terrace", "option": "A",
        "geometry_projected": V2["features"][0]["geometry_projected"],
        "params": {"level_m": {"value": 1091.9, "source": "default"}, **EDGES}, "status": "designed",
        "provenance": {"source": "studio", "method": "t", "acquired": "2026-12-02",
                       "status": "designed", "sigma_v_m": None},
    }  # fmt: skip
    plant = {
        "id": "2" * 32, "option": "A", "species": "saskatoon", "bed_id": "b" * 32,
        "geometry_projected": {"type": "Point", "coordinates": [705041.0, 5659026.0]},
        "params": {}, "status": "designed", "provenance": stamp["provenance"],
    }  # fmt: skip
    brush = {
        "id": "3" * 32, "kind": "concept_brush", "option": "A",
        "geometry_projected": {"type": "LineString", "coordinates": [[705003.0, 5659026.0], [705009.0, 5659026.0]]},
        "params": {"mode": {"value": "raise", "source": "user-set"}, "radius_m": {"value": 1.0, "source": "user-set"}, "strength_m": {"value": 0.3, "source": "user-set"}},
        "status": "designed", "provenance": stamp["provenance"],
    }  # fmt: skip  # noqa: E501
    runs = [[0, 0, 3, 0], [1, 0, 2, 3]]  # lawn (class 0) and pavers (class 3)
    paint = {
        "raster_sha256": hashlib.sha256(canonical_json(runs).encode()).hexdigest(),
        "classes": ["lawn", "pavers"], "cell_m": 0.1, "runs": runs,
    }  # fmt: skip
    ok = {**V2, "version": 3, "stamps": [stamp], "brushes": [brush], "plants": [plant], "paint": paint,
          "tombstones": ["9" * 32]}  # fmt: skip
    draft = design.Draft.model_validate(ok)
    assert draft.plants[0].bed_id == "b" * 32 and draft.paint.cell_m == 0.1
    assert draft.brushes[0].params["mode"]["value"] == "raise"
    bad = {
        "stamp kind": {"stamps": [{**stamp, "kind": "wall"}]},
        "stamp param": {"stamps": [{**stamp, "params": {"width_m": {"value": 1, "source": "x"}}}]},
        "bed": {"plants": [{**plant, "bed_id": "d" * 32}]},  # a deck is not a bed
        "bed unknown": {"plants": [{**plant, "bed_id": "7" * 32}]},
        "tombstone reuse": {"tombstones": ["a" * 32]},
        "duplicate id": {"stamps": [stamp, stamp]},
        "cell": {"paint": {**paint, "cell_m": 0.2}},
        "bad hash": {"paint": {**paint, "raster_sha256": "xyz"}},
        "paint class": {"paint": {**paint, "classes": ["lava"]}},
        "repeated class": {"paint": {**paint, "classes": ["lawn", "lawn"]}},
        "class not in runs": {"paint": {**paint, "classes": ["lawn", "pavers", "soil"]}},
        "hash of other runs": {"paint": {**paint, "raster_sha256": "f" * 64}},
        "huge run": {"paint": {**paint, "runs": [[0, 0, 10**10, 0]]}},
        "float run": {"paint": {**paint, "runs": [[0.0, 0, 3, 0], [1, 0, 2, 3]]}},
        "unsorted runs": {"paint": {**paint, "runs": runs[::-1]}},
        "stamp option": {"stamps": [{**stamp, "option": "C"}]},
        "plant option": {"plants": [{**plant, "option": "C"}]},
        "bed in another option": {"plants": [{**plant, "option": "B"}]},
        "plant params": {"plants": [{**plant, "params": {"age": 3}}]},
        "repeated tombstone": {"tombstones": ["9" * 32, "9" * 32]},
        "tombstone on a stamp": {"tombstones": ["1" * 32]},
        "level bool": {"stamps": [{**stamp, "params": {"level_m": {"value": True, "source": "default"}}}]},  # noqa: E501
        "edges short": {"stamps": [{**stamp, "params": {**stamp["params"], "edges": {"value": "w", "source": "user-set"}}}]},  # noqa: E501
        "edges letter": {"stamps": [{**stamp, "params": {**stamp["params"], "edges": {"value": "w" * (len(_RING) - 2) + "x", "source": "user-set"}}}]},  # noqa: E501
        "batter zero": {"stamps": [{**stamp, "params": {**stamp["params"], "batter_ratio": {"value": 0, "source": "user-set"}}}]},  # noqa: E501
        "no edges": {"stamps": [{**stamp, "params": {"level_m": stamp["params"]["level_m"]}}]},
        "unclosed ring": {"stamps": [{**stamp, "geometry_projected": {"type": "Polygon", "coordinates": [_RING[:-1] + [[_RING[0][0] + 1, _RING[0][1]]]]}}]},  # noqa: E501
        "brush polygon": {"brushes": [{**brush, "geometry_projected": stamp["geometry_projected"]}]},
        "brush smooth": {"brushes": [{**brush, "params": {**brush["params"], "mode": {"value": "smooth", "source": "user-set"}}}]},  # noqa: E501
        "brush option": {"brushes": [{**brush, "option": "C"}]},
        "brush id reused": {"brushes": [{**brush, "id": stamp["id"]}]},
        "too many strokes": {"brushes": [{**brush, "id": f"{n:032x}"} for n in range(301)]},
        "too many brush points": {"brushes": [{**brush, "id": f"{n:032x}", "geometry_projected": {"type": "LineString", "coordinates": [[705003 + k * 0.001, 5659026] for k in range(500)]}} for n in range(101)]},  # noqa: E501
        "level range": {"stamps": [{**stamp, "params": {"level_m": {"value": 99999, "source": "default"}}}]},  # noqa: E501
    }  # fmt: skip
    for name, change in bad.items():
        with pytest.raises(ValidationError):
            design.Draft.model_validate({**ok, **change})
            pytest.fail(name)


def test_the_option_summary_inputs_do_not_change_when_a_v2_draft_becomes_v3(tmp_path) -> None:
    def summary(draft) -> dict:
        loaded, _ = design.write_options(tmp_path / "options.gpkg", draft)
        again = load_options(tmp_path / "options.gpkg")
        (tmp_path / "options.gpkg").unlink()
        return summarise(
            terraces=[(t.option, t.geometry) for t in again.terraces],
            objects=again.objects, parcel=box(704000, 5658000, 706000, 5660000), roofs=None,
            fill=Quantity(value=10.0, low=9.0, high=11.0, unit="m3", status="designed",
                          prov=["options"], method="t"),
            object_checks=[], conflicts=[], findings=[], drainage=None, area_prov=["options"],
        ).model_dump(mode="json")  # fmt: skip

    assert summary(design.read_draft(V2)) == summary(design.DraftV2.model_validate(V2))
    assert objects.KINDS  # planting beds are still objects


def _stamp_and_brush() -> tuple[dict, dict]:
    prov = {"source": "studio", "method": "t", "acquired": "2026-12-02",
            "status": "designed", "sigma_v_m": None}  # fmt: skip
    ring = [[705002.0, 5659022.0], [705012.0, 5659022.0], [705012.0, 5659030.0],
            [705002.0, 5659030.0], [705002.0, 5659022.0]]  # fmt: skip
    stamp = {
        "id": "1" * 32, "kind": "terrace", "option": "A",
        "geometry_projected": {"type": "Polygon", "coordinates": [ring]},
        "params": {"level_m": {"value": 1000.7, "source": "user-set"},
                   "edges": {"value": "wwbw", "source": "user-set"},
                   "batter_ratio": {"value": 2.5, "source": "user-set"}},
        "status": "designed", "provenance": prov,
    }  # fmt: skip
    brush = {
        "id": "3" * 32, "kind": "concept_brush", "option": "A",
        "geometry_projected": {"type": "LineString",
                               "coordinates": [[705003.0, 5659026.0], [705009.0, 5659026.0]]},
        "params": {"mode": {"value": "raise", "source": "user-set"},
                   "radius_m": {"value": 1.0, "source": "user-set"},
                   "strength_m": {"value": 0.3, "source": "user-set"}},
        "status": "designed", "provenance": prov,
    }  # fmt: skip
    return stamp, brush


def test_stamps_and_brushes_reach_the_engine_with_their_studio_ids(tmp_path) -> None:
    stamp, brush = _stamp_and_brush()
    draft = design.Draft.model_validate(
        {
            **design.read_draft(V2).model_dump(mode="json"),
            "features": [],
            "objects": [],
            "stamps": [stamp],
            "brushes": [brush],
        }  # fmt: skip
    )
    loaded, feature_map = design.write_options(tmp_path / "o.gpkg", draft)
    assert [(s.id, s.kind) for s in loaded.stamps] == [
        ("1" * 32, "terrace"),
        ("3" * 32, "concept_brush"),
    ]
    assert loaded.stamps[0].params["edges"]["value"] == "wwbw"
    assert feature_map == {  # the pad, and one derived wall per `w` edge
        "1" * 32: "1" * 32, f"{'1' * 32}:e0": "1" * 32,
        f"{'1' * 32}:e1": "1" * 32, f"{'1' * 32}:e3": "1" * 32, "3" * 32: "3" * 32,
    }  # fmt: skip
    again = load_options(tmp_path / "o.gpkg")
    assert [s.params for s in again.stamps] == [s.params for s in loaded.stamps]


def test_plants_and_paint_are_written_instead_of_refused(tmp_path) -> None:
    ok = design.read_draft(V2).model_dump(mode="json")
    prov = {"source": "studio", "method": "t", "acquired": "2026-12-02",
            "status": "designed", "sigma_v_m": None}  # fmt: skip
    plant = {
        "id": "2" * 32, "option": "A", "species": "saskatoon", "bed_id": None,
        "geometry_projected": {"type": "Point", "coordinates": [705041.0, 5659026.0]},
        "params": {}, "status": "designed", "provenance": prov,
    }  # fmt: skip
    runs = [[0, 0, 3, 0]]
    paint = {
        "raster_sha256": hashlib.sha256(canonical_json(runs).encode()).hexdigest(),
        "classes": ["lawn"], "cell_m": 0.1, "runs": runs,
    }  # fmt: skip
    for extra in ({"plants": [plant]}, {"paint": paint}, {"plants": [plant], "paint": paint}):
        loaded, _ = design.write_options(
            tmp_path / "o.gpkg", design.Draft.model_validate({**ok, **extra})
        )
        assert loaded.terraces  # the design is written; plants and paint are not a refusal


def test_a_stored_v2_state_with_history_opens_as_v3(city_lot) -> None:
    from slopepack.studio import engine
    from slopepack.studio.core import studio_dir

    lot, _ = city_lot
    studio_dir(lot).mkdir(exist_ok=True)
    engine.save_state(lot, {"revision": 2, "draft": V2, "undo": [V2], "redo": [V2]})
    current = engine.state(lot)
    for draft in (current["draft"], current["undo"][0], current["redo"][0]):
        assert draft["version"] == 3 and draft["tombstones"] == []


def test_a_patio_with_more_than_80_edges_stays_readable_after_migration() -> None:
    ring = [[705000.0 + k, 5659000.0 + (k % 2)] for k in range(100)] + [[705000.0, 5659000.0]]
    old = {
        "id": "1" * 32, "kind": "terrace", "option": "A",
        "geometry_projected": {"type": "Polygon", "coordinates": [ring]},
        "params": {"level_m": {"value": 1091.9, "source": "user-set"}}, "status": "designed",
        "provenance": {"source": "studio", "method": "t", "acquired": "2026-12-02",
                       "status": "designed", "sigma_v_m": None},
    }  # fmt: skip
    raw = {**V2, "version": 3, "stamps": [old], "plants": [], "paint": None, "tombstones": []}
    draft = design.read_draft(raw)  # no error: the old outline is kept as it is
    assert draft.stamps[0].params["edges"]["value"] == "w" * 100
