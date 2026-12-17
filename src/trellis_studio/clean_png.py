"""Whether a file's bytes are a clean PNG: well formed throughout and carrying only what describes the picture.

A PNG can hold text, EXIF, private chunks or trailing bytes that the studio must not hand out, and it never rewrites
a file to remove them, so any of those makes the whole file unsafe. Established decoders accept such files (Pillow's
`verify` checks checksums and not which chunks are present or what follows the end chunk), so the structure is walked
here with the standard library's `zlib`. No decoder is a dependency, and one would still leave the allowed chunk set,
the exact bytes and the end of the file to this check. Every chunk is checked for an allowed type, length, checksum,
position and, where it states a colour, a definite value. The image data is inflated in bounded blocks and must
produce exactly the scanlines the header implies, and nothing may follow the end chunk. Nothing is returned about why
a file failed, so no reason can leak.
"""

import struct
import zlib
from typing import Any

MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_INFLATED_BYTES = 1024 * 1024 * 1024
_BLOCK = 1024 * 1024
_MAX_CHUNK = 2**31 - 1
_SIGNATURE = b"\x89PNG\r\n\x1a\n"

_GRAY, _RGB, _PALETTE, _GRAY_ALPHA, _RGBA = 0, 2, 3, 4, 6
_DEPTHS = {_GRAY: (1, 2, 4, 8, 16), _RGB: (8, 16), _PALETTE: (1, 2, 4, 8), _GRAY_ALPHA: (8, 16), _RGBA: (8, 16)}
_CHANNELS = {_GRAY: 1, _RGB: 3, _PALETTE: 1, _GRAY_ALPHA: 2, _RGBA: 4}
_SBIT_LENGTH = {_GRAY: 1, _RGB: 3, _PALETTE: 3, _GRAY_ALPHA: 2, _RGBA: 4}
_BKGD_LENGTH = {_GRAY: 2, _RGB: 6, _PALETTE: 1, _GRAY_ALPHA: 2, _RGBA: 6}
_BEFORE_PALETTE_LENGTH = {b"gAMA": 4, b"cHRM": 32, b"sRGB": 1, b"cICP": 4}
_ALLOWED = frozenset({b"PLTE", b"tRNS", b"sBIT", b"pHYs", b"bKGD", b"hIST", b"IEND", *_BEFORE_PALETTE_LENGTH})
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


class _Unclean(Exception):
    pass


def _require(condition: bool) -> None:
    if not condition:
        raise _Unclean


def _samples_fit(body: bytes, depth: int) -> bool:
    """Whether each 16-bit sample of a transparency or background chunk fits the image's bit depth."""
    return all(int(sample) < 1 << depth for (sample,) in struct.iter_unpack(">H", body))


def _colour_description_is_certain(kind: bytes, body: bytes) -> bool:
    """Whether a colour-space chunk states a definite colour: a known rendering intent, a positive gamma, chromaticities
    that are possible points of the xy diagram, or coding points the PNG specification allows for RGB data."""
    if kind == b"sRGB":
        return body[0] <= 3
    if kind == b"gAMA":
        return int(struct.unpack(">I", body)[0]) > 0
    if kind == b"cHRM":
        white_x, white_y, *primaries = struct.unpack(">8I", body)
        points = [(white_x, white_y), *zip(primaries[0::2], primaries[1::2], strict=True)]
        return white_x > 0 and all(y > 0 and x + y <= 100_000 for x, y in points)
    primaries_code, transfer, matrix, full_range = body  # cICP
    return primaries_code != 0 and transfer != 0 and matrix == 0 and full_range in (0, 1)


def _scanline_groups(width: int, height: int, depth: int, channels: int, interlaced: bool) -> list[tuple[int, int]]:
    """Each run of equally long scanlines as `(bytes per line including its filter byte, line count)`."""
    passes = _ADAM7 if interlaced else ((0, 0, 1, 1),)
    groups: list[tuple[int, int]] = []
    for x0, y0, dx, dy in passes:
        columns = (width - x0 + dx - 1) // dx
        rows = (height - y0 + dy - 1) // dy
        if columns > 0 and rows > 0:
            groups.append((1 + (columns * channels * depth + 7) // 8, rows))
    return groups


class _Scanlines:
    """Counts the inflated bytes against the expected scanlines and checks each line's filter byte."""

    def __init__(self, groups: list[tuple[int, int]]) -> None:
        self._groups: list[tuple[int, int, int]] = []  # start offset, line length, line count
        start = 0
        for length, count in groups:
            self._groups.append((start, length, count))
            start += length * count
        self.total = start
        self._seen = 0

    def feed(self, block: bytes) -> None:
        low, high = self._seen, self._seen + len(block)
        _require(high <= self.total)
        for start, length, count in self._groups:
            end = start + length * count
            if end <= low or start >= high:
                continue
            begin = start + max(0, -(-(low - start) // length)) * length - low
            stop = min(high, end) - low
            if begin < stop:
                _require(max(block[begin:stop:length]) <= 4)
        self._seen = high

    @property
    def complete(self) -> bool:
        return self._seen == self.total


def is_clean_png(content: bytes) -> bool:
    """Whether `content` is a well-formed PNG holding only picture-describing chunks, with nothing after its end."""
    try:
        _walk(content)
    except (_Unclean, zlib.error, struct.error):
        return False
    return True


def _walk(content: bytes) -> None:
    _require(len(content) <= MAX_FILE_BYTES and content.startswith(_SIGNATURE))
    position = len(_SIGNATURE)
    seen: set[bytes] = set()
    depth = colour = palette_entries = 0
    scanlines: _Scanlines | None = None
    inflater = zlib.decompressobj()
    ended = False

    while position < len(content):
        _require(not ended and position + 12 <= len(content))
        (length,) = struct.unpack_from(">I", content, position)
        kind = content[position + 4 : position + 8]
        _require(length <= _MAX_CHUNK and position + 12 + length <= len(content))
        body = content[position + 8 : position + 8 + length]
        (checksum,) = struct.unpack_from(">I", content, position + 8 + length)
        _require(zlib.crc32(body, zlib.crc32(kind)) == checksum)
        position += 12 + length

        if scanlines is None:
            _require(kind == b"IHDR" and length == 13)
            width, height, depth, colour, compression, filtering, interlace = struct.unpack(">IIBBBBB", body)
            _require(0 < width <= _MAX_CHUNK and 0 < height <= _MAX_CHUNK)
            _require(depth in _DEPTHS.get(colour, ()) and compression == 0 and filtering == 0 and interlace in (0, 1))
            scanlines = _Scanlines(_scanline_groups(width, height, depth, _CHANNELS[colour], interlace == 1))
            _require(scanlines.total <= MAX_INFLATED_BYTES)
            continue

        if kind == b"IDAT":
            _require(colour != _PALETTE or palette_entries > 0)
            _inflate(inflater, body, scanlines)
            seen.add(kind)
            continue
        # Every other chunk is stated once, and once image data has begun only the end chunk may follow it.
        _require(kind in _ALLOWED and kind not in seen and (kind == b"IEND" or b"IDAT" not in seen))
        seen.add(kind)
        if kind in _BEFORE_PALETTE_LENGTH:
            _require(length == _BEFORE_PALETTE_LENGTH[kind] and b"PLTE" not in seen)
            _require(_colour_description_is_certain(kind, body))
        elif kind == b"sBIT":
            _require(length == _SBIT_LENGTH[colour] and b"PLTE" not in seen)
            _require(all(0 < value <= (8 if colour == _PALETTE else depth) for value in body))
        elif kind == b"pHYs":
            _require(length == 9 and body[8] in (0, 1))
        elif kind == b"PLTE":
            _require(colour in (_RGB, _PALETTE, _RGBA) and length % 3 == 0 and 0 < length // 3 <= 256)
            _require(colour != _PALETTE or length // 3 <= 2**depth)
            palette_entries = length // 3
        elif kind == b"tRNS":
            _require(colour in (_GRAY, _RGB, _PALETTE))
            expected = {_GRAY: 2, _RGB: 6}.get(colour)
            _require(length == expected if expected is not None else 0 < length <= palette_entries)
            _require(colour == _PALETTE or _samples_fit(body, depth))
        elif kind == b"bKGD":
            _require(length == _BKGD_LENGTH[colour])
            _require(colour != _PALETTE or palette_entries > body[0])
            _require(colour == _PALETTE or _samples_fit(body, depth))
        elif kind == b"hIST":
            _require(colour == _PALETTE and palette_entries > 0 and length == 2 * palette_entries)
        else:
            _require(length == 0 and b"IDAT" in seen)
            ended = True

    _require(ended and scanlines is not None and scanlines.complete and inflater.eof)


def _inflate(inflater: Any, data: bytes, scanlines: _Scanlines | None) -> None:
    """Feed one image-data chunk to the shared zlib stream, a bounded block at a time."""
    _require(scanlines is not None and not inflater.eof)
    assert scanlines is not None
    pending = data
    while True:
        block = inflater.decompress(pending, _BLOCK)
        pending = inflater.unconsumed_tail
        if block:
            scanlines.feed(block)
        if inflater.eof:
            _require(not inflater.unused_data and not pending)
            return
        if not pending and len(block) < _BLOCK:
            return
