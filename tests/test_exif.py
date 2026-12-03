"""EXIF intrinsics from JPEG bytes, no Pillow (ADR 0026)."""

import math
import struct

import pytest

from slopepack.exif import Intrinsics, read_jpeg_intrinsics

LONG = math.hypot(4032, 3024) / math.hypot(36, 24)


def build_jpeg(
    big_endian: bool = False,
    *,
    w: int = 4032,
    h: int = 3024,
    f35: int | None = None,
    focal: tuple[int, int] | None = None,
    plane_res: tuple[int, int] | None = None,
    unit: int = 3,
    lens: str | None = None,
    orientation: int | None = None,
    exif: bool = True,
    sof: int = 0xC0,
    truncate: int | None = None,
    pixel: tuple[int, int] | None = None,
    ifd_type: int = 4,
    raw_tiff: bytes | None = None,
) -> bytes:
    """A JPEG with a hand-built EXIF block (a SOF segment and no image data)."""
    e = ">" if big_endian else "<"

    def entry(tag: int, typ: int, count: int, value: bytes) -> bytes:
        return struct.pack(e + "HHI", tag, typ, count) + value

    def short(v: int) -> bytes:
        return struct.pack(e + "H", v) + b"\0\0"

    # (tag, type, count, inline 4 bytes, or out-of-line data)
    entries: list[tuple[int, int, int, bytes, bool]] = []
    if focal:
        entries.append((0x920A, 5, 1, struct.pack(e + "II", *focal), True))
    if f35 is not None:
        entries.append((0xA405, 3, 1, short(f35), False))
    if lens is not None:
        data = lens.encode() + b"\0"
        entries.append((0xA434, 2, len(data), data, True))
    if plane_res:
        entries.append((0xA20E, 5, 1, struct.pack(e + "II", *plane_res), True))
        entries.append((0xA210, 3, 1, short(unit), False))
    if pixel:
        entries.append((0xA002, 4, 1, struct.pack(e + "I", pixel[0]), False))
        entries.append((0xA003, 3, 1, short(pixel[1]), False))
    entries.sort()
    ifd0_count = 2 if orientation is not None else 1
    exif_ifd_at = 8 + 2 + 12 * ifd0_count + 4
    pool_at = exif_ifd_at + 2 + 12 * len(entries) + 4
    pool = b""
    rendered = []
    for tag, typ, count, value, out_of_line in entries:
        if out_of_line:
            rendered.append(entry(tag, typ, count, struct.pack(e + "I", pool_at + len(pool))))
            pool += value + (b"\0" if len(value) % 2 else b"")
        else:
            rendered.append(entry(tag, typ, count, value))
    ifd0 = [entry(0x0112, 3, 1, short(orientation))] if orientation is not None else []
    ifd0.append(entry(0x8769, ifd_type, 1, struct.pack(e + "I", exif_ifd_at)))
    tiff = (b"MM\0*" if big_endian else b"II*\0") + struct.pack(e + "I", 8)
    tiff += struct.pack(e + "H", ifd0_count) + b"".join(ifd0) + struct.pack(e + "I", 0)
    tiff += struct.pack(e + "H", len(rendered)) + b"".join(rendered) + struct.pack(e + "I", 0)
    tiff += pool
    app1 = b"Exif\0\0" + (raw_tiff if raw_tiff is not None else tiff)
    out = b"\xff\xd8"
    if exif:
        out += b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
    out += b"\xff" + bytes([sof]) + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    out += b"\xff\xd9"
    return out[:truncate] if truncate is not None else out


@pytest.mark.parametrize("big_endian", [False, True])
def test_focal_from_the_35mm_equivalent(big_endian) -> None:
    got = read_jpeg_intrinsics(build_jpeg(big_endian, f35=26, lens="main camera"))
    assert isinstance(got, Intrinsics)
    assert (got.width_px, got.height_px, got.orientation) == (4032, 3024, 1)
    assert got.focal_35mm == 26 and got.lens_model == "main camera" and not got.ultra_wide
    assert got.focal_px == pytest.approx(26 * LONG, abs=1e-9)
    assert got.focal_px == pytest.approx(3028.66, abs=0.01)


@pytest.mark.parametrize("big_endian", [False, True])
def test_a_13_mm_equivalent_is_ultra_wide(big_endian) -> None:
    got = read_jpeg_intrinsics(build_jpeg(big_endian, f35=13))
    assert got.ultra_wide and got.focal_px == pytest.approx(13 * LONG, abs=1e-9)


def test_an_ultra_wide_lens_name_is_ultra_wide_even_with_a_normal_equivalent() -> None:
    assert read_jpeg_intrinsics(build_jpeg(f35=26, lens="iPhone Ultra Wide back")).ultra_wide
    assert read_jpeg_intrinsics(build_jpeg(f35=26, lens="UltraWide")).ultra_wide


def test_no_exif_gives_no_focal_length() -> None:
    got = read_jpeg_intrinsics(build_jpeg(exif=False))
    assert (got.width_px, got.height_px, got.focal_px, got.focal_35mm) == (4032, 3024, None, None)
    assert got.orientation == 1 and got.lens_model is None and not got.ultra_wide


def test_exif_without_any_focal_tag_gives_no_focal_length() -> None:
    assert read_jpeg_intrinsics(build_jpeg(orientation=1)).focal_px is None


@pytest.mark.parametrize("big_endian", [False, True])
def test_focal_from_the_focal_plane_resolution(big_endian) -> None:
    # 4.25 mm lens, 5.6 mm wide sensor over 4032 px: 7200 px/cm = 720 px/mm; 4.25 * 720 = 3060.
    got = read_jpeg_intrinsics(
        build_jpeg(big_endian, focal=(425, 100), plane_res=(7200, 1), unit=3)
    )
    assert got.focal_35mm is None and got.focal_px == pytest.approx(3060.0, abs=1e-9)


def test_35mm_equivalent_wins_over_the_focal_plane_fallback() -> None:
    got = read_jpeg_intrinsics(build_jpeg(f35=26, focal=(425, 100), plane_res=(7200, 1)))
    assert got.focal_px == pytest.approx(26 * LONG, abs=1e-9)


@pytest.mark.parametrize("orientation", [5, 6, 7, 8])
def test_orientations_5_to_8_swap_width_and_height(orientation) -> None:
    got = read_jpeg_intrinsics(build_jpeg(orientation=orientation, f35=26))
    assert (got.width_px, got.height_px, got.orientation) == (3024, 4032, orientation)
    assert got.focal_px == pytest.approx(26 * LONG, abs=1e-9)


@pytest.mark.parametrize("orientation", [1, 2, 3, 4])
def test_orientations_1_to_4_keep_width_and_height(orientation) -> None:
    got = read_jpeg_intrinsics(build_jpeg(orientation=orientation))
    assert (got.width_px, got.height_px) == (4032, 3024)


def test_progressive_jpeg_size_is_read() -> None:
    assert read_jpeg_intrinsics(build_jpeg(sof=0xC2, w=800, h=600)).width_px == 800


@pytest.mark.parametrize(
    "data",
    [
        b"\x89PNG\r\n\x1a\n" + b"\0" * 64,
        b"",
        b"\xff\xd8",
        build_jpeg(f35=26, truncate=30),
        build_jpeg(f35=26)[:-12],
        build_jpeg(exif=False)[:6],
    ],
)
def test_non_jpeg_or_truncated_data_is_refused(data) -> None:
    with pytest.raises(ValueError):
        read_jpeg_intrinsics(data)


def test_an_exif_ifd_pointer_of_type_ifd_is_read_like_a_long() -> None:
    got = read_jpeg_intrinsics(build_jpeg(f35=26, ifd_type=13))
    assert got.focal_px == pytest.approx(26 * LONG, abs=1e-9)


def test_a_zero_frame_size_is_refused() -> None:
    for w, h in [(0, 3024), (4032, 0)]:
        with pytest.raises(ValueError):
            read_jpeg_intrinsics(build_jpeg(w=w, h=h, f35=26))


def test_a_downscaled_photo_scales_a_focal_plane_focal_length() -> None:
    # Full size 4032 x 3024 gives 3060 px; the frame is half that, with the same aspect ratio.
    got = read_jpeg_intrinsics(
        build_jpeg(w=2016, h=1512, focal=(425, 100), plane_res=(7200, 1), pixel=(4032, 3024))
    )
    assert got.focal_px == pytest.approx(1530.0, abs=1e-9)


def test_a_downscaled_photo_keeps_a_35mm_equivalent_focal_length() -> None:
    got = read_jpeg_intrinsics(build_jpeg(w=2016, h=1512, f35=26, pixel=(4032, 3024)))
    assert got.focal_px == pytest.approx(26 * math.hypot(2016, 1512) / math.hypot(36, 24), abs=1e-9)


@pytest.mark.parametrize("kw", [{"f35": 26}, {"focal": (425, 100), "plane_res": (7200, 1)}])
def test_a_cropped_photo_has_no_focal_length(kw) -> None:
    # The frame is 4:3 but the EXIF pixel size is 16:9: the crop is unknown, so the focal is too.
    got = read_jpeg_intrinsics(build_jpeg(w=4032, h=3024, pixel=(4032, 2268), **kw))
    assert got.focal_px is None and got.focal_35mm == kw.get("f35")


def _tiff(ifd0_at: int = 8, entries: list[bytes] | None = None, tail: bytes = b"") -> bytes:
    body = entries or []
    return (
        b"II*\0" + struct.pack("<I", ifd0_at) + struct.pack("<H", len(body)) + b"".join(body) + tail
    )


def _entry(tag: int, typ: int, count: int, value: int) -> bytes:
    return struct.pack("<HHII", tag, typ, count, value)


@pytest.mark.parametrize(
    "tiff",
    [
        _tiff(ifd0_at=0x7FFFFFF0),  # IFD0 offset past the end
        _tiff(entries=[_entry(0x0112, 3, 0xFFFFFFFF, 8)]),  # a huge count
        _tiff(entries=[_entry(0x8769, 4, 1, 8)]),  # the Exif IFD is IFD0 itself
        _tiff(entries=[_entry(0x8769, 4, 1, 0xFFFFFFFF)]),  # the Exif IFD is far past the end
        _tiff(entries=[_entry(0xA405, 5, 0x20000000, 8), _entry(0x8769, 4, 1, 8)]),
        b"II*\0",  # no IFD offset
        b"XX*\0" + bytes(8),  # no byte order mark
    ],
)
def test_hostile_exif_is_refused_or_read_safely(tiff) -> None:
    try:
        got = read_jpeg_intrinsics(build_jpeg(raw_tiff=tiff))
    except ValueError:
        return
    assert isinstance(got, Intrinsics) and (got.width_px, got.height_px) == (4032, 3024)
