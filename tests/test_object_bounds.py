"""Objects are bounded in size and place before anything is sampled (review fix)."""

import pytest
from pydantic import ValidationError
from shapely.geometry import box, mapping

from slopepack import objects as o
from slopepack.studio import design
from slopepack.studio.server import ObjectAddRequest, ObjectUpdateRequest

BODY = {"expected_revision": 2, "option": "A", "x": 705_025.0, "y": 5_659_030.0}


def draft_object(kind="deck", geometry=None, params=None) -> dict:
    p = params or o.default_params(kind)
    g = geometry or o.build_geometry(kind, 705_025.0, 5_659_030.0, 0.0, p)
    return {
        "id": "d" * 32, "kind": kind, "option": "A", "geometry_projected": mapping(g),
        "heading_deg": 0.0, "params": p, "status": "designed",
        "provenance": {"source": "studio", "method": "m", "acquired": "2026-12-01",
                       "status": "designed", "sigma_v_m": 0.1},
    }  # fmt: skip


def test_a_fence_is_at_most_100_m_long() -> None:
    p = o.default_params("fence")
    assert o.build_geometry("fence", 0.0, 0.0, 0.0, p, end=(0.0, 100.0)).length == 100.0
    with pytest.raises(ValueError, match="at most 100"):
        o.build_geometry("fence", 705_000.0, 5_659_000.0, 0.0, p, end=(999_999.0, 9_999_999.0))


def test_a_fence_request_with_end_points_thousands_of_kilometres_away_is_refused_at_once() -> None:
    far = {**BODY, "kind": "fence", "end_x": 999_999.0, "end_y": 9_999_999.0}
    with pytest.raises(ValidationError, match="at most 100"):
        ObjectAddRequest.model_validate(far)
    ObjectAddRequest.model_validate({**far, "end_x": 705_050.0, "end_y": 5_659_030.0})  # 25 m


def test_a_param_is_at_most_100_m() -> None:
    p = o.default_params("deck")
    p["length_m"] = {"value": 1e6, "source": "user-set"}
    assert any("at most 100" in m for m in o.params_problems("deck", p))


def test_a_polygon_must_match_its_own_size_params() -> None:
    design.DraftObject.model_validate(draft_object())  # the engine's own footprint is accepted
    huge = box(705_000, 5_659_000, 705_900, 5_659_900)
    with pytest.raises(ValidationError, match="does not match"):
        design.DraftObject.model_validate(draft_object(geometry=huge))
    p = o.default_params("fire_pit")
    with pytest.raises(ValidationError, match="does not match"):
        design.DraftObject.model_validate(
            draft_object("fire_pit", geometry=box(0, 0, 1, 1).buffer(50), params=p)
        )


def test_a_drafted_fence_longer_than_100_m_is_refused() -> None:
    from shapely.geometry import LineString

    line = LineString([(705_000.0, 5_659_000.0), (705_200.0, 5_659_000.0)])
    with pytest.raises(ValidationError, match="at most 100"):
        design.DraftObject.model_validate(draft_object("fence", geometry=line))


def test_the_extent_check_accepts_a_turned_footprint() -> None:
    p = o.default_params("deck")
    turned = o.rotate_geometry(o.build_geometry("deck", 705_025.0, 5_659_030.0, 0.0, p), 0.0, 37.0)
    design.DraftObject.model_validate({**draft_object(geometry=turned), "heading_deg": 37.0})
    pit = o.rotate_geometry(
        o.build_geometry("fire_pit", 705_025.0, 5_659_030.0, 0.0, o.default_params("fire_pit")),
        0.0,
        11.0,
    )
    design.DraftObject.model_validate(draft_object("fire_pit", geometry=pit))


def test_a_move_request_cannot_reach_beyond_the_coordinate_range() -> None:
    with pytest.raises(ValidationError):
        ObjectUpdateRequest.model_validate({"expected_revision": 3, "x": 5.0, "y": 5.0})


def test_a_footprint_that_does_not_match_its_params_is_refused_when_the_file_is_read(
    tmp_path,
) -> None:
    from slopepack.options import OptionsError, load_options
    from tests.synthetic import object_feature, write_options

    wrong = box(705_000, 5_659_000, 705_020, 5_659_020)  # 20 x 20 m with deck defaults of 4.8 x 3.6
    path = write_options(tmp_path / "o.gpkg", objects=[object_feature("deck", wrong)])
    with pytest.raises(OptionsError, match="does not match"):
        load_options(path)
