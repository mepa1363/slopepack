"""Design objects (ADR 0023): footprints from named default dimensions, with exact answers."""

import math

import pytest
from shapely.geometry import LineString, Polygon

from slopepack import objects as o


def bounds(g) -> tuple[float, float, float, float]:
    return tuple(round(v, 9) for v in g.bounds)  # type: ignore[return-value]


def test_a_deck_is_a_rectangle_whose_long_side_follows_the_heading() -> None:
    params = o.default_params("deck")
    north = o.build_geometry("deck", 705_025.0, 5_659_025.0, 0.0, params)
    assert isinstance(north, Polygon)
    assert bounds(north) == (705_023.2, 5_659_022.6, 705_026.8, 5_659_027.4)
    assert north.area == pytest.approx(o.DECK_LENGTH_M * o.DECK_WIDTH_M) == pytest.approx(17.28)
    east = o.build_geometry("deck", 705_025.0, 5_659_025.0, 90.0, params)
    assert bounds(east) == (705_022.6, 5_659_023.2, 705_027.4, 5_659_026.8)


def test_each_footprint_is_the_named_default_size() -> None:
    at = (705_025.0, 5_659_025.0)
    sizes = {
        "pergola": o.PERGOLA_LENGTH_M * o.PERGOLA_WIDTH_M,
        "planting": o.PLANTING_LENGTH_M * o.PLANTING_WIDTH_M,
    }
    for kind, area in sizes.items():
        assert o.build_geometry(kind, *at, 0.0, o.default_params(kind)).area == pytest.approx(area)
    pit = o.build_geometry("fire_pit", *at, 0.0, o.default_params("fire_pit"))
    r, n = o.FIRE_PIT_DIAMETER_M / 2, o.CIRCLE_SEGMENTS
    assert pit.area == pytest.approx(0.5 * n * r * r * math.sin(2 * math.pi / n))
    assert pit.centroid.x == pytest.approx(at[0]) and pit.centroid.y == pytest.approx(at[1])


def test_a_fence_runs_from_the_start_along_the_heading_or_to_the_end_point() -> None:
    params = o.default_params("fence")
    line = o.build_geometry("fence", 705_010.0, 5_659_030.0, 90.0, params)
    assert isinstance(line, LineString)
    assert [c for xy in line.coords for c in xy] == pytest.approx(
        [705_010.0, 5_659_030.0, 705_013.0, 5_659_030.0]
    )
    dragged = o.build_geometry(
        "fence", 705_010.0, 5_659_030.0, 0.0, params, end=(705_013.0, 5_659_034.0)
    )
    assert list(dragged.coords) == [(705_010.0, 5_659_030.0), (705_013.0, 5_659_034.0)]
    assert o.line_heading_deg(dragged) == pytest.approx(math.degrees(math.atan2(3, 4)))


def test_a_fence_needs_a_length() -> None:
    with pytest.raises(ValueError, match="no length"):
        o.build_geometry("fence", 1.0, 2.0, 0.0, o.default_params("fence"), end=(1.0, 2.0))


def test_moving_keeps_the_shape_and_rotating_turns_it_about_its_centre() -> None:
    g = o.build_geometry("deck", 705_025.0, 5_659_025.0, 0.0, o.default_params("deck"))
    moved = o.move_geometry(g, 705_020.0, 5_659_030.0)
    assert (moved.centroid.x, moved.centroid.y) == pytest.approx((705_020.0, 5_659_030.0))
    assert moved.area == pytest.approx(g.area)
    turned = o.rotate_geometry(g, 0.0, 90.0)
    assert bounds(turned) == (705_022.6, 5_659_023.2, 705_027.4, 5_659_026.8)
    assert o.normal_heading(450.0) == 90.0 and o.normal_heading(-90.0) == 270.0


def test_defaults_say_they_are_defaults_and_every_kind_has_the_adr_params() -> None:
    assert set(o.default_params("deck")) >= {"top_m_above_ground", "rail"}
    assert set(o.default_params("pergola")) >= {"height_m", "post_spacing_m"}
    assert set(o.default_params("fire_pit")) == {"diameter_m"}
    assert set(o.default_params("planting")) >= {"species_class", "mature_height_m"}
    assert set(o.default_params("fence")) == {"height_m"}
    for kind in o.KINDS:
        for name, p in o.default_params(kind).items():
            assert p["source"] == "default", (kind, name)
        assert o.params_problems(kind, o.default_params(kind)) == []


@pytest.mark.parametrize(
    ("kind", "name", "value", "message"),
    [
        ("deck", "top_m_above_ground", -0.1, "positive"),
        ("deck", "top_m_above_ground", math.nan, "finite"),
        ("deck", "rail", 1.0, "true or false"),
        ("planting", "species_class", "", "text"),
        ("fence", "height_m", True, "number"),
    ],
)
def test_bad_param_values_are_named(kind, name, value, message) -> None:
    params = o.default_params(kind)
    params[name] = {"value": value, "source": "user-set"}
    problems = o.params_problems(kind, params)
    assert len(problems) == 1 and name in problems[0] and message in problems[0]


def test_a_param_must_name_where_it_came_from_and_unknown_params_are_refused() -> None:
    params = o.default_params("deck")
    params["rail"] = {"value": True, "source": "guess"}
    params["colour"] = {"value": "red", "source": "default"}
    del params["top_m_above_ground"]
    problems = o.params_problems("deck", params)
    assert any("rail" in p and "user-set or default" in p for p in problems)
    assert any("colour" in p and "not a deck param" in p for p in problems)
    assert any("top_m_above_ground" in p and "missing" in p for p in problems)


def test_the_provenance_of_an_object_is_designed_and_carries_the_ground_sigma() -> None:
    p = o.ObjectProvenance.model_validate(
        {"source": "studio", "method": "placed by click", "acquired": "2026-12-01",
         "status": "designed", "sigma_v_m": 0.1}
    )  # fmt: skip
    assert p.status == "designed" and p.sigma_v_m == 0.1
    with pytest.raises(ValueError):
        o.ObjectProvenance.model_validate({**p.model_dump(), "status": "measured"})
