"""Grounding of chat numbers (ADR 0025): exact answers, no network."""

from fractions import Fraction

import pytest

from slopepack.grounding import (
    GroundingError,
    ground_fact,
    ground_text,
    parse_mentions,
    to_fraction,
)


def g(text: str, value: float, unit: str = "m") -> Fraction:
    return ground_text(value, unit, parse_mentions(text)).metres


def refused(text: str, value: float, unit: str = "m") -> str:
    with pytest.raises(GroundingError) as err:
        ground_text(value, unit, parse_mentions(text))
    return err.value.code


def test_digits_match_by_value() -> None:
    assert g("make it 7.30 m wide", 7.3) == Fraction(73, 10)


def test_number_words_and_tens() -> None:
    assert g("seven metres", 7) == 7
    assert g("forty feet", 40, "ft") == Fraction(12192, 1000)
    assert g("a deck twenty feet long", 20, "ft") == Fraction(6096, 1000)


def test_feet_and_inches_use_the_exact_factors() -> None:
    assert g("2 feet wider", 2, "ft") == Fraction(6096, 10000)
    assert g("6 inches", 6, "in") == Fraction(1524, 10000)
    assert g("2 1/2 feet", 2.5, "ft") == Fraction(762, 1000)
    assert g("1/2 m", 0.5) == Fraction(1, 2)


def test_a_model_made_conversion_is_refused() -> None:
    assert refused("16 ft", 4.8768) == "ungrounded_number"
    assert refused("16 ft", 16, "m") == "unit_mismatch"


def test_vague_wording_is_not_a_number() -> None:
    assert parse_mentions("a dozen chairs") == []
    assert refused("about seven or eight metres", 7) == "ungrounded_number"
    assert refused("roughly 7 m", 7) == "ungrounded_number"
    assert refused("twenty five feet", 25, "ft") == "ungrounded_number"  # no 25 was written
    assert refused("twenty five feet", 20, "ft") == "compound_unit"


def test_feet_and_inches_together_are_refused() -> None:
    assert refused("6'4\"", 6, "ft") == "compound_unit"
    assert refused("6 ft 4 in", 4, "in") == "compound_unit"


def test_a_number_with_no_unit_is_refused() -> None:
    assert refused("make it 5", 5) == "unit_missing"


def test_by_applies_the_unit_to_both_numbers() -> None:
    assert g("5 by 4 m", 5) == 5
    assert g("5x4m", 4) == 4
    assert g("5 by 4 m", 4) == 4


def test_a_thousands_comma_is_not_a_number() -> None:
    assert refused("1,200 mm", 1200, "mm") == "ungrounded_number"


def test_the_adr_example_a_number_in_neither_text_nor_table_is_refused() -> None:
    assert refused("a deck please", 7.3) == "ungrounded_number"


def test_a_sign_is_the_operations_not_the_numbers() -> None:
    assert g("2 m smaller", -2) == 2


def test_fact_uses_the_engine_value_not_the_rounded_one() -> None:
    got = ground_fact(
        9.1,
        "house_width_m",
        {"house_width_m": 9.1},
        {"house_width_m": 9.137},
        "as wide as the house",
    )
    assert got.metres == to_fraction(9.137)
    for sent, engine in (({"house_width_m": 9.2}, {"house_width_m": 9.137}), ({}, {})):
        with pytest.raises(GroundingError) as err:
            ground_fact(9.1, "house_width_m", sent, engine, "as wide as the house")
        assert err.value.code == "ungrounded_number"
    with pytest.raises(GroundingError):
        ground_fact(
            9.1,
            "house_width_m",
            {"house_width_m": None},
            {"house_width_m": None},
            "as wide as the house",
        )


def test_vulgar_fractions_are_read_as_fractions() -> None:
    assert g("3¼ ft wide", 3.25, "ft") == Fraction(3250, 1) * Fraction(3048, 10000) / 1000
    assert refused("3¼ ft wide", 4, "ft") == "ungrounded_number"
    assert g("2½ m", 2.5) == Fraction(5, 2)
    assert refused("1⅓ m", 3) == "ungrounded_number"


def test_partial_and_hedged_numbers_are_refused() -> None:
    assert refused("6 ft 4 wide", 6, "ft") == "compound_unit"
    assert refused("1 m 20 cm", 1) == "compound_unit"
    assert refused("between 3 and 4 m", 4) == "ungrounded_number"
    for text in ("3 m or even 4 m", "~3 m", "3 m or so", "3 m give or take", "up to 3 m"):
        assert refused(text, 3) == "ungrounded_number", text
    assert refused("about 3 by 4 m", 4) == "ungrounded_number"
    assert refused("about 3 by 4 m", 3) == "ungrounded_number"


def test_a_fact_must_be_pointed_at_by_the_message() -> None:
    sent, engine = {"lot_width_m": 30.0}, {"lot_width_m": 30.04}
    assert ground_fact(30.0, "lot_width_m", sent, engine, "as wide as the lot").metres == (
        to_fraction(30.04)
    )
    with pytest.raises(GroundingError):
        ground_fact(30.0, "lot_width_m", sent, engine, "add a deck")
