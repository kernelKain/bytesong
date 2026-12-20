#!/usr/bin/env python3
"""bytesong: zero-dependency pentatonic chiptune acoustic file codec.

Encodes local files (0..64 KB) into playable 16-bit mono 16 kHz PCM .wav
melodies and recovers the original bytes bit-for-bit from the audio waveform.
"""

from collections import namedtuple
import struct
import zlib

MAGIC = b"BS"
VERSION = 1
HEADER_FMT = ">2sBBIII"
HEADER_SIZE = struct.calcsize(HEADER_FMT)
MAX_INPUT_BYTES = 65_536
FLAG_ZLIB = 0x01
FLAG_FAST = 0x02
RESERVED_FLAG_MASK = 0x0C

FrameHeader = namedtuple("FrameHeader", "fast compressed orig_len payload_len crc32")


class CodecError(Exception):
    """Typed codec error carrying a stable CLI error category and message."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(f"{category}: {message}")
        self.category = category
        self.message = message


def _header_crc8(vflags: int, orig_len: int, payload_len: int, crc32: int) -> int:
    """Compute 8-bit header checksum so non-bytesong audio fails in < 2 ms."""
    body = MAGIC + bytes([vflags]) + struct.pack(">III", orig_len, payload_len, crc32)
    return zlib.crc32(body) & 0xFF


def bytes_to_nibbles(data: bytes) -> list[int]:
    """Split each byte into big-endian 4-bit nibbles (high nibble first, 0..15)."""
    return [nibble for byte in data for nibble in (byte >> 4, byte & 0x0F)]


def nibbles_to_bytes(nibbles: list[int]) -> bytes:
    """Reassemble an even sequence of big-endian 4-bit nibbles into bytes."""
    if len(nibbles) % 2:
        raise CodecError("corrupt", "odd nibble count cannot form whole bytes")
    return bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles), 2))


def pack_frame(data: bytes, fast: bool = False) -> tuple[FrameHeader, bytes, bytes]:
    """Build a 16-byte self-checking header and auto-select raw vs zlib payload.

    Incompressible data (random bytes, PNGs) stays raw so encoding never
    expands the audio stream; compressible data uses zlib level 9.
    """
    orig_len = len(data)
    if orig_len > MAX_INPUT_BYTES:
        raise CodecError("limit", f"input exceeds {MAX_INPUT_BYTES} byte cap ({orig_len} bytes)")
    orig_crc32 = zlib.crc32(data) & 0xFFFFFFFF
    compressed = zlib.compress(data, level=9)
    is_zlib = len(compressed) < orig_len
    payload = compressed if is_zlib else data
    payload_len = len(payload)
    vflags = (VERSION << 4) | (FLAG_FAST if fast else 0) | (FLAG_ZLIB if is_zlib else 0)
    hdr_crc8 = _header_crc8(vflags, orig_len, payload_len, orig_crc32)
    header_bytes = struct.pack(HEADER_FMT, MAGIC, vflags, hdr_crc8, orig_len, payload_len, orig_crc32)
    return FrameHeader(fast, is_zlib, orig_len, payload_len, orig_crc32), header_bytes, payload


def unpack_header(header_bytes: bytes) -> FrameHeader:
    """Validate and decode the 16-byte binary header before reading body audio."""
    if len(header_bytes) != HEADER_SIZE:
        raise CodecError("truncated", f"expected {HEADER_SIZE}-byte header, got {len(header_bytes)}")
    magic, vflags, hdr_crc8, orig_len, payload_len, orig_crc32 = struct.unpack(HEADER_FMT, header_bytes)
    if magic != MAGIC:
        raise CodecError("format", "not a bytesong stream (invalid magic bytes)")
    if (vflags >> 4) != VERSION or (vflags & RESERVED_FLAG_MASK):
        raise CodecError("format", "unsupported bytesong version or invalid header flags")
    if hdr_crc8 != _header_crc8(vflags, orig_len, payload_len, orig_crc32):
        raise CodecError("format", "header checksum mismatch (corrupt or non-bytesong audio)")
    is_fast = bool(vflags & FLAG_FAST)
    is_zlib = bool(vflags & FLAG_ZLIB)
    if orig_len > MAX_INPUT_BYTES or payload_len > orig_len or (not is_zlib and payload_len != orig_len):
        raise CodecError("format", "header lengths exceed limit or are inconsistent")
    return FrameHeader(is_fast, is_zlib, orig_len, payload_len, orig_crc32)


def unpack_payload(header: FrameHeader, payload: bytes) -> bytes:
    """Decode and CRC32-verify the frame payload using bounded decompression.

    Uses zlib.decompressobj().decompress(payload, orig_len + 1) so a crafted
    compressed bomb can never expand past MAX_INPUT_BYTES + 1 in memory.
    """
    if len(payload) != header.payload_len:
        raise CodecError("truncated", f"expected {header.payload_len} payload bytes, got {len(payload)}")
    if header.compressed:
        try:
            decomp = zlib.decompressobj()
            raw = decomp.decompress(payload, header.orig_len + 1)
            if len(raw) > header.orig_len or decomp.unconsumed_tail:
                raise CodecError("corrupt", "zlib payload exceeds declared original length")
            raw += decomp.flush()
        except zlib.error as exc:
            raise CodecError("corrupt", f"zlib decompression failed: {exc}") from exc
        if not decomp.eof or decomp.unused_data or len(raw) != header.orig_len:
            raise CodecError("corrupt", "incomplete or oversized zlib payload")
    else:
        raw = payload
    actual_crc = zlib.crc32(raw) & 0xFFFFFFFF
    if actual_crc != header.crc32:
        raise CodecError("corrupt", f"CRC32 mismatch (expected {header.crc32:08x}, got {actual_crc:08x})")
    return raw
