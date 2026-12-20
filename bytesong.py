#!/usr/bin/env python3
"""bytesong: zero-dependency pentatonic chiptune acoustic file codec.

Encodes local files (0..64 KB) into playable 16-bit mono 16 kHz PCM .wav
melodies and recovers the original bytes bit-for-bit from the audio waveform.
"""

from array import array
from collections import namedtuple
from functools import lru_cache
import math
from pathlib import Path
import struct
import sys
import wave
import zlib

MAGIC, VERSION = b"BS", 1
HEADER_FMT, HEADER_SIZE, HEADER_NIBBLES = ">2sBBIII", 16, 32
FLAG_ZLIB, FLAG_FAST, RESERVED_FLAG_MASK = 0x01, 0x02, 0x0C
SAMPLE_RATE, MAX_INPUT_BYTES = 16_000, 65_536
N_MUSICAL, E_MUSICAL, N_FAST, E_FAST = 800, 80, 352, 16
HEADER_FRAMES = HEADER_NIBBLES * N_FAST
MAX_WAV_FRAMES = HEADER_FRAMES + MAX_INPUT_BYTES * 2 * N_MUSICAL
# Just-Intonation Major Pentatonic (1:9/8:5/4:3/2:5/3) on k * 25 Hz bins so
# every tone completes exact integer cycles in 640 samples (0.0 crosstalk).
FREQS = (600, 675, 750, 900, 1000, 1200, 1350, 1500, 1800, 2000, 2400, 2700, 3000, 3600, 4000, 4800)
GOERTZEL_COEFFS = tuple(2.0 * math.cos(2.0 * math.pi * f / SAMPLE_RATE) for f in FREQS)
_SUMPROD = getattr(math, "sumprod", lambda a, b: sum(x * y for x, y in zip(a, b)))

FrameHeader = namedtuple("FrameHeader", "fast compressed orig_len payload_len crc32")


class CodecError(Exception):
    """Typed codec error carrying a stable CLI error category and message."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(f"{category}: {message}")
        self.category, self.message = category, message


def _header_crc8(vflags: int, orig_len: int, payload_len: int, crc32: int) -> int:
    """Compute 8-bit header checksum so non-bytesong audio fails in < 2 ms."""
    return zlib.crc32(MAGIC + bytes([vflags]) + struct.pack(">III", orig_len, payload_len, crc32)) & 0xFF


def bytes_to_nibbles(data: bytes) -> list[int]:
    """Split each byte into big-endian 4-bit nibbles (high nibble first, 0..15)."""
    return [nibble for byte in data for nibble in (byte >> 4, byte & 0x0F)]


def nibbles_to_bytes(nibbles: list[int]) -> bytes:
    """Reassemble an even sequence of big-endian 4-bit nibbles into bytes."""
    if len(nibbles) % 2:
        raise CodecError("corrupt", "odd nibble count cannot form whole bytes")
    return bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles), 2))


def pack_frame(data: bytes, fast: bool = False) -> tuple[FrameHeader, bytes, bytes]:
    """Build a 16-byte self-checking header and auto-select raw vs zlib payload."""
    orig_len = len(data)
    if orig_len > MAX_INPUT_BYTES:
        raise CodecError("limit", f"input exceeds {MAX_INPUT_BYTES} byte cap ({orig_len} bytes)")
    orig_crc32 = zlib.crc32(data) & 0xFFFFFFFF
    compressed = zlib.compress(data, level=9)
    is_zlib = len(compressed) < orig_len
    payload = compressed if is_zlib else data
    vflags = (VERSION << 4) | (FLAG_FAST if fast else 0) | (FLAG_ZLIB if is_zlib else 0)
    hdr_crc8 = _header_crc8(vflags, orig_len, len(payload), orig_crc32)
    header_bytes = struct.pack(HEADER_FMT, MAGIC, vflags, hdr_crc8, orig_len, len(payload), orig_crc32)
    return FrameHeader(fast, is_zlib, orig_len, len(payload), orig_crc32), header_bytes, payload


def unpack_header(header_bytes: bytes) -> FrameHeader:
    """Validate and decode the 16-byte binary header before reading body audio."""
    if len(header_bytes) != HEADER_SIZE:
        raise CodecError("truncated", f"expected {HEADER_SIZE}-byte header, got {len(header_bytes)}")
    magic, vflags, hdr_crc8, orig_len, payload_len, orig_crc32 = struct.unpack(HEADER_FMT, header_bytes)
    if magic != MAGIC or (vflags >> 4) != VERSION or (vflags & RESERVED_FLAG_MASK):
        raise CodecError("format", "not a supported bytesong v1 audio stream")
    if hdr_crc8 != _header_crc8(vflags, orig_len, payload_len, orig_crc32):
        raise CodecError("format", "header checksum mismatch (corrupt or non-bytesong audio)")
    is_fast, is_zlib = bool(vflags & FLAG_FAST), bool(vflags & FLAG_ZLIB)
    if orig_len > MAX_INPUT_BYTES or payload_len > orig_len or (not is_zlib and payload_len != orig_len):
        raise CodecError("format", "header lengths exceed limit or are inconsistent")
    return FrameHeader(is_fast, is_zlib, orig_len, payload_len, orig_crc32)


def unpack_payload(header: FrameHeader, payload: bytes) -> bytes:
    """Decode and CRC32-verify the payload using bounded zlib decompression."""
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
    if (zlib.crc32(raw) & 0xFFFFFFFF) != header.crc32:
        raise CodecError("corrupt", f"CRC32 mismatch (expected {header.crc32:08x})")
    return raw


@lru_cache(maxsize=4)
def _note_table(total_samples: int, edge_samples: int) -> tuple[bytes, ...]:
    """Precompute 16 raised-cosine pentatonic note PCM buffers for O(N) synthesis."""
    env = [1.0] * total_samples
    for i in range(edge_samples):
        env[i] = env[total_samples - 1 - i] = 0.5 * (1.0 - math.cos(math.pi * i / edge_samples))
    notes: list[bytes] = []
    for freq in FREQS:
        amp = 18000.0 * ((600.0 / freq) ** 0.2)
        step = 2.0 * math.pi * freq / SAMPLE_RATE
        pcm = array("h", (int(round(amp * env[i] * math.sin(step * i))) for i in range(total_samples)))
        if sys.byteorder != "little":
            pcm.byteswap()
        notes.append(pcm.tobytes())
    return tuple(notes)


def encode_pcm(data: bytes, fast: bool = False) -> tuple[FrameHeader, list[int], bytes]:
    """Encode raw bytes into header metadata, body nibbles, and 16-bit mono PCM."""
    header, header_bytes, payload = pack_frame(data, fast=fast)
    hdr_table = _note_table(N_FAST, E_FAST)
    body_table = hdr_table if fast else _note_table(N_MUSICAL, E_MUSICAL)
    body_nibbles = bytes_to_nibbles(payload)
    pcm = b"".join(hdr_table[n] for n in bytes_to_nibbles(header_bytes))
    return header, body_nibbles, pcm + b"".join(body_table[n] for n in body_nibbles)


def write_wav_pcm(path: Path, pcm_bytes: bytes) -> None:
    """Write validated 16-bit mono 16 kHz PCM bytes to a .wav file."""
    try:
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            wav.writeframes(pcm_bytes)
    except OSError as exc:
        raise CodecError("io", f"could not write {path}: {exc}") from exc


def read_wav_pcm(path: Path) -> array:
    """Validate WAV parameters before allocating PCM memory and return int16 samples."""
    try:
        with wave.open(str(path), "rb") as wav:
            channels, width, rate, nframes, comptype, _ = wav.getparams()
            if (channels, width, rate, comptype) != (1, 2, SAMPLE_RATE, "NONE") or nframes > MAX_WAV_FRAMES:
                raise CodecError("format", f"invalid WAV format or size ({rate} Hz {channels}ch, {nframes} frames)")
            raw = wav.readframes(nframes)
    except (wave.Error, EOFError) as exc:
        raise CodecError("format", f"invalid or unreadable WAV file: {exc}") from exc
    except OSError as exc:
        raise CodecError("io", f"could not read {path}: {exc}") from exc
    if len(raw) % 2 or (len(raw) // 2) < nframes:
        raise CodecError("truncated", "WAV PCM stream ended before declared frame count")
    samples = array("h", raw)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def goertzel_powers(segment: list[int], stop_at: float = 0.0) -> list[float]:
    """Compute single-bin Goertzel energy across the 16 pentatonic bins.

    When `stop_at > 0`, stops early once a bin captures >60% of the note's
    Parseval energy bound (0.30 * M * sum(x^2)), where no other bin can win.
    """
    powers: list[float] = []
    for coeff in GOERTZEL_COEFFS:
        s1 = s2 = 0.0
        for x in segment:
            s0 = x + coeff * s1 - s2
            s2 = s1
            s1 = s0
        power = s1 * s1 + s2 * s2 - coeff * s1 * s2
        powers.append(power)
        if stop_at and power > stop_at:
            break
    return powers


def _decode_nibbles(samples: array, start: int, count: int, stride: int, edge: int) -> list[int]:
    """Decode `count` 4-bit nibbles via argmax Goertzel over each note's steady center."""
    core = stride - 2 * edge
    scale = 0.30 * core
    nibbles: list[int] = []
    for idx in range(count):
        seg_start = start + idx * stride + edge
        seg = samples[seg_start : seg_start + core].tolist()
        powers = goertzel_powers(seg, scale * _SUMPROD(seg, seg))
        nibbles.append(max(range(len(powers)), key=powers.__getitem__))
    return nibbles


def decode_pcm(samples: array, inspect_only: bool = False) -> tuple[FrameHeader, list[int], bytes]:
    """Demodulate 16-bit PCM samples into (FrameHeader, preview_nibbles, original_bytes)."""
    if len(samples) < HEADER_FRAMES:
        raise CodecError("truncated", f"audio too short for header ({len(samples)} < {HEADER_FRAMES} frames)")
    header = unpack_header(nibbles_to_bytes(_decode_nibbles(samples, 0, HEADER_NIBBLES, N_FAST, E_FAST)))
    stride, edge = (N_FAST, E_FAST) if header.fast else (N_MUSICAL, E_MUSICAL)
    body_count = header.payload_len * 2
    expected = HEADER_FRAMES + body_count * stride
    if len(samples) != expected:
        cat = "truncated" if len(samples) < expected else "format"
        raise CodecError(cat, f"WAV frame count {len(samples)} does not match expected {expected}")
    if inspect_only:
        return header, _decode_nibbles(samples, HEADER_FRAMES, min(64, body_count), stride, edge), b""
    body_nibbles = _decode_nibbles(samples, HEADER_FRAMES, body_count, stride, edge)
    return header, body_nibbles[:64], unpack_payload(header, nibbles_to_bytes(body_nibbles))
