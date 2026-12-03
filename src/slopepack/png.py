"""A small PNG codec on numpy and zlib (no Pillow): 8-bit gray, gray+alpha, RGB and RGBA."""

import struct
import zlib

import numpy as np

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _text_chunk(key: str, value: str) -> bytes:
    body = key.encode("latin-1") + b"\0\0\0\0\0" + value.encode("utf-8")  # iTXt, uncompressed
    return _chunk(b"iTXt", body)


def encode(pixels: np.ndarray, text: dict[str, str] | None = None) -> bytes:
    """Encode uint8 pixels of shape (H, W), (H, W, 3) or (H, W, 4) with filter 0."""
    if pixels.dtype != np.uint8 or pixels.ndim not in (2, 3):
        raise ValueError("expected a uint8 array of shape (H, W) or (H, W, C)")
    height, width = pixels.shape[:2]
    channels = 1 if pixels.ndim == 2 else pixels.shape[2]
    color = {1: 0, 3: 2, 4: 6}.get(channels)
    if color is None or min(height, width) < 1:
        raise ValueError("expected 1, 3 or 4 channels")
    rows = np.ascontiguousarray(pixels).reshape(height, width * channels)
    raw = np.concatenate([np.zeros((height, 1), dtype=np.uint8), rows], axis=1).tobytes()
    out = [_SIGNATURE, _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0))]
    out.extend(_text_chunk(k, v) for k, v in (text or {}).items())
    out.append(_chunk(b"IDAT", zlib.compress(raw, 6)))
    out.append(_chunk(b"IEND", b""))
    return b"".join(out)


def _chunks(data: bytes):
    if not data.startswith(_SIGNATURE):
        raise ValueError("unsupported PNG")
    pos = len(_SIGNATURE)
    while pos + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + length
        if end > len(data):
            break
        body = data[pos + 8 : pos + 8 + length]
        if zlib.crc32(kind + body) != struct.unpack_from(">I", data, end - 4)[0]:
            raise ValueError("unsupported PNG")
        yield kind, body
        if kind == b"IEND":
            return
        pos = end
    raise ValueError("unsupported PNG")


def _unfilter(raw: bytes, height: int, stride: int, bpp: int) -> np.ndarray:
    if len(raw) != height * (stride + 1):
        raise ValueError("unsupported PNG")
    out = np.zeros((height, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int64)
    for y in range(height):
        base = y * (stride + 1)
        kind = raw[base]
        line = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=base + 1).astype(np.int64)
        if kind == 0:
            cur = line
        elif kind == 1:  # Sub: a running sum along each channel
            cur = np.cumsum(line.reshape(-1, bpp), axis=0).reshape(-1) % 256
        elif kind == 2:
            cur = (line + prev) % 256
        elif kind in (3, 4):
            cur = _average_or_paeth(kind, line.tolist(), prev.tolist(), bpp)
        else:
            raise ValueError("unsupported PNG")
        out[y] = cur
        prev = np.asarray(cur, dtype=np.int64)
    return out


def _average_or_paeth(kind: int, line: list[int], prev: list[int], bpp: int) -> np.ndarray:
    cur = line[:]
    for i in range(len(cur)):
        left = cur[i - bpp] if i >= bpp else 0
        up = prev[i]
        if kind == 3:
            pred = (left + up) // 2
        else:
            corner = prev[i - bpp] if i >= bpp else 0
            p = left + up - corner
            pa, pb, pc = abs(p - left), abs(p - up), abs(p - corner)
            pred = left if pa <= pb and pa <= pc else (up if pb <= pc else corner)
        cur[i] = (line[i] + pred) & 255
    return np.asarray(cur, dtype=np.int64)


def decode(data: bytes) -> np.ndarray:
    """Decode an 8-bit, non-interlaced PNG of colour type 0, 2, 4 or 6; anything else raises."""
    header = None
    idat = []
    for kind, body in _chunks(data):
        if kind == b"IHDR" and len(body) == 13:
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
    if header is None:
        raise ValueError("unsupported PNG")
    width, height, depth, color, _, _, interlace = header
    if depth != 8 or color not in _CHANNELS or interlace != 0 or min(width, height) < 1:
        raise ValueError("unsupported PNG")
    channels = _CHANNELS[color]
    expected = height * (width * channels + 1)
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(b"".join(idat), expected + 1)  # a bomb stops one byte over
    except zlib.error as err:
        raise ValueError("unsupported PNG") from err
    if len(raw) != expected or inflater.unconsumed_tail:
        raise ValueError("unsupported PNG")
    flat = _unfilter(raw, height, width * channels, channels)
    shape = (height, width) if channels == 1 else (height, width, channels)
    return flat.reshape(shape)


def text_chunks(data: bytes) -> dict[str, str]:
    """The uncompressed iTXt entries of a PNG, by keyword."""
    found = {}
    for kind, body in _chunks(data):
        if kind == b"iTXt":
            key, _, rest = body.partition(b"\0")
            found[key.decode("latin-1")] = rest[4:].decode("utf-8")
    return found
