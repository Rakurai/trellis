"""What makes a PNG clean enough to hand out (slice #266, R2): the structure's own rules, on bytes built here with
independent expected results. The route tests cover the engine's metadata and trailing-byte variants; these cover the
shapes a decoder could mistake for fine."""

import struct
import zlib

import pytest

from trellis_studio.clean_png import is_clean_png

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, data: bytes = b"") -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def header(width: int, height: int, depth: int = 8, colour: int = 0, interlace: int = 0) -> bytes:
    return chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, colour, 0, 0, interlace))


def png(*chunks: bytes) -> bytes:
    return SIGNATURE + b"".join(chunks)


def gray_2x2() -> bytes:
    return png(header(2, 2), chunk(b"IDAT", zlib.compress(b"\x00\x01\x02\x01\x03\x04")), chunk(b"IEND"))


def test_a_plain_gray_image_is_clean() -> None:
    assert is_clean_png(gray_2x2())


def test_an_interlaced_palette_image_with_its_palette_and_transparency_is_clean() -> None:
    # 3x3 at one bit per index: Adam7 passes 1, 4, 5, 6 and 7 hold 1, 1, 1, 2 and 1 lines of one byte and its filter.
    passes = [b"\x00\x80", b"\x00\x80", b"\x00\x40", b"\x00\x80\x00\x80", b"\x00\xa0"]
    palette = chunk(b"PLTE", b"\x00\x00\x00\xff\xff\xff")
    image = png(
        header(3, 3, depth=1, colour=3, interlace=1),
        palette,
        chunk(b"tRNS", b"\x00"),
        chunk(b"IDAT", zlib.compress(b"".join(passes))),
        chunk(b"IEND"),
    )
    assert is_clean_png(image)


def test_image_data_split_across_chunks_is_clean_and_data_after_the_stream_ends_is_not() -> None:
    stream = zlib.compress(b"\x00\x01\x02\x01\x03\x04")
    split = png(header(2, 2), chunk(b"IDAT", stream[:5]), chunk(b"IDAT", stream[5:]), chunk(b"IEND"))
    extra = png(header(2, 2), chunk(b"IDAT", stream), chunk(b"IDAT", b"\x00"), chunk(b"IEND"))
    assert is_clean_png(split)
    assert not is_clean_png(extra)


@pytest.mark.parametrize(
    "scanlines",
    [b"\x00\x01\x02\x05\x03\x04", b"\x00\x01\x02\x01\x03", b"\x00\x01\x02\x01\x03\x04\x00"],
    ids=["unknown filter type", "too little data", "too much data"],
)
def test_image_data_that_does_not_fit_the_header_is_unclean(scanlines: bytes) -> None:
    image = png(header(2, 2), chunk(b"IDAT", zlib.compress(scanlines)), chunk(b"IEND"))
    assert not is_clean_png(image)


def test_a_header_that_declares_more_pixels_than_the_bound_is_refused_without_inflating_them() -> None:
    bomb = zlib.compress(bytes(1_000_000))
    image = png(header(2**30, 2**30, colour=6, depth=16), chunk(b"IDAT", bomb), chunk(b"IEND"))
    assert not is_clean_png(image)


@pytest.mark.parametrize(
    "chunks",
    [
        [chunk(b"tIME", bytes(7))],
        [chunk(b"iCCP", b"p\x00\x00" + zlib.compress(b"x"))],
        [chunk(b"gAMA", bytes(3))],
        [chunk(b"pHYs", bytes(9)), chunk(b"pHYs", bytes(9))],
    ],
    ids=["timestamp", "colour profile", "wrong length", "repeated"],
)
def test_a_chunk_that_is_not_allowed_or_is_malformed_makes_the_file_unclean(chunks: list[bytes]) -> None:
    data = chunk(b"IDAT", zlib.compress(b"\x00\x01\x02\x01\x03\x04"))
    assert not is_clean_png(png(header(2, 2), *chunks, data, chunk(b"IEND")))


def test_a_descriptive_chunk_after_the_image_data_is_unclean() -> None:
    data = chunk(b"IDAT", zlib.compress(b"\x00\x01\x02\x01\x03\x04"))
    assert not is_clean_png(png(header(2, 2), data, chunk(b"pHYs", bytes(9)), chunk(b"IEND")))


def test_a_file_cut_inside_a_chunk_or_missing_its_end_or_empty_is_unclean() -> None:
    whole = gray_2x2()
    assert not is_clean_png(whole[:-5])
    assert not is_clean_png(whole[:-12])
    assert not is_clean_png(b"")


def with_chunks(*chunks: bytes, depth: int = 8, scanlines: bytes = b"\x00\x01\x02\x01\x03\x04") -> bytes:
    data = chunk(b"IDAT", zlib.compress(scanlines))
    return png(header(2, 2, depth=depth), *chunks, data, chunk(b"IEND"))


SRGB_CHROMATICITIES = struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)


@pytest.mark.parametrize(
    "described",
    [
        chunk(b"sRGB", b"\x00"),
        chunk(b"sRGB", b"\x03"),
        chunk(b"gAMA", struct.pack(">I", 45455)),
        chunk(b"cHRM", SRGB_CHROMATICITIES),
        chunk(b"cICP", bytes([1, 13, 0, 1])),
    ],
    ids=["perceptual intent", "absolute intent", "gamma", "chromaticities", "coding points"],
)
def test_a_definite_colour_description_is_clean(described: bytes) -> None:
    assert is_clean_png(with_chunks(described))


@pytest.mark.parametrize(
    "described",
    [
        chunk(b"sRGB", b"\x09"),
        chunk(b"sRGB", b"\xff"),
        chunk(b"gAMA", bytes(4)),
        chunk(b"cHRM", bytes(32)),
        chunk(b"cHRM", bytes(range(32))),
        chunk(b"cHRM", struct.pack(">8I", 31270, 0, 64000, 33000, 30000, 60000, 15000, 6000)),
        chunk(b"cHRM", struct.pack(">8I", 31270, 32900, 90000, 33000, 30000, 60000, 15000, 6000)),
        chunk(b"cICP", bytes([0, 13, 0, 1])),
        chunk(b"cICP", bytes([1, 0, 0, 1])),
        chunk(b"cICP", bytes([1, 13, 9, 1])),
        chunk(b"cICP", bytes([1, 13, 0, 2])),
    ],
    ids=[
        "unknown intent",
        "intent 255",
        "zero gamma",
        "zero chromaticities",
        "arbitrary chromaticities",
        "zero white y",
        "primary outside the diagram",
        "reserved primaries",
        "reserved transfer",
        "matrix other than identity",
        "range flag other than 0 or 1",
    ],
)
def test_a_colour_description_that_states_nothing_definite_is_unclean(described: bytes) -> None:
    assert not is_clean_png(with_chunks(described))


@pytest.mark.parametrize("kind", [b"tRNS", b"bKGD"])
def test_a_sample_too_large_for_the_bit_depth_is_unclean_in_a_transparency_or_background_chunk(kind: bytes) -> None:
    fits = with_chunks(chunk(kind, struct.pack(">H", 15)), depth=4, scanlines=b"\x00\x01\x00\x03")
    too_large = with_chunks(chunk(kind, struct.pack(">H", 16)), depth=4, scanlines=b"\x00\x01\x00\x03")
    assert is_clean_png(fits)
    assert not is_clean_png(too_large)
