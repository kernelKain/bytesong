#!/usr/bin/env python3
"""bytesong: zero-dependency pentatonic chiptune acoustic file codec.

Encodes local files (0..64 KB) into playable 16-bit mono 16 kHz PCM .wav
melodies and recovers the original bytes bit-for-bit from the audio waveform.
"""

import argparse, collections, functools, getpass, hashlib, math, os, struct, sys, wave, zlib
from array import array
from pathlib import Path

MAGIC, VERSION = b"BS", 1
HEADER_FMT, HEADER_SIZE, HEADER_NIBBLES = ">2sBBIII", 16, 32
FLAG_ZLIB, FLAG_FAST, FLAG_LOFI, FLAG_LOCKED = 0x01, 0x02, 0x04, 0x08
# 8-byte random salt stops identical locked postcards from reusing a keystream;
# 50k PBKDF2-HMAC-SHA256 iterations (~25 ms) balance CLI UX against brute force.
SALT_SIZE, PBKDF2_ITERS = 8, 50_000
SAMPLE_RATE, MAX_INPUT_BYTES = 16_000, 65_536
N_MUSICAL, E_MUSICAL, N_FAST, E_FAST = 800, 80, 352, 16
HEADER_FRAMES = HEADER_NIBBLES * N_FAST
MAX_WAV_FRAMES = HEADER_FRAMES + (MAX_INPUT_BYTES + SALT_SIZE) * 2 * N_MUSICAL
# Orthogonal pentatonic scales on k * 25 Hz bins (exact integer cycles in 640 samples).
FREQS = (600, 675, 750, 900, 1000, 1200, 1350, 1500, 1800, 2000, 2400, 2700, 3000, 3600, 4000, 4800)
BASS_FREQS, LOFI_FREQS, LOFI_BASS = (300, 450, 250, 400), (500,) + FREQS[:-1], (250, 200, 300, 450)
GOERTZEL_COEFFS = tuple(2.0 * math.cos(2.0 * math.pi * f / SAMPLE_RATE) for f in FREQS)
LOFI_COEFFS = tuple(2.0 * math.cos(2.0 * math.pi * f / SAMPLE_RATE) for f in LOFI_FREQS)
_SUMPROD = getattr(math, "sumprod", lambda a, b: sum(x * y for x, y in zip(a, b)))

FrameHeader = collections.namedtuple("FrameHeader", "fast compressed lofi locked orig_len payload_len crc32")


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


def _xor_stream(data: bytes, key: str, salt: bytes) -> bytes:
    """Lock or unlock payload bytes via PBKDF2-HMAC-SHA256 and counter SHA-256."""
    dk = hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, PBKDF2_ITERS)
    blocks = (hashlib.sha256(dk + i.to_bytes(4, "big")).digest() for i in range((len(data) + 31) // 32))
    return bytes(a ^ b for a, b in zip(data, b"".join(blocks)))


def pack_frame(data: bytes, fast: bool = False, lofi: bool = False, key: str | None = None):
    """Build a 16-byte self-checking header with auto raw/zlib and optional lock.

    Keeping raw bytes whenever zlib does not shrink the payload avoids audio
    expansion on already-compressed or random binary inputs.
    """
    if (orig_len := len(data)) > MAX_INPUT_BYTES:
        raise CodecError("limit", f"input exceeds {MAX_INPUT_BYTES} byte cap ({orig_len} bytes)")
    orig_crc32, compressed = zlib.crc32(data) & 0xFFFFFFFF, zlib.compress(data, level=9)
    is_zlib, fast, lofi, locked = len(compressed) < orig_len, bool(fast), bool(lofi), bool(key)
    payload = compressed if is_zlib else data
    if locked:
        salt = os.urandom(SALT_SIZE)
        payload = salt + _xor_stream(payload, key, salt)
    vflags = (VERSION << 4) | (FLAG_LOCKED * locked) | (FLAG_LOFI * lofi) | (FLAG_FAST * fast) | is_zlib
    hdr_crc8 = _header_crc8(vflags, orig_len, len(payload), orig_crc32)
    hdr_bytes = struct.pack(HEADER_FMT, MAGIC, vflags, hdr_crc8, orig_len, len(payload), orig_crc32)
    return FrameHeader(fast, is_zlib, lofi, locked, orig_len, len(payload), orig_crc32), hdr_bytes, payload


def unpack_header(header_bytes: bytes) -> FrameHeader:
    """Validate and decode the 16-byte binary header before reading body audio."""
    if len(header_bytes) != HEADER_SIZE:
        raise CodecError("truncated", f"expected {HEADER_SIZE}-byte header, got {len(header_bytes)}")
    magic, vflags, hdr_crc8, orig_len, payload_len, orig_crc32 = struct.unpack(HEADER_FMT, header_bytes)
    if magic != MAGIC or (vflags >> 4) != VERSION:
        raise CodecError("format", "not a supported bytesong v1 audio stream")
    if hdr_crc8 != _header_crc8(vflags, orig_len, payload_len, orig_crc32):
        raise CodecError("format", "header checksum mismatch (corrupt or non-bytesong audio)")
    is_fast, is_zlib, is_lofi, is_locked = (bool(vflags & f) for f in (FLAG_FAST, FLAG_ZLIB, FLAG_LOFI, FLAG_LOCKED))
    pad, max_pay = SALT_SIZE * is_locked, orig_len + SALT_SIZE * is_locked
    if orig_len > MAX_INPUT_BYTES or not (pad <= payload_len <= max_pay) or (not is_zlib and payload_len != max_pay):
        raise CodecError("format", "header lengths exceed limit or are inconsistent")
    return FrameHeader(is_fast, is_zlib, is_lofi, is_locked, orig_len, payload_len, orig_crc32)


def unpack_payload(header: FrameHeader, payload: bytes, key: str | None = None) -> bytes:
    """Decode and CRC32-verify the payload using bounded zlib decompression.

    Bounding `decomp.decompress(payload, orig_len + 1)` and rejecting before
    `flush()` stops crafted zip-bombs from expanding beyond 65,537 B in RAM.
    """
    if len(payload) != header.payload_len:
        raise CodecError("truncated", f"expected {header.payload_len} payload bytes, got {len(payload)}")
    if header.locked and not key:
        raise CodecError("locked", "passphrase required (pass --key <passphrase>)")
    raw = _xor_stream(payload[SALT_SIZE:], key, payload[:SALT_SIZE]) if header.locked else payload
    if header.compressed:
        try:
            decomp = zlib.decompressobj()
            raw = decomp.decompress(raw, header.orig_len + 1)
            if len(raw) > header.orig_len or decomp.unconsumed_tail:
                raise CodecError("corrupt", "zlib payload exceeds declared original length")
            raw += decomp.flush()
        except zlib.error as exc:
            raise CodecError("corrupt", f"zlib decompression failed: {exc}") from exc
        if not decomp.eof or decomp.unused_data or len(raw) != header.orig_len:
            raise CodecError("corrupt", "incomplete or oversized zlib payload")
    if (zlib.crc32(raw) & 0xFFFFFFFF) != header.crc32:
        raise CodecError("corrupt", f"CRC32 mismatch (expected {header.crc32:08x})")
    return raw


@functools.lru_cache(maxsize=20)
def _note_table(total_samples: int, edge_samples: int, bass_freq: int = 0, lofi: bool = False) -> tuple[bytes, ...]:
    """Precompute 16 raised-cosine pentatonic note PCM buffers for O(N) synthesis.

    Outer cosine ramps start and end at 0 to prevent speaker clicks while
    leaving the interior slice unwindowed for zero-crosstalk Goertzel bins.
    Each melody adds a Nyquist-safe 0.12 2nd harmonic; body tables also layer
    an orthogonal bass (exact 50 Hz multiples strictly below the melody band).
    """
    env = [1.0] * total_samples
    for i in range(edge_samples):
        env[i] = env[total_samples - 1 - i] = 0.5 * (1.0 - math.cos(math.pi * i / edge_samples))
    bass_step = 2.0 * math.pi * bass_freq / SAMPLE_RATE
    # 3800 bass stays warm yet orthogonal (<500 Hz, 50 Hz grid); combined peak stays < 21k / 32767.
    bass = [3800.0 * math.sin(bass_step * i) if bass_freq else 0.0 for i in range(total_samples)]
    notes: list[bytes] = []
    for freq in (LOFI_FREQS if lofi else FREQS):
        # 15500 peak with f^-0.2 tilt softens piercing highs; 0.12 2nd harmonic warms timbre without aliasing.
        amp = 15500.0 * ((600.0 / freq) ** 0.2)
        step, h2 = 2.0 * math.pi * freq / SAMPLE_RATE, (0.12 if 2 * freq < SAMPLE_RATE // 2 else 0.0)
        vals = (amp * (math.sin(step * i) + h2 * math.sin(2.0 * step * i)) + bass[i] for i in range(total_samples))
        pcm = array("h", (int(round(e * v)) for e, v in zip(env, vals)))
        if sys.byteorder != "little":
            pcm.byteswap()
        notes.append(pcm.tobytes())
    return tuple(notes)


def encode_pcm(data: bytes, fast: bool = False, lofi: bool = False, key: str | None = None):
    """Encode raw bytes into header metadata, body nibbles, and 16-bit mono PCM.

    The 32 header nibbles always use solo bright N_FAST (352 samples) so
    `decode` auto-detects tempo, mood, and lock; body notes layer a 4-chord
    bass advancing every 8 (--musical) or 16 (--fast) notes.
    """
    header, header_bytes, payload = pack_frame(data, fast=fast, lofi=lofi, key=key)
    hdr_table = _note_table(N_FAST, E_FAST)
    stride, edge, chord_len = (N_FAST, E_FAST, 16) if fast else (N_MUSICAL, E_MUSICAL, 8)
    body_tables = tuple(_note_table(stride, edge, bf, lofi) for bf in (LOFI_BASS if lofi else BASS_FREQS))
    body_nibbles = bytes_to_nibbles(payload)
    pcm = b"".join(hdr_table[n] for n in bytes_to_nibbles(header_bytes))
    body_pcm = b"".join(body_tables[(i // chord_len) & 3][n] for i, n in enumerate(body_nibbles))
    return header, body_nibbles, pcm + body_pcm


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


def goertzel_powers(segment: list[int], stop_at: float = 0.0, coeffs=GOERTZEL_COEFFS) -> list[float]:
    """Compute single-bin Goertzel energy across the 16 pentatonic bins.

    When `stop_at > 0`, stops early once a bin captures >60% of the note's
    Parseval energy bound (0.30 * M * sum(x^2)), where no other bin can win.
    """
    powers: list[float] = []
    for coeff in coeffs:
        s1 = s2 = 0.0
        for x in segment:
            s1, s2 = x + coeff * s1 - s2, s1
        power = s1 * s1 + s2 * s2 - coeff * s1 * s2
        powers.append(power)
        if stop_at and power > stop_at:
            break
    return powers


def _decode_nibbles(samples: array, start: int, count: int, stride: int, edge: int, coeffs=GOERTZEL_COEFFS):
    """Decode `count` 4-bit nibbles via argmax Goertzel over each note's steady center."""
    # Probe the first 320 steady samples (exact >=1.46x Parseval margin, 2x faster); fall back to full 640 on noise.
    core, probe, nibbles = stride - 2 * edge, min(stride - 2 * edge, N_FAST - 2 * E_FAST), []
    for s0 in range(start + edge, start + count * stride + edge, stride):
        seg = samples[s0 : s0 + probe].tolist()
        # 0.30 * M * sum(x^2) = 60% of Parseval energy bound; no competing bin can reach it, so early-exit is exact.
        thresh = 0.30 * probe * _SUMPROD(seg, seg)
        powers = goertzel_powers(seg, thresh, coeffs)
        if probe < core and powers[-1] <= thresh:
            powers = goertzel_powers(samples[s0 : s0 + core].tolist(), 0.0, coeffs)
        nibbles.append(max(range(len(powers)), key=powers.__getitem__))
    return nibbles


def _min_margin(samples: array, start: int, count: int, stride: int, edge: int, coeffs=GOERTZEL_COEFFS) -> float:
    """Measure the minimum Goertzel winner/runner-up bin ratio across `count` notes."""
    core, ratio = stride - 2 * edge, float("inf")
    for s0 in range(start + edge, start + count * stride + edge, stride):
        ranked = sorted(goertzel_powers(samples[s0 : s0 + core].tolist(), 0.0, coeffs), reverse=True)
        ratio = min(ratio, ranked[0] / ranked[1] if ranked[1] > 0.0 else float("inf"))
    return ratio


def decode_pcm(samples: array, inspect_only: bool = False, key: str | None = None):
    """Demodulate 16-bit PCM samples into (FrameHeader, preview_nibbles, original_bytes).

    Validating the fixed-tempo header and exact expected frame count first
    lets `inspect` decode only the header and 64 preview notes, and rejects
    corrupt/truncated/locked WAVs before any body demodulation.
    """
    if len(samples) < HEADER_FRAMES:
        raise CodecError("truncated", f"audio too short for header ({len(samples)} < {HEADER_FRAMES} frames)")
    header = unpack_header(nibbles_to_bytes(_decode_nibbles(samples, 0, HEADER_NIBBLES, N_FAST, E_FAST)))
    stride, edge = (N_FAST, E_FAST) if header.fast else (N_MUSICAL, E_MUSICAL)
    coeffs, body_count = (LOFI_COEFFS if header.lofi else GOERTZEL_COEFFS), header.payload_len * 2
    if len(samples) != (expected := HEADER_FRAMES + body_count * stride):
        raise CodecError("truncated" if len(samples) < expected else "format", f"frames {len(samples)} != {expected}")
    if inspect_only:
        return header, _decode_nibbles(samples, HEADER_FRAMES, min(64, body_count), stride, edge, coeffs), b""
    if header.locked and not key:
        raise CodecError("locked", "passphrase required (pass --key <passphrase>)")
    body_nibbles = _decode_nibbles(samples, HEADER_FRAMES, body_count, stride, edge, coeffs)
    return header, body_nibbles[:64], unpack_payload(header, nibbles_to_bytes(body_nibbles), key=key)


def _clip_path(path: Path, limit: int = 62) -> str:
    """Middle-ellipsize long paths so every Swiss output row stays <= 80 cols."""
    text, head = str(path), (limit - 3) // 2
    return text if len(text) <= limit else f"{text[:head]}...{text[-(limit - 3 - head):]}"


def _pitch_roll(nibbles: list[int], force_ascii: bool = False) -> str:
    """Render up to 64 payload nibbles as a 1-line UTF-8 or ASCII pitch sparkline."""
    palette = "._-=+*#%" if (force_ascii or "utf" not in (sys.stdout.encoding or "").lower()) else "▁▂▃▄▅▆▇█"
    return "".join(palette[n // 2] for n in nibbles[:64]) if nibbles else "(empty)"


def _show(**fields: str) -> None:
    """Print aligned Swiss key-value rows (10-char key + 1-space gutter, <= 80 cols)."""
    for key, value in fields.items():
        print(f"{key.upper():<10} {value}")


def _resolve_key(key: str | None) -> str | None:
    """Prompt silently via stdlib getpass when `--key -` is passed."""
    if key == "-":
        try:
            key = getpass.getpass("Passphrase: ")
        except (EOFError, OSError) as exc:
            raise CodecError("io", f"could not read passphrase: {exc}") from exc
    if key == "":
        raise CodecError("locked", "passphrase cannot be empty")
    return key


def _read_input_bytes(path: Path) -> bytes:
    """Read a file or stdin ('-') while rejecting directories and > 64 KB fast."""
    try:
        if str(path) == "-":
            data = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        elif path.is_dir():
            raise CodecError("io", f"path is a directory, not a file: {path}")
        elif (size := path.stat().st_size) > MAX_INPUT_BYTES:
            raise CodecError("limit", f"input exceeds {MAX_INPUT_BYTES} byte cap ({size} bytes)")
        else:
            data = path.read_bytes()
    except OSError as exc:
        raise CodecError("io", f"could not read {path}: {exc}") from exc
    if len(data) > MAX_INPUT_BYTES:
        raise CodecError("limit", f"input exceeds {MAX_INPUT_BYTES} byte cap (>{MAX_INPUT_BYTES} bytes)")
    return data


def _write_output_bytes(path: Path, data: bytes) -> None:
    """Write fully verified output bytes in one shot (never before validation passes)."""
    try:
        path.write_bytes(data)
    except OSError as exc:
        raise CodecError("io", f"could not write {path}: {exc}") from exc


def _mode_label(hdr: FrameHeader, auto: bool = False) -> str:
    """Format tempo, mood, and lock status cleanly within 80 columns."""
    detail = "auto-detected" if auto else f"{22 if hdr.fast else 50} ms/note"
    mood, lock = ("lofi" if hdr.lofi else "bright"), ("locked" if hdr.locked else "open")
    return f"{'fast' if hdr.fast else 'musical'} ({detail}), {mood}, {lock}"


def _cmd_encode(args: argparse.Namespace) -> None:
    """Encode a local file, stdin ('-'), or inline -t text into a pentatonic .wav melody."""
    if (args.input is None) == (args.text is None):
        raise CodecError("format", "provide either an input file path, '-', or -t/--text")
    data = args.text.encode("utf-8") if args.text is not None else _read_input_bytes(args.input)
    label = "text" if args.text is not None else ("stdin" if str(args.input) == "-" else "")
    src = f"<{label}> ({len(data)} B)" if label else _clip_path(args.input)
    hdr, body_nibbles, pcm = encode_pcm(data, fast=args.fast, lofi=args.mood == "lofi", key=_resolve_key(args.key))
    write_wav_pcm(args.output, pcm)
    _show(action="encode", input=src, output=_clip_path(args.output), mode=_mode_label(hdr),
          encoding=f"{'zlib' if hdr.compressed else 'raw'} ({hdr.orig_len} B -> {hdr.payload_len} B)",
          audio=f"{HEADER_NIBBLES + hdr.payload_len * 2} notes, {(len(pcm) // 2) / SAMPLE_RATE:.2f} s, 16 kHz mono",
          crc32=f"{hdr.crc32:08x}", sha256=hashlib.sha256(data).hexdigest(), roll=_pitch_roll(body_nibbles, args.ascii))


def _cmd_decode(args: argparse.Namespace) -> None:
    """Decode a bytesong .wav back into a file or print UTF-8 text to stdout."""
    hdr, _, data = decode_pcm(read_wav_pcm(args.wav), key=_resolve_key(args.key))
    if args.output is None:
        try:
            print(data.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise CodecError("format", "decoded bytes are not valid UTF-8; pass -o <file>") from exc
        return
    _write_output_bytes(args.output, data)
    _show(action="decode", input=_clip_path(args.wav), output=_clip_path(args.output), mode=_mode_label(hdr, auto=True),
          encoding=f"{'zlib' if hdr.compressed else 'raw'} ({hdr.payload_len} B -> {hdr.orig_len} B)",
          crc32=f"{hdr.crc32:08x} (verified)", sha256=hashlib.sha256(data).hexdigest())


def _cmd_verify(args: argparse.Namespace) -> None:
    """Verify a bytesong .wav decodes bit-for-bit identically to an original file."""
    original = _read_input_bytes(args.input)
    hdr, _, recovered = decode_pcm(read_wav_pcm(args.wav), key=_resolve_key(args.key))
    orig_sha, rec_sha = hashlib.sha256(original).hexdigest(), hashlib.sha256(recovered).hexdigest()
    if recovered != original:
        raise CodecError("mismatch", f"decoded bytes differ ({orig_sha[:12]} != {rec_sha[:12]})")
    _show(action="verify", input=_clip_path(args.input), audio=_clip_path(args.wav), status="OK (verified)",
          bytes=f"{hdr.orig_len} B ({'zlib' if hdr.compressed else 'raw'} payload {hdr.payload_len} B)",
          crc32=f"{hdr.crc32:08x}", sha256=orig_sha)


def _cmd_inspect(args: argparse.Namespace) -> None:
    """Inspect bytesong .wav metadata, Goertzel margin, and pitch roll read-only."""
    samples = read_wav_pcm(args.wav)
    hdr, preview, _ = decode_pcm(samples, inspect_only=True)
    stride, edge = (N_FAST, E_FAST) if hdr.fast else (N_MUSICAL, E_MUSICAL)
    coeffs = LOFI_COEFFS if hdr.lofi else GOERTZEL_COEFFS
    hdr_r = _min_margin(samples, 0, HEADER_NIBBLES, N_FAST, E_FAST)
    body_r = _min_margin(samples, HEADER_FRAMES, len(preview), stride, edge, coeffs) if preview else hdr_r
    h_s, b_s, m_s = (">9999" if r >= 9999 else f"{r:.1f}" for r in (hdr_r, body_r, min(hdr_r, body_r)))
    detail, body_notes = (f"hdr {h_s}:1, body {b_s}:1" if preview else f"hdr {h_s}:1"), hdr.payload_len * 2
    _show(action="inspect", input=_clip_path(args.wav), mode=_mode_label(hdr),
          encoding=f"{'zlib' if hdr.compressed else 'raw'} (orig {hdr.orig_len} B, payload {hdr.payload_len} B)",
          notes=f"{HEADER_NIBBLES + body_notes} ({HEADER_NIBBLES} header + {body_notes} body)",
          duration=f"{len(samples) / SAMPLE_RATE:.2f} s ({len(samples)} frames @ 16 kHz)",
          margin=f"{m_s}:1 min ({detail}; {HEADER_NIBBLES + len(preview)} notes)",
          crc32=f"{hdr.crc32:08x}", roll=_pitch_roll(preview, args.ascii))


def build_parser() -> argparse.ArgumentParser:
    """Build POSIX subcommand CLI grammar for encode, decode, verify, and inspect."""
    parser = argparse.ArgumentParser(prog="bytesong", description="Encode files or text into pentatonic .wav melodies.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_enc = sub.add_parser("encode", help="encode a file, stdin ('-'), or -t text into a .wav melody")
    p_enc.add_argument("input", nargs="?", type=Path, help="input file path or '-' for stdin (0..64 KB)")
    p_enc.add_argument("-t", "--text", help="inline UTF-8 message (musical postcard)")
    p_enc.add_argument("-o", "--output", type=Path, required=True, help="output .wav path")
    p_enc.add_argument("--fast", action="store_true", help="22 ms/note rapid arpeggio tempo")
    p_enc.add_argument("--mood", choices=("bright", "lofi"), default="bright", help="scale mood")
    p_dec = sub.add_parser("decode", help="decode a bytesong .wav into a file or stdout text")
    p_dec.add_argument("-o", "--output", type=Path, help="restored file path (omit for UTF-8 stdout)")
    p_ver = sub.add_parser("verify", help="verify a .wav matches the original file bit-for-bit")
    p_ver.add_argument("input", type=Path, help="original file path")
    p_ins = sub.add_parser("inspect", help="inspect .wav metadata and pitch roll read-only")
    for p in (p_dec, p_ver, p_ins):
        p.add_argument("wav", type=Path, help="bytesong .wav path")
    for p in (p_enc, p_dec, p_ver):
        p.add_argument("--key", help="passphrase for locked audio (or '-' for silent prompt)")
    for p in (p_enc, p_ins):
        p.add_argument("--ascii", action="store_true", help="render pitch roll in plain ASCII")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run CLI with a clean stderr error boundary and zero unhandled tracebacks."""
    args = build_parser().parse_args(argv)
    handlers = {"encode": _cmd_encode, "decode": _cmd_decode, "verify": _cmd_verify, "inspect": _cmd_inspect}
    try:
        handlers[args.command](args)
    except CodecError as exc:
        print(f"bytesong: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
