"""The watermark on every AI impression (spec 7.5): a fixed pill in the bottom-left corner.

The text is drawn from a 5 by 7 bitmap font into the pixels, so the mark is part of the picture
and a pixel test can find it at a known place.
"""

import numpy as np

from slopepack import png

TEXT = "AI impression — not to scale"
ROLE = "illustrative"
INK = (0x23, 0x35, 0x2B)
PAPER = (0xF8, 0xFA, 0xF4)
MARGIN_PX = 16
_ADVANCE = 6  # glyph columns plus one blank column, in font pixels
_BLANK = (".....",) * 7


def _rows(*lines: str) -> tuple[str, ...]:
    return lines


FONT: dict[str, tuple[str, ...]] = {
    " ": _BLANK,
    "A": _rows("..#..", ".#.#.", "#...#", "#####", "#...#", "#...#", "....."),
    "I": _rows("#####", "..#..", "..#..", "..#..", "..#..", "#####", "....."),
    "i": _rows("..#..", ".....", ".##..", "..#..", "..#..", ".###.", "....."),
    "m": _rows(".....", ".....", "##.#.", "#.#.#", "#.#.#", "#...#", "....."),
    "p": _rows(".....", ".....", "####.", "#...#", "#...#", "####.", "#...."),
    "r": _rows(".....", ".....", "#.##.", "##..#", "#....", "#....", "....."),
    "e": _rows(".....", ".....", ".###.", "#...#", "####.", ".###.", "....."),
    "s": _rows(".....", ".....", ".####", "#....", "....#", "####.", "....."),
    "o": _rows(".....", ".....", ".###.", "#...#", "#...#", ".###.", "....."),
    "n": _rows(".....", ".....", "####.", "#...#", "#...#", "#...#", "....."),
    "t": _rows(".....", "..#..", "#####", "..#..", "..#..", "...##", "....."),
    "c": _rows(".....", ".....", ".###.", "#....", "#....", ".###.", "....."),
    "a": _rows(".....", ".....", ".###.", "....#", ".####", "#####", "....."),
    "l": _rows(".##..", "..#..", "..#..", "..#..", "..#..", ".###.", "....."),
    "—": _rows(".....", ".....", ".....", "#####", ".....", ".....", "....."),
}


def scale(width: int, height: int) -> int:
    return max(2, round(max(width, height) / 512))


def pill_box(width: int, height: int) -> tuple[int, int, int, int]:
    """(x0, y0, x1, y1) in pixels, x1 and y1 exclusive."""
    s = scale(width, height)
    text_w = len(TEXT) * _ADVANCE * s - s
    x0, y1 = MARGIN_PX, height - MARGIN_PX
    return x0, y1 - (7 * s + 8 * s), x0 + text_w + 8 * s, y1


def apply(data: bytes) -> bytes:
    """Draw the pill into a PNG and tag the file with its text and role."""
    pixels = png.decode(data).copy()
    if pixels.ndim == 2:
        pixels = np.stack([pixels] * 3, axis=2)
    elif pixels.shape[2] == 2:  # gray with alpha
        gray, alpha = pixels[..., 0], pixels[..., 1]
        pixels = np.stack([gray, gray, gray, alpha], axis=2)
    height, width = pixels.shape[:2]
    x0, y0, x1, y1 = pill_box(width, height)
    if x1 > width or y0 < 0:
        raise ValueError("picture is too small for the watermark")
    s = scale(width, height)
    ink = (*INK, 255)[: pixels.shape[2]]
    paper = (*PAPER, 255)[: pixels.shape[2]]
    pixels[y0:y1, x0:x1] = ink
    for k, ch in enumerate(TEXT):
        gx = x0 + 4 * s + k * _ADVANCE * s
        for r, line in enumerate(FONT[ch]):
            for c, bit in enumerate(line):
                if bit == "#":
                    y, x = y0 + 4 * s + r * s, gx + c * s
                    pixels[y : y + s, x : x + s] = paper
    return png.encode(pixels, {"Comment": TEXT, "slopepack:role": ROLE})
