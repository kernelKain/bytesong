#!/usr/bin/env python3
"""bytesong: zero-dependency pentatonic chiptune acoustic file codec.

Encodes local files, stdin, or inline text (0..64 KB) into playable 16-bit
mono 16 kHz PCM .wav melodies and recovers the original bytes bit-for-bit
from the audio waveform via Goertzel single-bin frequency detection.
"""

import argparse, collections, functools, getpass, hashlib, math, os, struct, sys, wave, zlib
from array import array
from pathlib import Path

MAGIC, VERSION, HEADER_FMT, HEADER_SIZE, HEADER_NIBBLES = b"BS", 1, ">2sBBIII", 16, 32
FLAG_ZLIB, FLAG_FAST, FLAG_LOFI, FLAG_LOCKED = 0x01, 0x02, 0x04, 0x08
# 8-byte random salt stops identical locked postcards from reusing a keystream;
# 50k PBKDF2-HMAC-SHA256 iterations (~25 ms) balance CLI UX against brute force.
SALT_SIZE, PBKDF2_ITERS, SAMPLE_RATE, MAX_INPUT_BYTES = 8, 50_000, 16_000, 65_536
N_MUSICAL, E_MUSICAL, N_FAST, E_FAST, HEADER_FRAMES = 800, 80, 352, 16, 32 * 352
MAX_WAV_FRAMES = HEADER_FRAMES + (MAX_INPUT_BYTES + SALT_SIZE) * 2 * N_MUSICAL
# Orthogonal k * 25 Hz scales (exact integer cycles in 640 samples; synth sits on the 50 Hz grid).
FREQS = (600, 675, 750, 900, 1000, 1200, 1350, 1500, 1800, 2000, 2400, 2700, 3000, 3600, 4000, 4800)
LOFI_FREQS, BASS_FREQS, LOFI_BASS = (500,) + FREQS[:-1], (300, 450, 250, 400), (250, 200, 300, 450)
SYNTH_FREQS = (500, 600, 700, 750, 900, 1000, 1200, 1400, 1500, 1800, 2000, 2400, 2800, 3000, 3600, 4000)
# Each mood: (melody_freqs, 4-chord_bass_freqs, nyquist_safe_harmonics, 100Hz_kick_beats_mod_4).
MOODS = {
    "bright": (FREQS, BASS_FREQS, ((2, 0.12),), ()),
    "lofi": (LOFI_FREQS, LOFI_BASS, ((2, 0.12),), ()),
    "8bit": (FREQS, (300, 350, 400, 450), ((3, 0.10), (5, 0.05)), (0, 2)),
    "synth": (SYNTH_FREQS, (200, 250, 300, 350), ((2, 0.10),), (0,)),
}
MOOD_COEFFS = {m: tuple(2.0 * math.cos(2.0 * math.pi * f / SAMPLE_RATE) for f in v[0]) for m, v in MOODS.items()}
MOOD_NAMES, GOERTZEL_COEFFS, LOFI_COEFFS = tuple(MOODS), MOOD_COEFFS["bright"], MOOD_COEFFS["lofi"]
_SUMPROD = getattr(math, "sumprod", lambda a, b: sum(x * y for x, y in zip(a, b)))


class FrameHeader(collections.namedtuple("FrameHeader", "fast compressed mood locked orig_len payload_len crc32")):
    """Decoded 16-byte header metadata (supports v1 bright/lofi and v2 8bit/synth)."""

    @property
    def lofi(self) -> bool: return self.mood == "lofi"


class CodecError(Exception):
    """Typed codec error carrying a stable CLI error category and message."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(f"{category}: {message}")
        self.category, self.message = category, message


def _check(ok: bool, category: str, message: str) -> None:
    """Raise a typed CodecError when a framing, audio, or CLI invariant fails."""
    if not ok: raise CodecError(category, message)


def _header_crc8(vflags: int, orig_len: int, payload_len: int, crc32: int) -> int:
    """Compute 8-bit header checksum so non-bytesong audio fails in < 2 ms."""
    return zlib.crc32(MAGIC + bytes([vflags]) + struct.pack(">III", orig_len, payload_len, crc32)) & 0xFF


def bytes_to_nibbles(data: bytes) -> list[int]:
    """Split each byte into big-endian 4-bit nibbles (high nibble first, 0..15)."""
    return [nibble for byte in data for nibble in (byte >> 4, byte & 0x0F)]


def nibbles_to_bytes(nibbles: list[int]) -> bytes:
    """Reassemble an even sequence of big-endian 4-bit nibbles into bytes."""
    _check(len(nibbles) % 2 == 0, "corrupt", "odd nibble count cannot form whole bytes")
    return bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles), 2))


def _xor_stream(data: bytes, key: str, salt: bytes) -> bytes:
    """Lock or unlock payload bytes via PBKDF2-HMAC-SHA256 and counter SHA-256."""
    dk = hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, PBKDF2_ITERS)
    blocks = (hashlib.sha256(dk + i.to_bytes(4, "big")).digest() for i in range((len(data) + 31) // 32))
    return bytes(a ^ b for a, b in zip(data, b"".join(blocks)))


def pack_frame(data: bytes, fast: bool = False, lofi: bool = False, key: str | None = None, mood: str | None = None):
    """Build a 16-byte self-checking header with auto raw/zlib, mood, and optional lock.

    Keeping raw bytes whenever zlib does not shrink the payload avoids audio
    expansion on already-compressed or random binary inputs. Version 1 encodes
    bright/lofi (backward compatible); version 2 encodes 8bit/synth.
    """
    _check((orig_len := len(data)) <= MAX_INPUT_BYTES, "limit", f"input exceeds {MAX_INPUT_BYTES} B cap ({orig_len} B)")
    mood = ("lofi" if lofi else "bright") if mood is None else mood
    _check(mood in MOODS, "format", f"unsupported mood: {mood}")
    crc, comp = zlib.crc32(data) & 0xFFFFFFFF, zlib.compress(data, level=9)
    is_zlib, fast, locked, idx = len(comp) < orig_len, bool(fast), bool(key), MOOD_NAMES.index(mood)
    payload = comp if is_zlib else data
    if locked: payload = (salt := os.urandom(SALT_SIZE)) + _xor_stream(payload, key, salt)
    vflags = ((1 + (idx >> 1)) << 4) | (FLAG_LOCKED * locked) | (FLAG_LOFI * (idx & 1)) | (FLAG_FAST * fast) | is_zlib
    crc8 = _header_crc8(vflags, orig_len, len(payload), crc)
    hdr_bytes = struct.pack(HEADER_FMT, MAGIC, vflags, crc8, orig_len, len(payload), crc)
    return FrameHeader(fast, is_zlib, mood, locked, orig_len, len(payload), crc), hdr_bytes, payload


def unpack_header(header_bytes: bytes) -> FrameHeader:
    """Validate and decode the 16-byte binary header (v1 or v2) before body audio."""
    _check(len(header_bytes) == HEADER_SIZE, "truncated", f"expected {HEADER_SIZE}-byte header")
    magic, vflags, crc8, orig_len, payload_len, crc = struct.unpack(HEADER_FMT, header_bytes)
    _check(magic == MAGIC and (ver := vflags >> 4) in (1, 2), "format", "not a supported bytesong v1/v2 audio stream")
    _check(crc8 == _header_crc8(vflags, orig_len, payload_len, crc), "format", "header checksum mismatch")
    is_fast, is_zlib, is_locked = (bool(vflags & f) for f in (FLAG_FAST, FLAG_ZLIB, FLAG_LOCKED))
    mood = MOOD_NAMES[(ver - 1) * 2 + bool(vflags & FLAG_LOFI)]
    pad, max_pay = SALT_SIZE * is_locked, orig_len + SALT_SIZE * is_locked
    valid_lens = orig_len <= MAX_INPUT_BYTES and pad <= payload_len <= max_pay and (is_zlib or payload_len == max_pay)
    _check(valid_lens, "format", "header lengths exceed limit or are inconsistent")
    return FrameHeader(is_fast, is_zlib, mood, is_locked, orig_len, payload_len, crc)


def unpack_payload(header: FrameHeader, payload: bytes, key: str | None = None) -> bytes:
    """Decode and CRC32-verify the payload using bounded zlib decompression.

    Bounding `decomp.decompress(payload, orig_len + 1)` and rejecting before
    `flush()` stops crafted zip-bombs from expanding beyond 65,537 B in RAM.
    """
    _check(len(payload) == header.payload_len, "truncated", f"expected {header.payload_len} payload bytes")
    _check(not header.locked or bool(key), "locked", "passphrase required (pass --key <passphrase>)")
    raw = _xor_stream(payload[SALT_SIZE:], key, payload[:SALT_SIZE]) if header.locked else payload
    if header.compressed:
        try:
            decomp = zlib.decompressobj()
            raw = decomp.decompress(raw, header.orig_len + 1)
            _check(len(raw) <= header.orig_len and not decomp.unconsumed_tail, "corrupt", "zlib exceeds original len")
            raw += decomp.flush()
        except zlib.error as exc:
            raise CodecError("corrupt", f"zlib decompression failed: {exc}") from exc
        _check(decomp.eof and not decomp.unused_data and len(raw) == header.orig_len, "corrupt", "bad zlib payload")
    _check((zlib.crc32(raw) & 0xFFFFFFFF) == header.crc32, "corrupt", f"CRC32 mismatch (expected {header.crc32:08x})")
    return raw


@functools.lru_cache(maxsize=80)
def _note_table(n: int, e: int, bass: int = 0, mood: str | bool = "bright", kick: bool = False) -> tuple[bytes, ...]:
    """Precompute 16 raised-cosine note PCM buffers for O(N) multi-mood synthesis.

    Outer cosine ramps start and end at 0 to prevent speaker clicks while
    leaving the interior slice unwindowed for zero-crosstalk Goertzel bins.
    Body tables layer Nyquist-safe harmonics, an orthogonal 50 Hz-grid bass,
    and an optional 100 Hz rhythmic kick pulse (0.0 crosstalk in 320/640 bins).
    """
    freqs, _, harms, _ = MOODS[("lofi" if mood else "bright") if isinstance(mood, bool) else mood]
    tau, ba, ka = 2.0 * math.pi / SAMPLE_RATE, 3800.0 * bool(bass), 2400.0 * bool(kick)
    env = [0.5 * (1 - math.cos(math.pi * d / e)) if (d := min(i, n - 1 - i)) < e else 1.0 for i in range(n)]
    # 3800 bass (<500 Hz) + optional 2400 100 Hz kick sit strictly on the 50 Hz grid; peak stays < 22k / 32767.
    bg = [ba * math.sin(tau * bass * i) + ka * math.sin(tau * 100 * i) for i in range(n)]
    notes: list[bytes] = []
    for freq in freqs:
        # 15500 peak with f^-0.2 tilt softens piercing highs; mood harmonics stay strictly below Nyquist (8 kHz).
        amp, ah = 15500.0 * ((600.0 / freq) ** 0.2), [(h, w) for h, w in harms if h * freq < SAMPLE_RATE // 2]
        pcm = array("h", (int(round(env[i] * (amp * (math.sin(tau * freq * i) + sum(
            w * math.sin(h * tau * freq * i) for h, w in ah)) + bg[i]))) for i in range(n)))
        if sys.byteorder != "little": pcm.byteswap()
        notes.append(pcm.tobytes())
    return tuple(notes)


def encode_pcm(data: bytes, fast: bool = False, lofi: bool = False, key: str | None = None, mood: str | None = None):
    """Encode raw bytes into header metadata, body nibbles, and 16-bit mono PCM.

    The 32 header nibbles always use solo bright N_FAST (352 samples) so
    `decode` auto-detects tempo, mood, and lock; body notes layer the mood's
    4-chord bass (every 8/16 notes) and rhythmic 100 Hz kick beats.
    """
    hdr, hdr_bytes, payload = pack_frame(data, fast=fast, lofi=lofi, key=key, mood=mood)
    stride, edge, chord_len = (N_FAST, E_FAST, 16) if fast else (N_MUSICAL, E_MUSICAL, 8)
    _, basses, _, kicks = MOODS[hdr.mood]
    tbl = [(_note_table(stride, edge, bf, hdr.mood), _note_table(stride, edge, bf, hdr.mood, True) if kicks else ())
           for bf in basses]
    nibs = bytes_to_nibbles(payload)
    hdr_pcm = b"".join(_note_table(N_FAST, E_FAST)[n] for n in bytes_to_nibbles(hdr_bytes))
    return hdr, nibs, hdr_pcm + b"".join(tbl[(i // chord_len) & 3][i % 4 in kicks][n] for i, n in enumerate(nibs))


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
            ch, w, rate, nf, comp, _ = wav.getparams()
            _check((ch, w, rate, comp) == (1, 2, SAMPLE_RATE, "NONE") and nf <= MAX_WAV_FRAMES,
                   "format", f"invalid WAV format or size ({rate} Hz {ch}ch, {nf} frames)")
            raw = wav.readframes(nf)
    except (wave.Error, EOFError) as exc:
        raise CodecError("format", f"invalid WAV file: {exc}") from exc
    except OSError as exc:
        raise CodecError("io", f"could not read {path}: {exc}") from exc
    _check(len(raw) % 2 == 0 and (len(raw) // 2) >= nf, "truncated", "WAV PCM ended early")
    samples = array("h", raw)
    if sys.byteorder != "little": samples.byteswap()
    return samples


def goertzel_powers(segment: list[int], stop_at: float = 0.0, coeffs=GOERTZEL_COEFFS) -> list[float]:
    """Compute single-bin Goertzel energy across the 16 scale bins with Parseval early exit.

    When `stop_at > 0`, stops early once a bin captures >60% of the note's
    Parseval energy bound (0.30 * M * sum(x^2)), where no other bin can win.
    """
    powers: list[float] = []
    for c in coeffs:
        s1 = s2 = 0.0
        for x in segment: s1, s2 = x + c * s1 - s2, s1
        powers.append(p := s1 * s1 + s2 * s2 - c * s1 * s2)
        if stop_at and p > stop_at: break
    return powers


def _decode_nibbles(samples: array, start: int, count: int, stride: int, edge: int, coeffs=GOERTZEL_COEFFS):
    """Decode `count` 4-bit nibbles via argmax Goertzel over each note's steady center."""
    # Probe the first 320 steady samples (exact >=1.39x Parseval margin, 2x faster); fall back to full 640 on noise.
    core, probe, nibbles = stride - 2 * edge, min(stride - 2 * edge, N_FAST - 2 * E_FAST), []
    for s0 in range(start + edge, start + count * stride + edge, stride):
        seg = samples[s0 : s0 + probe].tolist()
        # 0.30 * M * sum(x^2) = 60% of Parseval energy bound; no competing bin can reach it, so early-exit is exact.
        thresh = 0.30 * probe * _SUMPROD(seg, seg)
        pw = goertzel_powers(seg, thresh, coeffs)
        if probe < core and pw[-1] <= thresh: pw = goertzel_powers(samples[s0 : s0 + core].tolist(), 0.0, coeffs)
        nibbles.append(max(range(len(pw)), key=pw.__getitem__))
    return nibbles


def _min_margin(samples: array, start: int, count: int, stride: int, edge: int, coeffs=GOERTZEL_COEFFS) -> float:
    """Measure the minimum Goertzel winner/runner-up bin ratio across `count` notes."""
    core, ratio = stride - 2 * edge, float("inf")
    for s0 in range(start + edge, start + count * stride + edge, stride):
        ranked = sorted(goertzel_powers(samples[s0 : s0 + core].tolist(), 0.0, coeffs), reverse=True)
        ratio = min(ratio, ranked[0] / ranked[1] if ranked[1] > 0.0 else float("inf"))
    return ratio


def decode_pcm(samples: array, inspect_only: bool = False, key: str | None = None):
    """Demodulate 16-bit PCM samples into (FrameHeader, preview_nibbles, original_bytes)."""
    _check(len(samples) >= HEADER_FRAMES, "truncated", f"audio too short ({len(samples)} < {HEADER_FRAMES} frames)")
    hdr = unpack_header(nibbles_to_bytes(_decode_nibbles(samples, 0, HEADER_NIBBLES, N_FAST, E_FAST)))
    st, ed = (N_FAST, E_FAST) if hdr.fast else (N_MUSICAL, E_MUSICAL)
    coeffs, body_n = MOOD_COEFFS[hdr.mood], hdr.payload_len * 2
    exp = HEADER_FRAMES + body_n * st
    _check(len(samples) == exp, "truncated" if len(samples) < exp else "format", f"frames {len(samples)} != {exp}")
    if inspect_only: return hdr, _decode_nibbles(samples, HEADER_FRAMES, min(64, body_n), st, ed, coeffs), b""
    _check(not hdr.locked or bool(key), "locked", "passphrase required (pass --key <passphrase>)")
    body_nibs = _decode_nibbles(samples, HEADER_FRAMES, body_n, st, ed, coeffs)
    return hdr, body_nibs[:64], unpack_payload(hdr, nibbles_to_bytes(body_nibs), key=key)


def _clip_path(path: Path, limit: int = 62) -> str:
    """Middle-ellipsize long paths so every Swiss output row stays <= 80 cols."""
    t, h = str(path), (limit - 3) // 2
    return t if len(t) <= limit else f"{t[:h]}...{t[-(limit - 3 - h):]}"


def _pitch_roll(nibbles: list[int], force_ascii: bool = False) -> str:
    """Render up to 64 payload nibbles as a 1-line UTF-8 or ASCII pitch sparkline."""
    palette = "._-=+*#%" if (force_ascii or "utf" not in (sys.stdout.encoding or "").lower()) else "▁▂▃▄▅▆▇█"
    return "".join(palette[n // 2] for n in nibbles[:64]) if nibbles else "(empty)"


def _show(**fields: str) -> None:
    """Print aligned Swiss key-value rows (10-char key + 1-space gutter, <= 80 cols)."""
    for key, value in fields.items(): print(f"{key.upper():<10} {value}")


def _resolve_key(key: str | None) -> str | None:
    """Prompt silently via stdlib getpass when `--key -` is passed."""
    if key == "-":
        try:
            key = getpass.getpass("Passphrase: ")
        except (EOFError, OSError) as exc:
            raise CodecError("io", f"could not read passphrase: {exc}") from exc
    _check(key != "", "locked", "passphrase cannot be empty")
    return key


def _read_input_bytes(path: Path) -> bytes:
    """Read a file or stdin ('-') while rejecting directories and > 64 KB fast."""
    try:
        if str(path) == "-":
            data = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        else:
            _check(not path.is_dir(), "io", f"path is a directory, not a file: {path}")
            _check((sz := path.stat().st_size) <= MAX_INPUT_BYTES, "limit", f"exceeds {MAX_INPUT_BYTES} B ({sz} B)")
            data = path.read_bytes()
    except OSError as exc:
        raise CodecError("io", f"could not read {path}: {exc}") from exc
    _check(len(data) <= MAX_INPUT_BYTES, "limit", f"input exceeds {MAX_INPUT_BYTES} byte cap")
    return data


def _mode_label(hdr: FrameHeader, auto: bool = False) -> str:
    """Format tempo, mood, and lock status cleanly within 80 columns."""
    detail = "auto-detected" if auto else f"{22 if hdr.fast else 50} ms/note"
    return f"{'fast' if hdr.fast else 'musical'} ({detail}), {hdr.mood}, {'locked' if hdr.locked else 'open'}"


def _cmd_encode(args: argparse.Namespace) -> None:
    """Encode a file, stdin ('-'), or inline -t text into a chiptune .wav melody."""
    _check((args.input is None) != (args.text is None), "format", "provide either input path, '-', or -t/--text")
    data = args.text.encode("utf-8") if args.text is not None else _read_input_bytes(args.input)
    is_in = args.text is not None or str(args.input) == "-"
    src = f"<{'text' if args.text is not None else 'stdin'}> ({len(data)} B)" if is_in else _clip_path(args.input)
    hdr, nibs, pcm = encode_pcm(data, fast=args.fast, key=_resolve_key(args.key), mood=args.mood)
    write_wav_pcm(args.output, pcm)
    _show(action="encode", input=src, output=_clip_path(args.output), mode=_mode_label(hdr),
          encoding=f"{'zlib' if hdr.compressed else 'raw'} ({hdr.orig_len} B -> {hdr.payload_len} B)",
          audio=f"{HEADER_NIBBLES + hdr.payload_len * 2} notes, {(len(pcm) // 2) / SAMPLE_RATE:.2f} s, 16 kHz mono",
          crc32=f"{hdr.crc32:08x}", sha256=hashlib.sha256(data).hexdigest(), roll=_pitch_roll(nibs, args.ascii))


def _cmd_decode(args: argparse.Namespace) -> None:
    """Decode a bytesong .wav back into a file or print UTF-8 text to stdout."""
    hdr, _, data = decode_pcm(read_wav_pcm(args.wav), key=_resolve_key(args.key))
    if args.output is None:
        try:
            print(data.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise CodecError("format", "not valid UTF-8; pass -o <file>") from exc
        return
    try:
        args.output.write_bytes(data)
    except OSError as exc:
        raise CodecError("io", f"could not write {args.output}: {exc}") from exc
    _show(action="decode", input=_clip_path(args.wav), output=_clip_path(args.output), mode=_mode_label(hdr, True),
          encoding=f"{'zlib' if hdr.compressed else 'raw'} ({hdr.payload_len} B -> {hdr.orig_len} B)",
          crc32=f"{hdr.crc32:08x} (verified)", sha256=hashlib.sha256(data).hexdigest())


def _cmd_verify(args: argparse.Namespace) -> None:
    """Verify a bytesong .wav decodes bit-for-bit identically to an original file."""
    original = _read_input_bytes(args.input)
    hdr, _, recovered = decode_pcm(read_wav_pcm(args.wav), key=_resolve_key(args.key))
    orig_sha, rec_sha = hashlib.sha256(original).hexdigest(), hashlib.sha256(recovered).hexdigest()
    _check(recovered == original, "mismatch", f"decoded bytes differ ({orig_sha[:12]} != {rec_sha[:12]})")
    _show(action="verify", input=_clip_path(args.input), audio=_clip_path(args.wav), status="OK (verified)",
          bytes=f"{hdr.orig_len} B ({'zlib' if hdr.compressed else 'raw'} payload {hdr.payload_len} B)",
          crc32=f"{hdr.crc32:08x}", sha256=orig_sha)


def _cmd_inspect(args: argparse.Namespace) -> None:
    """Inspect bytesong .wav metadata, Goertzel margin, and pitch roll read-only."""
    samples = read_wav_pcm(args.wav)
    hdr, prev, _ = decode_pcm(samples, inspect_only=True)
    st, ed, bn = (N_FAST, E_FAST, hdr.payload_len * 2) if hdr.fast else (N_MUSICAL, E_MUSICAL, hdr.payload_len * 2)
    hr = _min_margin(samples, 0, HEADER_NIBBLES, N_FAST, E_FAST)
    br = _min_margin(samples, HEADER_FRAMES, len(prev), st, ed, MOOD_COEFFS[hdr.mood]) if prev else hr
    hs, bs, ms = (">9999" if r >= 9999 else f"{r:.1f}" for r in (hr, br, min(hr, br)))
    _show(action="inspect", input=_clip_path(args.wav), mode=_mode_label(hdr),
          encoding=f"{'zlib' if hdr.compressed else 'raw'} (orig {hdr.orig_len} B, payload {hdr.payload_len} B)",
          notes=f"{HEADER_NIBBLES + bn} ({HEADER_NIBBLES} header + {bn} body)",
          duration=f"{len(samples) / SAMPLE_RATE:.2f} s ({len(samples)} frames @ 16 kHz)",
          margin=f"{ms}:1 min (hdr {hs}:1{f', body {bs}:1' if prev else ''}; {HEADER_NIBBLES + len(prev)} notes)",
          crc32=f"{hdr.crc32:08x}", roll=_pitch_roll(prev, args.ascii))


def build_parser() -> argparse.ArgumentParser:
    """Build POSIX subcommand CLI grammar for encode, decode, verify, and inspect."""
    p = argparse.ArgumentParser(prog="bytesong", description="Encode files or text into chiptune .wav melodies.")
    sub = p.add_subparsers(dest="command", required=True)
    pe, pd, pv, pi = (sub.add_parser(k) for k in ("encode", "decode", "verify", "inspect"))
    pe.add_argument("input", nargs="?", type=Path, help="input file or '-' for stdin (0..64 KB)")
    pe.add_argument("-t", "--text", help="inline UTF-8 message (musical postcard)")
    pe.add_argument("-o", "--output", type=Path, required=True, help="output .wav path")
    pe.add_argument("--fast", action="store_true", help="22 ms/note rapid arpeggio tempo")
    pe.add_argument("--mood", choices=MOOD_NAMES, default="bright", help="scale mood")
    pd.add_argument("-o", "--output", type=Path, help="restored file path (omit for UTF-8 stdout)")
    pv.add_argument("input", type=Path, help="original file path")
    for sp in (pd, pv, pi): sp.add_argument("wav", type=Path, help="bytesong .wav path")
    for sp in (pe, pd, pv): sp.add_argument("--key", help="passphrase for locked audio (or '-' to prompt)")
    for sp in (pe, pi): sp.add_argument("--ascii", action="store_true", help="render pitch roll in plain ASCII")
    return p


def main(argv: list[str] | None = None) -> int:
    """Run CLI with a clean stderr error boundary and zero unhandled tracebacks."""
    args = build_parser().parse_args(argv)
    cmds = {"encode": _cmd_encode, "decode": _cmd_decode, "verify": _cmd_verify, "inspect": _cmd_inspect}
    try:
        cmds[args.command](args)
    except CodecError as exc:
        print(f"bytesong: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
