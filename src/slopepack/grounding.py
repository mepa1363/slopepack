"""Grounding of numbers in chat edits (ADR 0025, homeowner P4).

A language model may only repeat a number the homeowner wrote, or name an engine fact. This
module parses the numbers in the user's text and decides, by value, whether a number from the
model is one of them. It never rounds, never accepts a model-made unit conversion, and treats
vague wording ("about seven or eight", "a dozen", "twenty five") as not grounded.

All arithmetic is exact (`fractions.Fraction`): 7.30 equals 7.3, and 2 1/2 feet is 0.762 m.
"""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Literal

Unit = Literal["m", "cm", "mm", "ft", "in"]
Flag = Literal["hedged", "range", "compound", "comma"]

FACTOR: dict[str, Fraction] = {
    "m": Fraction(1),
    "cm": Fraction(1, 100),
    "mm": Fraction(1, 1000),
    "ft": Fraction(3048, 10000),  # exact, by definition of the international foot
    "in": Fraction(254, 10000),  # exact
}
FACTOR_NOTE = {
    "m": "metres, no conversion",
    "cm": "0.01 m per centimetre (exact)",
    "mm": "0.001 m per millimetre (exact)",
    "ft": "0.3048 m per foot (exact)",
    "in": "0.0254 m per inch (exact)",
}
_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()
NUMBER_WORDS: dict[str, int] = {w: i for i, w in enumerate(_ONES)}
NUMBER_WORDS.update(
    {w: 10 * i for i, w in enumerate("thirty forty fifty sixty seventy eighty ninety".split(), 3)}
)
_HEDGE = re.compile(r"\b(about|around|roughly|approximately|approx|maybe|nearly|almost|some)\W*$")
_UNITS = [
    (r"square\s+(?:metres?|meters?)|sq\.?\s*m|m2|m²", "m2"),
    (r"square\s+feet|square\s+foot|sq\.?\s*ft|ft2|ft²", "ft2"),
    (r"millimet(?:re|er)s?|mm", "mm"),
    (r"centimet(?:re|er)s?|cm", "cm"),
    (r"met(?:re|er)s?|m", "m"),
    (r"feet|foot|ft|'", "ft"),
    (r"inch(?:es)?|in|\"", "in"),
]
_UNIT = re.compile(
    r"^\s*-?\s*(?:" + "|".join(f"(?P<u{i}>{p})" for i, (p, _) in enumerate(_UNITS)) + r")"
    r"(?![a-z])"
)
_NUMBER = re.compile(
    r"(?P<mixed>(?<![\d./])\d+\s+\d+/\d+(?![\d/]))"
    r"|(?P<frac>(?<![\d./])\d+/\d+(?![\d/]))"
    r"|(?P<comma>(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])|(?<![\d.,])\d+,\d+(?![\d,]))"
    r"|(?P<dec>(?<![\d.])(?:\d+(?:\.\d+)?|\.\d+))"
    r"|(?P<word>(?<![a-z])(?:"
    + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
    + r")(?![a-z]))"
)


@dataclass(frozen=True)
class Mention:
    """One number in the user's text."""

    value: Fraction
    unit: str | None  # m, cm, mm, ft, in, m2, ft2 or None
    text: str  # the number and its unit, as written
    start: int
    end: int
    flag: Flag | None = None


class GroundingError(Exception):
    """A number from the model cannot be grounded. ``code`` is a refusal code."""

    def __init__(self, code: str, message: str, quote: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.quote = quote


@dataclass(frozen=True)
class Grounded:
    metres: Fraction  # always positive; the sign of a delta belongs to the operation
    text: str  # what the user wrote, or the fact name
    note: str  # how it was converted
    source: Literal["text", "fact"]
    converted: bool  # True when the unit was not metres


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    for a, b in (("×", " x "), ("’", "'"), ("′", "'"), ("“", '"'), ("”", '"'), ("″", '"')):
        text = text.replace(a, b)
    return text


def _value(match: re.Match[str]) -> Fraction | None:
    kind = match.lastgroup
    s = match.group(kind)  # type: ignore[arg-type]
    if kind == "mixed":
        whole, frac = s.split(None, 1)
        n, d = frac.split("/")
        return Fraction(int(whole)) + Fraction(int(n), int(d)) if int(d) else None
    if kind == "frac":
        n, d = s.split("/")
        return Fraction(int(n), int(d)) if int(d) else None
    if kind == "comma":
        return Fraction(s.replace(",", ""))
    if kind == "word":
        return Fraction(NUMBER_WORDS[s])
    return Fraction(Decimal(s))


def parse_mentions(text: str) -> list[Mention]:
    """Every number in ``text``, in order, with its unit and an honesty flag."""
    t = _normalise(text)
    found: list[Mention] = []
    for m in _NUMBER.finditer(t):
        value = _value(m)
        if value is None:
            continue
        unit = None
        end = m.end()
        u = _UNIT.match(t[end:])
        if u:
            unit = _UNITS[int(u.lastgroup[1:])][1]  # type: ignore[index]
            end += u.end()
        flag: Flag | None = "comma" if m.lastgroup == "comma" else None
        if _HEDGE.search(t[max(0, m.start() - 16) : m.start()]) or re.match(r"-?ish\b", t[end:]):
            flag = flag or "hedged"
        found.append(Mention(value, unit, t[m.start() : end].strip(), m.start(), end, flag))
    return _link(t, found)


def _flagged(m: Mention, flag: Flag) -> Mention:
    return Mention(m.value, m.unit, m.text, m.start, m.end, m.flag or flag)


def _link(t: str, found: list[Mention]) -> list[Mention]:
    out = list(found)
    for i in range(len(out) - 1):
        a, b = out[i], out[i + 1]
        gap = t[a.end : b.start].strip(" ,")
        if gap in {"or", "to", "-", "–", "and a", "or maybe"}:
            out[i], out[i + 1] = _flagged(out[i], "range"), _flagged(out[i + 1], "range")
        elif a.unit == "ft" and b.unit == "in" and gap in {"", "and"}:
            out[i], out[i + 1] = _flagged(a, "compound"), _flagged(b, "compound")
        elif gap in {"", "-"} and a.start < b.start and _is_word(t, a) and _is_word(t, b):
            out[i], out[i + 1] = _flagged(a, "compound"), _flagged(b, "compound")
        elif gap in {"by", "x"} and a.unit is None and b.unit in {"m", "cm", "mm", "ft", "in"}:
            out[i] = Mention(a.value, b.unit, a.text + " " + b.unit, a.start, a.end, a.flag)
    return out


def _is_word(t: str, m: Mention) -> bool:
    return t[m.start : m.end].strip()[:1].isalpha()


def to_fraction(x: float) -> Fraction:
    """A float as the exact decimal it prints as (7.3 is 73/10)."""
    return Fraction(Decimal(repr(float(x))))


def ground_text(value: float, unit: str, mentions: list[Mention]) -> Grounded:
    """The model said ``value`` ``unit``. It is grounded only if the homeowner wrote that value
    with that same unit. The engine, not the model, converts it to metres."""
    v = abs(to_fraction(value))
    candidates = [m for m in mentions if m.value == v]
    if not candidates:
        raise GroundingError(
            "ungrounded_number",
            f"{value:g} is not in your message, so I cannot use it",
            None,
        )
    clean = [m for m in candidates if m.flag is None]
    if not clean:
        flag = candidates[0].flag
        if flag == "compound":
            raise GroundingError(
                "compound_unit",
                f"'{candidates[0].text}' mixes two numbers or units; give one number and one unit",
                candidates[0].text,
            )
        raise GroundingError(
            "ungrounded_number",
            f"'{candidates[0].text}' is not an exact number ({flag}), so I cannot use it",
            candidates[0].text,
        )
    withunit = [m for m in clean if m.unit == unit]
    if withunit:
        m = withunit[0]
    else:
        m = clean[0]
        if m.unit is None:
            raise GroundingError(
                "unit_missing",
                f"'{m.text}' has no unit: say metres or feet",
                m.text,
            )
        raise GroundingError(
            "unit_mismatch",
            f"you wrote '{m.text}', not {value:g} {unit}; I do not convert units myself",
            m.text,
        )
    if unit not in FACTOR:
        raise GroundingError("unit_mismatch", f"'{m.text}' is not a length", m.text)
    return Grounded(abs(v) * FACTOR[unit], m.text, FACTOR_NOTE[unit], "text", unit != "m")


def ground_fact(value: float, name: str, sent: dict, engine: dict) -> Grounded:
    """The model named an engine fact. The sent (rounded) value must match; the engine's own
    unrounded value is what is used."""
    shown = sent.get(name)
    exact = engine.get(name)
    if shown is None or exact is None or abs(to_fraction(value)) != to_fraction(shown):
        raise GroundingError("ungrounded_number", f"{value:g} is not a fact I gave ({name})", None)
    return Grounded(to_fraction(exact), name, "engine fact, unrounded", "fact", False)
