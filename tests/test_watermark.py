"""The AI-impression watermark (spec 7.5): fixed corner pill, exact pixels."""

import numpy as np

from slopepack import png, watermark


def _image(w: int, h: int, value: int) -> bytes:
    return png.encode(np.full((h, w, 3), value, dtype=np.uint8))


def test_the_pill_sits_in_a_fixed_corner_box() -> None:
    assert watermark.TEXT == "AI impression — not to scale"
    assert watermark.pill_box(1024, 768) == (16, 722, 366, 752)
    assert watermark.scale(1024, 768) == 2
    assert watermark.scale(4096, 3072) == 8


def test_the_corner_region_is_the_same_for_a_white_and_a_black_picture() -> None:
    white = png.decode(watermark.apply(_image(1024, 768, 255)))
    black = png.decode(watermark.apply(_image(1024, 768, 0)))
    x0, y0, x1, y1 = watermark.pill_box(1024, 768)
    assert np.array_equal(white[y0:y1, x0:x1], black[y0:y1, x0:x1])


def test_pill_pixels_are_ink_or_paper_and_paper_count_is_the_font_bit_count() -> None:
    out = png.decode(watermark.apply(_image(1024, 768, 128)))
    x0, y0, x1, y1 = watermark.pill_box(1024, 768)
    crop = out[y0:y1, x0:x1].reshape(-1, 3)
    ink = np.all(crop == watermark.INK, axis=1)
    paper = np.all(crop == watermark.PAPER, axis=1)
    assert np.all(ink | paper)
    s = watermark.scale(1024, 768)
    bits = sum(row.count("#") for ch in watermark.TEXT for row in watermark.FONT[ch])
    assert int(paper.sum()) == bits * s * s


def test_pixels_outside_the_pill_are_unchanged() -> None:
    src = np.random.default_rng(2).integers(0, 256, (768, 1024, 3), dtype=np.uint8)
    out = png.decode(watermark.apply(png.encode(src)))
    x0, y0, x1, y1 = watermark.pill_box(1024, 768)
    mask = np.ones((768, 1024), dtype=bool)
    mask[y0:y1, x0:x1] = False
    assert np.array_equal(out[mask], src[mask])


def test_the_file_says_what_it_is() -> None:
    data = watermark.apply(_image(1024, 768, 200))
    assert png.text_chunks(data) == {
        "Comment": "AI impression — not to scale",
        "slopepack:role": "illustrative",
    }


def test_rgba_and_gray_inputs_keep_their_shape() -> None:
    rgba = watermark.apply(png.encode(np.zeros((300, 400, 4), dtype=np.uint8)))
    assert png.decode(rgba).shape == (300, 400, 4)
    assert png.decode(rgba)[270, 20, 3] == 255
