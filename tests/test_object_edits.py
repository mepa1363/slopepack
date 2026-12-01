"""Resize, anchor and move of design objects (exact answers on synthetic geometry)."""

import math
from fractions import Fraction

import pytest
from shapely.geometry import Polygon, box

from slopepack import objects
from slopepack.object_edits import EditRefused, anchor_point, is_parametric, move_by, resize


def deck(heading=0.0):
    params = objects.default_params("deck")
    return objects.build_geometry("deck", 10, 20, heading, params), params


def test_deck_width_to_5_keeps_centre_and_marks_user_set() -> None:
    g, p = deck()
    new, params, ch = resize("deck", g, 0.0, p, "width_m", to_m=Fraction(5))
    assert new.area == pytest.approx(4.8 * 5.0)
    assert (new.centroid.x, new.centroid.y) == pytest.approx((10, 20))
    assert params["width_m"] == {"value": 5.0, "source": "user-set"}
    assert params["length_m"]["source"] == "default"
    assert ch == {"old": 3.6, "new": 5.0}


def test_relative_resize_adds_exactly_in_the_engine() -> None:
    g, p = deck()
    _, params, _ = resize("deck", g, 0.0, p, "length_m", by_m=Fraction("0.6096"))
    assert params["length_m"]["value"] == 5.4096


def test_fire_pit_diameter_and_pergola_height() -> None:
    p = objects.default_params("fire_pit")
    g = objects.build_geometry("fire_pit", 0, 0, 0, p)
    new, *_ = resize("fire_pit", g, 0.0, p, "diameter_m", to_m=Fraction(2))
    assert new.area == pytest.approx(0.5 * 32 * 1.0 * math.sin(2 * math.pi / 32))
    pp = objects.default_params("pergola")
    pg = objects.build_geometry("pergola", 0, 0, 0, pp)
    same, params, _ = resize("pergola", pg, 0.0, pp, "height_m", by_m=Fraction("0.5"))
    assert params["height_m"]["value"] == 2.9
    assert same.equals_exact(pg, 1e-9)


def test_refusals() -> None:
    g, p = deck()
    cases = [
        ("deck", "width_m", {"by_m": Fraction(-5)}, "not_positive"),
        ("deck", "width_m", {"to_m": Fraction(31)}, "out_of_range"),
        ("deck", "diameter_m", {"to_m": Fraction(1)}, "not_a_param"),
    ]
    for kind, name, kw, code in cases:
        with pytest.raises(EditRefused) as e:
            resize(kind, g, 0.0, p, name, **kw)
        assert e.value.code == code
    fp = objects.default_params("fence")
    fg = objects.build_geometry("fence", 0, 0, 0, fp)
    with pytest.raises(EditRefused) as e:
        resize("fence", fg, 0.0, fp, "length_m", to_m=Fraction(5))
    assert e.value.code == "not_supported"
    _, params, _ = resize("fence", fg, 0.0, fp, "height_m", to_m=Fraction("1.2"))
    assert params["height_m"]["value"] == 1.2


def test_a_hand_drawn_shape_cannot_be_resized_by_name() -> None:
    g = Polygon([(0, 0), (4, 0), (5, 3), (0, 3)])
    p = objects.default_params("deck")
    assert not is_parametric("deck", g, 0.0, p)
    with pytest.raises(EditRefused) as e:
        resize("deck", g, 0.0, p, "width_m", to_m=Fraction(5))
    assert e.value.code == "not_parametric"


def test_move_north_two_metres() -> None:
    g, _ = deck()
    m = move_by(g, "north", Fraction(2), None)
    assert (m.centroid.x, m.centroid.y) == pytest.approx((10, 22))


def test_move_toward_and_away_from_house() -> None:
    g, _ = deck()
    house = box(0, 0, 4, 20)
    toward = move_by(g, "toward_house", Fraction(1), house)
    away = move_by(g, "away_from_house", Fraction(1), house)
    assert (toward.centroid.x, away.centroid.x) == pytest.approx((9, 11))
    with pytest.raises(EditRefused):
        move_by(g, "toward_house", Fraction(1), None)


PARCEL = box(0, 0, 30, 40)
HOUSE = box(5, 0, 25, 10)


def test_yard_centre_is_the_middle_of_the_open_yard() -> None:
    p = objects.default_params("deck")
    x, y, h = anchor_point("yard_centre", kind="deck", params=p, parcel=PARCEL, roofs=HOUSE)
    assert (x, y, h) == pytest.approx((15, 25, 0), abs=0.2)


def test_against_house_sits_half_a_width_plus_the_gap_off_the_wall() -> None:
    p = objects.default_params("deck")
    x, y, h = anchor_point("against_house", kind="deck", params=p, parcel=PARCEL, roofs=HOUSE)
    assert y == pytest.approx(10 + 3.6 / 2 + 0.05, abs=1e-9)
    assert h % 180 == pytest.approx(90.0)  # long side parallel to the east-west wall
    with pytest.raises(EditRefused):
        anchor_point("against_house", kind="deck", params=p, parcel=PARCEL, roofs=None)


def test_next_to_goes_away_from_the_house() -> None:
    p = objects.default_params("fire_pit")
    ref = box(14, 20, 16, 22)
    x, y, _ = anchor_point(
        "next_to", kind="fire_pit", params=p, parcel=PARCEL, roofs=HOUSE, ref_geometry=ref
    )
    assert y > 22 and x == pytest.approx(15, abs=0.5)
