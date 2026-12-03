"""Camera intrinsics from a JPEG's size and EXIF, with no image library (ADR 0026).

Only JPEG is read. The pixel size comes from the start-of-frame segment. The focal length in
pixels comes from the 35 mm equivalent when it is present, else from the focal length and the
focal-plane resolution, else it is unknown (None). A photo is never given a guessed focal length.
"""

import math
import re
import struct
from dataclasses import dataclass

_SOF = {0xC0, 0xC1, 0xC2}
_DIAGONAL_35MM = math.hypot(36.0, 24.0)
_ULTRA_WIDE_35MM = 20.0
_ULTRA_WIDE_NAME = re.compile(r"ultra ?wide", re.IGNORECASE)
_UNIT_MM = {2: 25.4, 3: 10.0, 4: 1.0, 5: 0.001}  # ResolutionUnit: inch, cm, mm, micrometre
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 13: 4}


@dataclass(frozen=True)
class Intrinsics:
    width_px: int
    height_px: int
    focal_px: float | None
    focal_35mm: float | None
    lens_model: str | None
    orientation: int
    ultra_wide: bool


class _Tiff:
    """A bounds-checked reader of one TIFF block; every overrun is a ValueError."""

    def __init__(self, data: bytes) -> None:
        if data[:2] == b"II":
            self.e = "<"
        elif data[:2] == b"MM":
            self.e = ">"
        else:
            raise ValueError("EXIF has no TIFF byte order mark")
        self.data = data
        if self.unpack("H", 2)[0] != 42:
            raise ValueError("EXIF TIFF header is not valid")

    def unpack(self, fmt: str, at: int) -> tuple:
        size = struct.calcsize(fmt)
        if at < 0 or at + size > len(self.data):
            raise ValueError("EXIF data is truncated")
        return struct.unpack_from(self.e + fmt, self.data, at)

    def ifd(self, at: int) -> dict[int, tuple[int, int, int]]:
        """tag -> (type, count, offset of the value bytes)."""
        (count,) = self.unpack("H", at)
        out = {}
        for k in range(count):
            entry = at + 2 + 12 * k
            tag, typ, n = self.unpack("HHI", entry)
            size = _TYPE_SIZE.get(typ, 0) * n
            out[tag] = (typ, n, entry + 8 if size <= 4 else self.unpack("I", entry + 8)[0])
        return out

    def numbers(self, entry: tuple[int, int, int]) -> list[float]:
        typ, n, at = entry
        if typ == 3:
            return [float(v) for v in self.unpack(f"{n}H", at)]
        if typ in (4, 13):  # LONG, or IFD (a LONG that is an offset)
            return [float(v) for v in self.unpack(f"{n}I", at)]
        if typ == 5:
            raw = self.unpack(f"{2 * n}I", at)
            return [raw[k] / raw[k + 1] if raw[k + 1] else math.nan for k in range(0, 2 * n, 2)]
        raise ValueError("EXIF tag has an unexpected type")

    def text(self, entry: tuple[int, int, int]) -> str:
        typ, n, at = entry
        if typ != 2 or at < 0 or at + n > len(self.data):
            raise ValueError("EXIF text is not valid or is truncated")
        return self.data[at : at + n].split(b"\0")[0].decode("latin-1").strip()


def _first(tiff: _Tiff, ifd: dict, tag: int) -> float | None:
    if tag not in ifd:
        return None
    values = tiff.numbers(ifd[tag])
    return values[0] if values and math.isfinite(values[0]) else None


def _segments(data: bytes):
    """(marker, payload) of each JPEG segment up to the start of the scan."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG: only JPEG photos are supported")
    at = 2
    while True:
        if at + 4 > len(data):
            raise ValueError("JPEG is truncated before its frame header")
        if data[at] != 0xFF:
            raise ValueError("JPEG segment marker expected")
        marker = data[at + 1]
        if marker == 0xFF:  # fill byte
            at += 1
            continue
        (length,) = struct.unpack_from(">H", data, at + 2)
        if length < 2 or at + 2 + length > len(data):
            raise ValueError("JPEG is truncated inside a segment")
        yield marker, data[at + 4 : at + 2 + length]
        if marker == 0xDA:
            return
        at += 2 + length


def read_jpeg_intrinsics(data: bytes) -> Intrinsics:
    """Size, orientation and focal length of a JPEG. ValueError for non-JPEG or truncated data."""
    size: tuple[int, int] | None = None
    exif: bytes | None = None
    for marker, payload in _segments(data):
        if marker == 0xE1 and payload.startswith(b"Exif\0\0") and exif is None:
            exif = payload[6:]
        elif marker in _SOF:
            if len(payload) < 6:
                raise ValueError("JPEG frame header is truncated")
            height, width = struct.unpack_from(">HH", payload, 1)
            size = (width, height)
            break
    if size is None:
        raise ValueError("JPEG has no frame header")
    width, height = size
    if width <= 0 or height <= 0:
        raise ValueError("JPEG frame size is zero")
    frame = size
    orientation, focal_mm, f35, lens, plane = 1, None, None, None, None
    pixel_x = pixel_y = None
    if exif is not None:
        tiff = _Tiff(exif)
        (first,) = tiff.unpack("I", 4)
        ifd0 = tiff.ifd(first)
        orientation = int(_first(tiff, ifd0, 0x0112) or 1)
        if 0x8769 in ifd0:
            sub = tiff.ifd(int(_first(tiff, ifd0, 0x8769) or 0))
            focal_mm = _first(tiff, sub, 0x920A)
            f35 = _first(tiff, sub, 0xA405)
            pixel_x, pixel_y = _first(tiff, sub, 0xA002), _first(tiff, sub, 0xA003)
            lens = tiff.text(sub[0xA434]) if 0xA434 in sub else None
            res, unit = _first(tiff, sub, 0xA20E), _first(tiff, sub, 0xA210)
            if res and unit in _UNIT_MM:
                plane = res / _UNIT_MM[int(unit)]  # pixels per mm on the sensor
    if 5 <= orientation <= 8:
        width, height = height, width
    focal_px: float | None = None
    if f35:
        focal_px = f35 * math.hypot(width, height) / _DIAGONAL_35MM
    elif focal_mm and plane:
        focal_px = focal_mm * plane
    if focal_px is not None and pixel_x and pixel_y and (pixel_x, pixel_y) != frame:
        # The photo was resized or cropped after the EXIF was written. A resize with the same
        # aspect ratio scales the focal length in pixels; anything else leaves it unknown.
        if abs(pixel_x / pixel_y - frame[0] / frame[1]) > 0.01 * frame[0] / frame[1]:
            focal_px = None
        elif not f35:  # the 35 mm equivalent already follows the frame's own diagonal
            focal_px *= frame[0] / pixel_x
    return Intrinsics(
        width_px=width,
        height_px=height,
        focal_px=focal_px,
        focal_35mm=f35 or None,
        lens_model=lens or None,
        orientation=orientation,
        ultra_wide=bool(
            (f35 and f35 < _ULTRA_WIDE_35MM) or (lens and _ULTRA_WIDE_NAME.search(lens))
        ),
    )
