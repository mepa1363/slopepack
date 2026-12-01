"""Studio turns a freehand stroke into a design object (ADR 0024, P3); the engine checks it."""

import json
import math
from datetime import date

import pytest
from pydantic import ValidationError
from shapely.geometry import shape

from slopepack.options import load_options
from slopepack.sources import hrdem
from slopepack.steps.derive import derive
from slopepack.studio import design, engine
from slopepack.studio import drawing as studio_drawing
from slopepack.studio.core import Job, StudioError, studio_dir
from slopepack.studio.server import DrawingPreviewRequest, DrawnObjectRequest

DAY = date(2026, 12, 1)
DECK = "d" * 32
PROJECT = "NRCAN-Pair_utm11_2020-1m"


@pytest.fixture
def lot_at_2(city_lot, monkeypatch):
    """A built Studio project with an option A and no features, at revision 2."""
    if not engine.VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lot, serve = city_lot
    monkeypatch.setitem(hrdem.PROJECT_VERTICAL_ACCURACY_M, PROJECT, (0.3, "test record"))
    catalogue = serve(epsg=2955)
    derive(lot)
    monkeypatch.setattr(engine, "HrdemClient", lambda http: catalogue)
    monkeypatch.setattr(engine, "_select", lambda *a, **k: {"dls": None})
    monkeypatch.setattr(engine, "dem", lambda *a, **k: {})
    monkeypatch.setattr(engine, "clip", lambda *a, **k: {})
    monkeypatch.setattr(engine, "derive", lambda *a, **k: {})
    studio_dir(lot).mkdir(exist_ok=True)
    engine.build(lot, job(lot), 0, None, None)
    snapshot = design.draft_state(lot)
    design.save_draft(
        lot, 1, design.Draft(options={"A": "Deck"}), "edit", snapshot["source_options_sha"]
    )
    return lot


def job(lot) -> Job:
    return Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []})


def walk(corners, step=0.5):
    out = []
    for a, b in zip(corners, [*corners[1:], corners[0]], strict=True):
        n = max(1, round(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return out


# 4 m by 3 m east of the house (whose wall is at easting 705020), drawn with a few cm of error
SLOPPY = [(705_022.03, 5_659_012.04), (705_026.05, 5_659_012.01),
          (705_026.02, 5_659_015.03), (705_022.0, 5_659_015.0)]  # fmt: skip
STROKE = [*walk(SLOPPY), (705_022.03, 5_659_012.2)]  # stops 0.16 m short of the start


def draft_objects(lot) -> list[dict]:
    return engine.state(lot)["draft"]["objects"]


def add_drawn(lot, expected=2, kind="deck", stroke=STROKE, cleanup=True):
    return studio_drawing.add_drawn_object(
        lot, job(lot), expected, kind=kind, option="A", stroke=stroke, cleanup=cleanup,
        object_id=DECK, today=DAY,
    )  # fmt: skip


def test_preview_cleans_the_stroke_and_changes_nothing_in_the_project(lot_at_2) -> None:
    lot = lot_at_2
    before = engine.state(lot)["revision"]
    out = studio_drawing.preview(lot, before, option="A", stroke=STROKE, cleanup=True)
    assert engine.state(lot)["revision"] == before and draft_objects(lot) == []
    assert out["closed"] and out["allowed_kinds"] == ["deck", "pergola", "fire_pit", "planting"]
    assert shape(out["geometry"]).area == pytest.approx(12.0, abs=1e-6)
    assert out["report"]["headline"] == "Your sketch is 3.0 m wide. We cleaned the edges."
    raw = studio_drawing.preview(lot, before, option="A", stroke=STROKE, cleanup=False)
    assert raw["report"]["kept_raw"] and raw["report"]["headline"].endswith("as you drew it.")
    assert len(raw["geometry"]["coordinates"][0]) - 1 == len(STROKE)


def test_a_drawn_deck_becomes_a_designed_object_with_user_set_sizes(lot_at_2) -> None:
    lot = lot_at_2
    result = add_drawn(lot)
    assert engine.state(lot)["revision"] == 3 and result["check_revision"] == 3
    (deck,) = draft_objects(lot)
    assert (deck["kind"], deck["status"]) == ("deck", "designed")
    poly = shape(deck["geometry_projected"])
    assert poly.area == pytest.approx(12.0, abs=1e-6)
    assert sorted(round(c, 6) for c in poly.bounds) == sorted(
        [705_022.0, 5_659_012.0, 705_026.0, 5_659_015.0]
    )
    assert deck["params"]["length_m"] == {
        "value": pytest.approx(4.0, abs=1e-6),
        "source": "user-set",
    }
    assert deck["params"]["width_m"]["source"] == "user-set"
    assert deck["params"]["top_m_above_ground"]["source"] == "default"
    assert deck["heading_deg"] == pytest.approx(90.0, abs=1e-6)
    method = deck["provenance"]["method"]
    assert "ADR 0024" in method and "Closed a" in method  # every change, with its size
    assert deck["provenance"]["status"] == "designed" and deck["provenance"]["sigma_v_m"] > 0
    assert design.checks(lot)["status"] == "current"
    assert [o.studio_id for o in load_options(lot.root / "options.gpkg").objects] == [DECK]


def test_keeping_the_raw_stroke_keeps_every_point(lot_at_2) -> None:
    lot = lot_at_2
    add_drawn(lot, cleanup=False)
    (deck,) = draft_objects(lot)
    assert len(deck["geometry_projected"]["coordinates"][0]) - 1 == len(STROKE)
    assert "as you drew it" in deck["provenance"]["method"]


def test_a_fire_pit_takes_the_diameter_of_the_circle_of_equal_area(lot_at_2) -> None:
    lot = lot_at_2
    add_drawn(lot, kind="fire_pit")
    (pit,) = draft_objects(lot)
    assert pit["params"]["diameter_m"]["source"] == "user-set"
    assert pit["params"]["diameter_m"]["value"] == pytest.approx(
        2 * (12.0 / 3.141592653589793) ** 0.5, abs=1e-6
    )


def test_an_open_stroke_makes_a_fence_and_a_polygon_kind_is_refused_in_words(lot_at_2) -> None:
    lot = lot_at_2
    line = [(705_022.0, 5_659_020.0 + i * 0.5) for i in range(10)]
    with pytest.raises(StudioError) as err:
        add_drawn(lot, kind="deck", stroke=line)
    assert err.value.code == "invalid_drawing" and "apart" in str(err.value)
    assert draft_objects(lot) == [] and engine.state(lot)["revision"] == 2  # nothing changed
    add_drawn(lot, kind="fence", stroke=line)
    (fence,) = draft_objects(lot)
    assert fence["geometry_projected"]["type"] == "LineString"
    assert shape(fence["geometry_projected"]).length == pytest.approx(4.5, abs=1e-6)
    assert fence["heading_deg"] == pytest.approx(0.0, abs=1e-6)


def test_a_stale_revision_is_refused(lot_at_2) -> None:
    with pytest.raises(StudioError) as err:
        add_drawn(lot_at_2, expected=1)
    assert err.value.code == "stale_revision"


def test_the_requests_bound_the_stroke() -> None:
    ok = {"expected_revision": 2, "option": "A", "stroke": [[705_000.0, 5_659_000.0]] * 3}
    assert DrawingPreviewRequest.model_validate(ok).cleanup is True
    for bad in (
        {**ok, "stroke": [[705_000.0, 5_659_000.0]] * 2},
        {**ok, "stroke": [[705_000.0, 5_659_000.0]] * 2001},
        {**ok, "stroke": [[1.0, 2.0]] * 3},
        {**ok, "stroke": [[705_000.0, 5_659_000.0, 1.0]] * 3},
    ):
        with pytest.raises(ValidationError):
            DrawingPreviewRequest.model_validate(bad)
    with pytest.raises(ValidationError):
        DrawnObjectRequest.model_validate({**ok, "kind": "gazebo"})
    assert DrawnObjectRequest.model_validate({**ok, "kind": "deck"}).cleanup is True


def as_multipolygons(lot) -> None:
    """The City's resolve step stores the parcel and footprints as MultiPolygon."""
    path = lot.work / "site.json"
    site = json.loads(path.read_text())
    for item in (site["parcel"], *site["footprints"]):
        g = item["geometry"]
        item["geometry"] = {"type": "MultiPolygon", "coordinates": [g["coordinates"]]}
    path.write_text(json.dumps(site))


def test_a_multipolygon_house_gives_a_frame_and_the_stroke_is_squared_to_it(lot_at_2) -> None:
    lot = lot_at_2
    as_multipolygons(lot)
    draft = studio_drawing._draft(lot, engine.state(lot))
    frame, references = studio_drawing.frame_and_references(lot, draft, "A")
    assert frame is not None and frame.heading_deg in (0.0, 90.0)
    assert [r.name for r in references] == ["the lot line", "the house wall"]
    # the same 4 m by 3 m shape drawn 3 degrees off the house: the engine turns all four edges
    cx, cy = 705_024.0, 5_659_013.5
    c, sn = math.cos(math.radians(3.0)), math.sin(math.radians(3.0))
    turned = [
        (cx + c * (x - cx) - sn * (y - cy), cy + sn * (x - cx) + c * (y - cy)) for x, y in SLOPPY
    ]
    out = studio_drawing.preview(
        lot, 2, option="A", stroke=[*walk(turned), turned[0]], cleanup=True
    )
    assert len(out["report"]["squared_edges"]) == 4
    assert shape(out["geometry"]).area == pytest.approx(12.0, abs=1e-6)
    # a corner 0.1 m inside the lot line (easting 705030) lands on it (the grid holds it there too)
    near = [
        (705_026.0, 5_659_012.0),
        (705_029.9, 5_659_012.0),
        (705_029.9, 5_659_015.0),
        (705_026.0, 5_659_015.0),
    ]
    out = studio_drawing.preview(lot, 2, option="A", stroke=[*walk(near), near[0]], cleanup=True)
    assert max(x for x, _ in out["geometry"]["coordinates"][0]) == pytest.approx(
        705_030.0, abs=1e-6
    )


def test_a_stroke_far_from_the_lot_is_refused(lot_at_2) -> None:
    far = [
        (705_900.0, 5_659_012.0),
        (705_904.0, 5_659_012.0),
        (705_904.0, 5_659_015.0),
        (705_900.0, 5_659_015.0),
    ]
    with pytest.raises(StudioError) as err:
        studio_drawing.preview(lot_at_2, 2, option="A", stroke=[*walk(far), far[0]], cleanup=True)
    assert err.value.code == "invalid_drawing" and "within 100 m" in str(err.value)
