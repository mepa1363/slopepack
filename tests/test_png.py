"""PNG codec with numpy and zlib only (no Pillow): exact round trips and filter handling."""

import struct
import zlib

import numpy as np
import pytest

from slopepack import png


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _png(width: int, height: int, color: int, depth: int, rows: bytes) -> bytes:
    head = struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", head)
        + _chunk(b"IDAT", zlib.compress(rows))
        + _chunk(b"IEND", b"")
    )


@pytest.mark.parametrize("shape", [(5, 7), (5, 7, 3), (5, 7, 4)])
def test_round_trip_is_exact(shape) -> None:
    rng = np.random.default_rng(1)
    pixels = rng.integers(0, 256, shape, dtype=np.uint8)
    out = png.decode(png.encode(pixels))
    assert out.shape == shape and np.array_equal(out, pixels)


def test_every_filter_type_decodes_to_the_exact_array() -> None:
    image = np.array([[10, 20, 30], [40, 50, 60], [70, 80, 90], [15, 5, 250]], dtype=np.uint8)
    # Filter each row with a reference implementation (bpp = 1).
    rows = bytearray()
    prev = np.zeros(3, dtype=np.int64)
    for kind, row in enumerate(image.astype(np.int64), start=1):
        left = np.concatenate([[0], row[:-1]])
        up_left = np.concatenate([[0], prev[:-1]])
        if kind == 1:
            filtered = row - left
        elif kind == 2:
            filtered = row - prev
        elif kind == 3:
            filtered = row - (left + prev) // 2
        else:
            p = left + prev - up_left
            pa, pb, pc = abs(p - left), abs(p - prev), abs(p - up_left)
            pred = np.where((pa <= pb) & (pa <= pc), left, np.where(pb <= pc, prev, up_left))
            filtered = row - pred
        rows += bytes([kind]) + bytes((filtered % 256).astype(np.uint8))
        prev = row
    out = png.decode(_png(3, 4, 0, 8, bytes(rows)))
    assert np.array_equal(out, image)


def test_palette_and_16_bit_images_are_refused() -> None:
    with pytest.raises(ValueError, match="unsupported PNG"):
        png.decode(_png(1, 1, 3, 8, b"\x00\x00"))
    with pytest.raises(ValueError, match="unsupported PNG"):
        png.decode(_png(1, 1, 0, 16, b"\x00\x00\x00"))


def test_text_chunks_round_trip_with_an_em_dash() -> None:
    data = png.encode(np.zeros((2, 2), dtype=np.uint8), {"Comment": "AI impression — not to scale"})
    assert png.text_chunks(data) == {"Comment": "AI impression — not to scale"}
    assert png.text_chunks(png.encode(np.zeros((2, 2), dtype=np.uint8))) == {}


def test_a_decompression_bomb_is_refused_before_it_is_inflated() -> None:
    bomb = _png(2, 2, 0, 8, b"\x00" * 50_000_000)
    with pytest.raises(ValueError, match="unsupported PNG"):
        png.decode(bomb)


def test_a_full_size_paeth_picture_decodes_exactly_and_quickly() -> None:
    import time

    rng = np.random.default_rng(3)
    image = rng.integers(0, 256, (768, 1024, 3), dtype=np.uint8)
    rows = bytearray()
    prev = np.zeros(1024 * 3, dtype=np.int64)
    for row in image.reshape(768, -1).astype(np.int64):
        left = np.concatenate([[0, 0, 0], row[:-3]])
        corner = np.concatenate([[0, 0, 0], prev[:-3]])
        p = left + prev - corner
        pa, pb, pc = abs(p - left), abs(p - prev), abs(p - corner)
        pred = np.where((pa <= pb) & (pa <= pc), left, np.where(pb <= pc, prev, corner))
        rows += b"\x04" + bytes(((row - pred) % 256).astype(np.uint8))
        prev = row
    data = _png(1024, 768, 2, 8, bytes(rows))
    start = time.perf_counter()
    out = png.decode(data)
    assert np.array_equal(out, image)
    assert time.perf_counter() - start < 5.0
