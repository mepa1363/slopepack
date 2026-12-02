"""M2-10: tokens.css matches UI guide §2 and every text pair passes WCAG 4.5:1."""

import re
from pathlib import Path

import pytest

TOKENS = Path(__file__).resolve().parents[2] / "viewer" / "src" / "yard" / "hud" / "tokens.css"

# (text token, background token): the pairs the UI guide §2.1 measures, plus the badge pairs.
PAIRS = [
    ("ink", "card"),
    ("ink", "page"),
    ("ink-muted", "card"),
    ("ink-muted", "page"),
    ("card", "pine"),
    ("ink", "gold"),
    ("ink", "lake-light"),
    ("ink", "gold-light"),
    ("card", "pass"),
    ("card", "warn"),
    ("card", "unknown"),
    ("card", "fail"),
    ("ink", "sky"),
    ("lake", "card"),
]
GUIDE = {  # hex values from UI guide §2.1; the test fails if tokens.css drifts from them
    "ink": "#23352B",
    "ink-muted": "#4B5D52",
    "page": "#E9EFE6",
    "card": "#F8FAF4",
    "sky": "#D5E8E6",
    "rule": "#C9D3C6",
    "gold": "#E3A13A",
    "gold-light": "#F7E3BC",
    "gold-deep": "#B86E00",
    "pine": "#2F5D45",
    "lake": "#346F9E",
    "lake-light": "#D3E4F1",
    "pass": "#2F7A4A",
    "warn": "#9A5B0E",
    "fail": "#A9412C",
    "unknown": "#586770",
}


def _tokens() -> dict[str, str]:
    return {
        k: v.upper()
        for k, v in re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", TOKENS.read_text())
    }


def _luminance(hex_colour: str) -> float:
    rgb = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_ratio_matches_known_values() -> None:
    assert ratio("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert ratio("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)  # just under 4.5


def test_tokens_match_the_guide() -> None:
    tokens = _tokens()
    assert {k: tokens.get(k) for k in GUIDE} == {k: v.upper() for k, v in GUIDE.items()}


@pytest.mark.parametrize(("fg", "bg"), PAIRS)
def test_every_text_pair_passes_wcag_aa(fg: str, bg: str) -> None:
    tokens = _tokens()
    assert ratio(tokens[fg], tokens[bg]) >= 4.5, (fg, bg, ratio(tokens[fg], tokens[bg]))
