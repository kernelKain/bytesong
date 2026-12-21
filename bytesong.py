#!/usr/bin/env python3
"""bytesong: zero-dependency pentatonic chiptune acoustic file codec.

Encodes local files, stdin, or inline text (0..64 KB) into playable 16-bit
mono 16 kHz PCM .wav melodies and recovers the original bytes bit-for-bit
from the audio waveform via Goertzel single-bin frequency detection.
"""

import argparse, collections, functools, getpass, hashlib, math, os, shutil, struct, subprocess, sys, time, wave, zlib
from array import array
from math import cos, exp, pi, sin, sqrt
from pathlib import Path

MAGIC, VERSION, HEADER_FMT, HEADER_SIZE, HEADER_NIBBLES = b"BS", 1, ">2sBBIII", 16, 32
FLAG_ZLIB, FLAG_FAST, FLAG_LOFI, FLAG_LOCKED, TAU_SR = 0x01, 0x02, 0x04, 0x08, 2.0 * pi / 16_000
# 8-byte random salt stops identical locked postcards from reusing a keystream;
# 50k PBKDF2-HMAC-SHA256 iterations (~25 ms) balance CLI UX against brute force.
SALT_SIZE, PBKDF2_ITERS, SAMPLE_RATE, MAX_INPUT_BYTES = 8, 50_000, 16_000, 65_536
# Samples per note: --slow 2400 (400 drum attack + 640 Goertzel core + release), --musical 800, --fast 352.
N_SLOW, A_SLOW, C_SLOW, N_MUSICAL, E_MUSICAL, N_FAST, E_FAST = 2400, 400, 640, 800, 80, 352, 16
# The 32 header notes always use the fast tempo, so the decoder learns the body tempo before reading it.
# MAX_WAV_FRAMES lets read_wav_pcm reject absurd files before allocating any PCM memory.
HEADER_FRAMES, MAX_WAV_FRAMES = HEADER_NIBBLES * N_FAST, HEADER_NIBBLES * N_FAST + (MAX_INPUT_BYTES + 8) * 2 * N_SLOW
# Orthogonal k * 25 Hz scales (exact integer cycles in 640 samples; synth sits on the 50 Hz grid).
FREQS = (600, 675, 750, 900, 1000, 1200, 1350, 1500, 1800, 2000, 2400, 2700, 3000, 3600, 4000, 4800)
# Each mood: (melody freqs, Nyquist-safe overtones as (harmonic, weight), ANSI accent rgb, drum kit).
# 8bit uses odd harmonics (3rd, 5th) because that is what makes a square-ish NES pulse sound.
# Drum kit = (kick tail Hz, snare noise share, hat decay in samples): clean pop, dusty lo-fi
# (soft snare, long hat), NES noise-channel snare with a clicky hat, and a deep 808-style synth kick.
MOODS = {
    "bright": (FREQS, ((2, 0.12),), "56;189;248", (45, 0.7, 35)),
    "lofi": ((500,) + FREQS[:-1], ((2, 0.12),), "251;146;60", (40, 0.5, 60)),
    "8bit": (FREQS, ((3, 0.10), (5, 0.05)), "74;222;128", (60, 0.9, 18)),
    "synth": (tuple(50 * k for k in (10, 12, 14, 15, 18, 20, 24, 28, 30, 36, 40, 48, 56, 60, 72, 80)),
              ((2, 0.10),), "232;121;249", (35, 0.6, 50))}
# Musical DNA from orig_crc32: 4 chord progressions of (b1, b2 in 50 Hz units, --slow melody shift) + 4 grooves.
# Chord tones sit on the 50 Hz grid below 500 Hz, so they never land in a melody bin.
PROGS = (((4, 6, 0), (6, 9, 3), (5, 8, 4), (4, 7, 2)), ((5, 8, 4), (4, 7, 2), (4, 6, 0), (6, 9, 3)),
         ((5, 7, 1), (6, 9, 3), (4, 6, 0), (5, 8, 4)), ((4, 6, 0), (3, 7, 5), (4, 8, 3), (5, 9, 2)))
GROOVES, SLOW_DECAYS = ("K.HS.KHS", "K.H.KSH.", "K.HS..KS", "K..HS..H"), (5.0, 3.0, 8.0, 1.5)
# Human names for the same tables, so `play` and `inspect` can say "Lo-Fi Jazz + Boom-Bap" instead of "p3 b1".
DNA_NAMES = ("Pop", "Emotional", "Lo-Fi Jazz", "Dark Synth"), ("Boom-Bap", "4-on-the-Floor", "Breakbeat", "Half-Time")
MOOD_NAMES, MOOD_COEFFS = tuple(MOODS), {m: tuple(2.0 * cos(TAU_SR * f) for f in v[0]) for m, v in MOODS.items()}
_utf = lambda: "utf" in f"{sys.stdout.encoding}".lower()
_SUMPROD = getattr(math, "sumprod", lambda a, b: sum(x * y for x, y in zip(a, b)))
FrameHeader = collections.namedtuple("FrameHeader", "fast compressed mood locked orig_len payload_len crc32 slow")
_sha = lambda d: hashlib.sha256(d).hexdigest()
bytes_to_nibbles = lambda data: [n for b in data for n in (b >> 4, b & 0x0F)]
_hcrc8 = lambda vf, o, p, c: zlib.crc32(MAGIC + bytes([vf]) + struct.pack(">III", o, p, c)) & 0xFF
# Per-tempo geometry: (samples per note, offset to the Goertzel core, core length, notes per chord).
_geom = lambda h: (2400, 400, 640, 8) if h.slow else ((352, 16, 320, 16) if h.fast else (800, 80, 640, 8))
_clip = lambda p, n=62: t if len(t := str(p)) <= n else f"{t[:29]}...{t[-30:]}"
_pal, _rgb = (lambda a: "._-=+*#%" if a else "▁▂▃▄▅▆▇█"), (lambda c: f"\x1b[38;2;{c}m")
_tname = lambda h: "slow" if h.slow else ("fast" if h.fast else "musical")
# Colour only on an interactive UTF-8 terminal; pipes, redirects, and NO_COLOR=1 always get plain text.
_use_ansi = lambda: not os.getenv("NO_COLOR") and sys.stdout.isatty() and _utf()
_pitch_roll = lambda nb: "".join(_pal(not _utf())[n // 2] for n in nb[:64]) if nb else "(empty)"
_le16 = lambda a: (a.byteswap(), a)[1] if sys.byteorder != "little" else a
# Only --slow songs play a drum groove, so only they get a groove name.
_dna = lambda h: DNA_NAMES[0][h.crc32 & 3] + (f" + {DNA_NAMES[1][(h.crc32 >> 2) & 3]}" if h.slow else "")


class CodecError(Exception):
    """Typed codec error carrying a stable CLI error category and message."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(f"{category}: {message}")
        self.category, self.message = category, message


def _check(ok: bool, category: str, message: str) -> None:
    """Raise a typed CodecError when a framing, audio, or CLI invariant fails."""
    if not ok: raise CodecError(category, message)


def nibbles_to_bytes(nibbles: list[int]) -> bytes:
    """Reassemble an even sequence of big-endian 4-bit nibbles into bytes."""
    _check(len(nibbles) % 2 == 0, "corrupt", "odd nibble count cannot form whole bytes")
    return bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles), 2))


def _xor_stream(data: bytes, key: str, salt: bytes) -> bytes:
    """Lock or unlock payload bytes via PBKDF2-HMAC-SHA256 and counter SHA-256."""
    dk = hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, PBKDF2_ITERS)
    return bytes(a ^ b for a, b in zip(data, b"".join(
        hashlib.sha256(dk + i.to_bytes(4, "big")).digest() for i in range((len(data) + 31) // 32))))


def pack_frame(data: bytes, fast=False, key=None, mood="bright", slow=False):
    """Build a 16-byte self-checking header with auto raw/zlib, mood, tempo, and lock."""
    _check((olen := len(data)) <= MAX_INPUT_BYTES, "limit", f"input exceeds {MAX_INPUT_BYTES} B cap ({olen} B)")
    _check(mood in MOODS and not (slow and fast), "format", f"invalid mood/tempo ({mood})")
    # Keep zlib only when it actually shrinks the data, so random files never grow.
    crc, comp = zlib.crc32(data) & 0xFFFFFFFF, zlib.compress(data, level=9)
    z, fast, slow, lkd, idx = len(comp) < olen, bool(fast), bool(slow), bool(key), MOOD_NAMES.index(mood)
    pay = (s := os.urandom(SALT_SIZE)) + _xor_stream(comp if z else data, key, s) if lkd else (comp if z else data)
    # Version nibble: v1 bright/lofi, v2 8bit/synth, +2 for --slow (v3/v4); the low bits carry the flags.
    vf = ((1 + (idx >> 1) + 2 * slow) << 4) | (FLAG_LOCKED * lkd) | (FLAG_LOFI * (idx & 1)) | (FLAG_FAST * fast) | z
    hdr = struct.pack(HEADER_FMT, MAGIC, vf, _hcrc8(vf, olen, len(pay), crc), olen, len(pay), crc)
    return FrameHeader(fast, z, mood, lkd, olen, len(pay), crc, slow), hdr, pay


def unpack_header(header_bytes: bytes) -> FrameHeader:
    """Validate and decode the 16-byte binary header (v1..v4) before body audio."""
    _check(len(header_bytes) == HEADER_SIZE, "truncated", f"expected {HEADER_SIZE}-byte header")
    magic, vf, crc8, olen, plen, crc = struct.unpack(HEADER_FMT, header_bytes)
    _check(magic == MAGIC and (ver := vf >> 4) in (1, 2, 3, 4) and crc8 == _hcrc8(vf, olen, plen, crc),
           "format", "not a valid bytesong v1..v4 header")
    fast, z, lkd, slow = *(bool(vf & f) for f in (FLAG_FAST, FLAG_ZLIB, FLAG_LOCKED)), ver > 2
    # Length sanity before any decompression: payload can never exceed the original (+ salt when locked).
    _check(not (slow and fast) and olen <= MAX_INPUT_BYTES and SALT_SIZE * lkd <= plen <= olen + SALT_SIZE * lkd
           and (z or plen == olen + SALT_SIZE * lkd), "format", "header lengths or flags are inconsistent")
    return FrameHeader(fast, z, MOOD_NAMES[((ver - 1) & 1) * 2 + bool(vf & FLAG_LOFI)], lkd, olen, plen, crc, slow)


def unpack_payload(hdr: FrameHeader, pay: bytes, key: str | None = None) -> bytes:
    """Decode and CRC32-verify the payload using bounded zlib decompression."""
    _check(len(pay) == hdr.payload_len, "truncated", f"expected {hdr.payload_len} payload bytes")
    _check(not hdr.locked or bool(key), "locked", "passphrase required (pass --key <passphrase>)")
    raw = _xor_stream(pay[SALT_SIZE:], key, pay[:SALT_SIZE]) if hdr.locked else pay
    if hdr.compressed:
        # Cap output at orig_len + 1 bytes so a crafted zlib bomb cannot exhaust memory.
        try:
            raw = (d := zlib.decompressobj()).decompress(raw, hdr.orig_len + 1)
            _check(len(raw) <= hdr.orig_len and not d.unconsumed_tail, "corrupt", "zlib exceeds original len")
            raw += d.flush()
        except zlib.error as exc: raise CodecError("corrupt", f"zlib failed: {exc}") from exc
        _check(d.eof and not d.unused_data and len(raw) == hdr.orig_len, "corrupt", "bad zlib payload")
    _check((zlib.crc32(raw) & 0xFFFFFFFF) == hdr.crc32, "corrupt", f"CRC32 mismatch ({hdr.crc32:08x})")
    return raw


@functools.lru_cache(maxsize=16)
def _drum_buf(kind: str, mood: str = "bright") -> tuple[float, ...]:
    """Synthesize attack-window K/S/H percussion (0..399, strictly outside Goertzel) for a mood's kit."""
    kf, sn, hd = MOODS[mood][3]
    # Kick: a sine whose pitch sweeps from kf + 105 Hz down to kf Hz, the classic electronic "boom".
    if kind == "K": return tuple(9000 * min(1, i / 16) * exp(-i / 140) * (1 - i / A_SLOW) * sin(
        TAU_SR * kf * i + 2 * pi * 0.84 * (1 - exp(-i / 128))) for i in range(A_SLOW))
    if kind not in "SH": return ()
    # Fixed-seed LCG noise: snares and hats sound identical on every run and every machine.
    st = 1337
    ns = [(st := (st * 1103515245 + 12345) & 0x7FFFFFFF) / 1073741824.0 - 1.0 for _ in range(320)]
    if kind == "S": return tuple(5500*min(1, i/8)*exp(-i/75)*(sn*ns[i]+(1-sn)*sin(pi*i/40)) for i in range(320))
    return tuple(3200 * min(1, i / 4) * exp(-i / hd) * 0.5 * (ns[i] - (ns[i - 1] if i else 0)) for i in range(160))


@functools.lru_cache(maxsize=160)
def _note_table(n: int, e: int, dyad=(0, 0), mood="bright", drum=".", gain=1.0) -> tuple[bytes, ...]:
    """Precompute 16 raised-cosine / ADSR note PCM buffers for O(N) multi-mood synthesis."""
    (freqs, harms, _, _), dec, t, is_s = MOODS[mood], SLOW_DECAYS[MOOD_NAMES.index(mood)], TAU_SR, n == N_SLOW
    # Every note starts and ends at ~0 (no clicks); --slow holds flat over the core, then a mood-shaped release.
    env = [0.5*(1-cos(pi*i/A_SLOW)) if i < A_SLOW else (1.0 if i < 1040 else exp(-dec*(u := (i-1040)/1360))*(1-u))
           for i in range(n)] if is_s else [0.5*(1-cos(pi*d/e)) if (d := min(i, n-1-i)) < e else 1.0 for i in range(n)]
    # Two-note chord pad (dyad (0, 0) = solo chime) plus the mood's drum hit in the --slow attack window.
    bg, db = [2200.0 * (sin(t * dyad[0] * i) + sin(t * dyad[1] * i)) for i in range(n)], _drum_buf(drum, mood)
    # `gain` scales the whole note: loudness changes, but Goertzel's argmax and Parseval ratios are scale-invariant.
    return tuple(_le16(array("h", (int(round(gain * env[i] * (15500.0 * ((600.0 / f) ** 0.2) * (sin(t * f * i) + sum(
        w * sin(h * t * f * i) for h, w in harms if h * f < 8000)) + bg[i]) + gain * (db[i] if i < len(db) else 0)))
        for i in range(n)))).tobytes() for f in freqs)


def encode_pcm(data: bytes, fast=False, key=None, mood="bright", slow=False):
    """Encode raw bytes into header metadata, body nibbles, and 16-bit mono PCM."""
    hdr, hb, pay = pack_frame(data, fast=fast, key=key, mood=mood, slow=slow)
    s, o, _, cl = _geom(hdr)
    pr, gr, body, nb = PROGS[hdr.crc32 & 3], GROOVES[(hdr.crc32 >> 2) & 3], [], bytes_to_nibbles(pay)
    # The header chime plays over the song's first chord, so the song opens on a pad instead of a bare chirp.
    hp = b"".join(_note_table(N_FAST, E_FAST, (pr[0][0] * 50, pr[0][1] * 50))[n] for n in bytes_to_nibbles(hb))
    for i, n in enumerate(nb):
        b1, b2, shift = pr[(i // cl) & 3]
        # Bar downbeats play at full level, other notes at 0.85x, and the final bar fades to 0.5x as an outro.
        g = round((1.0 if i % cl == 0 else 0.85) * (1 - 0.5 * max(0, i + cl + 1 - len(nb)) / cl), 3)
        tbl = _note_table(s, o, (b1 * 50, b2 * 50), hdr.mood, gr[i & 7] if hdr.slow else ".", g)
        # --slow melody follows the chord ((n + shift) & 15); decode_pcm subtracts the same shift.
        body.append(tbl[(n + shift * hdr.slow) & 15])
    return hdr, nb, hp + b"".join(body)


def write_wav_pcm(path: Path, pcm_bytes: bytes) -> None:
    """Write validated 16-bit mono 16 kHz PCM bytes to a .wav file."""
    try:
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            wav.writeframes(pcm_bytes)
    except OSError as exc: raise CodecError("io", f"could not write {path}: {exc}") from exc


def read_wav_pcm(path: Path) -> array:
    """Validate WAV parameters before allocating PCM memory and return int16 samples."""
    # stdlib wave raises a bare RuntimeError when a chunk size points past the end of the file.
    try:
        with wave.open(str(path), "rb") as wav:
            ch, w, rate, nf, comp, _ = wav.getparams()
            _check((ch, w, rate, comp) == (1, 2, SAMPLE_RATE, "NONE") and nf <= MAX_WAV_FRAMES, "format", "invalid WAV")
            raw = wav.readframes(nf)
    except (wave.Error, EOFError, RuntimeError) as exc: raise CodecError("format", f"invalid WAV file: {exc}") from exc
    except OSError as exc: raise CodecError("io", f"could not read {path}: {exc}") from exc
    _check(len(raw) % 2 == 0 and (len(raw) // 2) >= nf, "truncated", "WAV PCM ended early")
    return _le16(array("h", raw))


def goertzel_powers(segment: list[int], stop_at: float = 0.0, coeffs=MOOD_COEFFS["bright"]) -> list[float]:
    """Compute single-bin Goertzel energy across the 16 scale bins with Parseval early exit."""
    powers: list[float] = []
    for c in coeffs:
        # Two-tap IIR: s0 = x + 2cos(w) * s1 - s2. 16 known bins make this far cheaper than a full FFT.
        s1 = s2 = 0.0
        for x in segment: s1, s2 = x + c * s1 - s2, s1
        powers.append(p := s1 * s1 + s2 * s2 - c * s1 * s2)
        if stop_at and p > stop_at: break
    return powers


def _decode_nibbles(samples, start, count, stride, edge, coeffs=MOOD_COEFFS["bright"], core=0, margins=None):
    """Decode `count` 4-bit nibbles via argmax Goertzel over each note's steady core.

    When a `margins` list is passed, each note is measured over its full core and its
    winner/runner-up energy ratio is appended (used by `inspect` for the MARGIN row).
    """
    c, p, out = core or (stride - 2 * edge), min(core or (stride - 2 * edge), 320), []
    for s0 in range(start + edge, start + count * stride + edge, stride):
        # Parseval early exit: a bin holding > 30% of the probe's energy can only be the winner.
        pw = goertzel_powers(seg := samples[s0 : s0 + p].tolist(), th := 0.30 * p * _SUMPROD(seg, seg), coeffs)
        if margins is not None or (p < c and pw[-1] <= th):
            pw = goertzel_powers(samples[s0 : s0 + c].tolist(), 0.0, coeffs)
        out.append(max(range(len(pw)), key=pw.__getitem__))
        if margins is not None:
            margins.append(r[-1] / r[-2] if (r := sorted(pw))[-2] > 0 else float("inf"))
    return out


def decode_pcm(samples: array, inspect_only: bool = False, key: str | None = None):
    """Demodulate 16-bit PCM samples into (FrameHeader, preview_nibbles, original_bytes)."""
    _check(len(samples) >= HEADER_FRAMES, "truncated", f"audio too short ({len(samples)} < {HEADER_FRAMES} frames)")
    hdr = unpack_header(nibbles_to_bytes(_decode_nibbles(samples, 0, HEADER_NIBBLES, N_FAST, E_FAST)))
    st, off, core, cl = _geom(hdr)
    coeffs, bn, exp = MOOD_COEFFS[hdr.mood], hdr.payload_len * 2, HEADER_FRAMES + hdr.payload_len * 2 * st
    _check(len(samples) == exp, "truncated" if len(samples) < exp else "format", f"frames {len(samples)} != {exp}")
    if inspect_only: return hdr, _decode_nibbles(samples, HEADER_FRAMES, min(64, bn), st, off, coeffs, core), b""
    _check(not hdr.locked or bool(key), "locked", "passphrase required (pass --key <passphrase>)")
    nibs = _decode_nibbles(samples, HEADER_FRAMES, bn, st, off, coeffs, core)
    if hdr.slow: nibs = [(n - PROGS[hdr.crc32 & 3][(i // cl) & 3][2]) & 15 for i, n in enumerate(nibs)]
    return hdr, nibs[:64], unpack_payload(hdr, nibbles_to_bytes(nibs), key=key)


def _box(title: str, rgb: str, rows: list[str], ansi: bool, w: int = 78) -> str:
    """Render a <=80-col 24-bit ANSI rounded box on TTY or plain ASCII box when piped."""
    ac, rst, (tl, tr, bl, br, hz, vt) = (_rgb(rgb), "\x1b[0m", "╭╮╰╯─│") if ansi else ("", "", "++++-|")
    return "\n".join((f"{ac}{tl}{hz} {title} {hz * max(1, w - 5 - len(title))}{tr}{rst}",
                      *(f"{ac}{vt}{rst} {r} {ac}{vt}{rst}" for r in rows), f"{ac}{bl}{hz * (w - 2)}{br}{rst}"))


def _show(h: FrameHeader, action: str, auto: bool = False, **fields: str) -> None:
    """Print an ACTION/MODE-led result card: 24-bit ANSI box on a TTY, plain <=80-col Swiss rows when piped."""
    tempo = "auto-detected" if auto else f"{150 if h.slow else 22 if h.fast else 50} ms/note"
    fields = {"action": action, "mode": f"{_tname(h)} ({tempo}), {h.mood}, {('open', 'locked')[h.locked]}", **fields}
    if not _use_ansi(): return print("\n".join(f"{k.upper():<10} {v}" for k, v in fields.items()))
    rgb, dim, fg, rst = MOODS[h.mood][2], _rgb("148;163;184"), _rgb("241;245;249"), "\x1b[0m"
    print(_box(f"bytesong · {action} · {h.mood}", rgb, [
        f"{dim}{k.upper():<10}{rst} {_rgb(rgb) if k in ('roll', 'status') else fg}"
        f"{(v if len(v) <= 63 else v[:60] + '...'):<63}{rst}" for k, v in fields.items()], True))


def _resolve_key(key: str | None) -> str | None:
    """Prompt silently via stdlib getpass when `--key -` is passed."""
    # `--key -` keeps the passphrase out of shell history and `ps` output.
    if key == "-":
        try: key = getpass.getpass("Passphrase: ")
        except (EOFError, OSError) as exc: raise CodecError("io", f"could not read passphrase: {exc}") from exc
    _check(key != "", "locked", "passphrase cannot be empty")
    return key


def _read_in(path: Path) -> bytes:
    """Read a file or stdin ('-') while rejecting directories and > 64 KB fast."""
    try:
        if str(path) != "-":
            _check(not path.is_dir(), "io", f"path is a directory: {path}")
            _check((sz := path.stat().st_size) <= MAX_INPUT_BYTES, "limit", f"exceeds {MAX_INPUT_BYTES} B ({sz} B)")
        # Reading one byte past the cap is enough to detect an oversized stdin stream.
        data = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1) if str(path) == "-" else path.read_bytes()
    except OSError as exc: raise CodecError("io", f"could not read {path}: {exc}") from exc
    _check(len(data) <= MAX_INPUT_BYTES, "limit", f"input exceeds {MAX_INPUT_BYTES} byte cap")
    return data


def _play_wav(path: Path, no_audio: bool = False) -> None:
    """Render a live 20 FPS 16-bar Goertzel beat visualizer synced to OS audio playback."""
    hdr, _, _ = decode_pcm(samples := read_wav_pcm(path), inspect_only=True)
    # V1 karaoke: an open song types out its own decoded message as it plays (control bytes become spaces, so
    # binary payloads cannot drive the terminal). Locked songs are only inspected: their bytes are never decoded.
    lyr = "".join(c if c.isprintable() else " " for c in decode_pcm(samples, hdr.locked)[2].decode("utf-8", "replace"))
    dur, (st, off, core, cl), (freqs, _, rgb, _) = len(samples) / SAMPLE_RATE, _geom(hdr), MOODS[hdr.mood]
    pr, gr, ansi, tty = PROGS[hdr.crc32 & 3], GROOVES[(hdr.crc32 >> 2) & 3], _use_ansi(), sys.stdout.isatty()
    # macOS, PipeWire, ALSA, FFmpeg, then Windows: a child Python plays it with stdlib winsound, so Ctrl+C or the
    # end of the visualizer stops Windows audio the same way (proc.terminate) as every other player.
    pls = (("afplay",), ("pw-play",), ("aplay", "-q"), ("ffplay", "-nodisp", "-autoexit"), *[(sys.executable, "-c",
           "import sys, winsound as w; w.PlaySound(sys.argv[1], w.SND_FILENAME)")] * (os.name == "nt"))
    cmd = next(([c, *f, str(path)] for c, *f in pls if tty and not no_audio and shutil.which(c)), None)
    try: proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if cmd else None
    except OSError: proc = None
    f1, f0, b1, b0, sep, pal, aud = *("█░●○·" if ansi else "#-*.|"), _pal(not ansi), "audio" if proc else "silent"
    gc, _c = (_rgb("100;116;139"), _rgb(rgb), _rgb("250;204;21")), (lambda c, s: f"{c}{s}\x1b[0m" if ansi else s)
    pre, gv = f"bytesong play {sep} {hdr.mood} ({_tname(hdr)}) {sep}", f"GROOVE {gr}" if hdr.slow else "4-beat"
    # `hist` remembers the pitch heard on each note so far; the NOTE row draws it as a scrolling melody line.
    dna, t0, drawn, hist = _dna(hdr), time.monotonic(), False, {}
    try:
        if ansi: print("\x1b[?25l", end="", flush=True)
        while True:
            t = min(dur, time.monotonic() - t0) if tty else (HEADER_FRAMES / SAMPLE_RATE if hdr.payload_len else 0.0)
            bd = (pos := min(len(samples) - 1, max(0, int(t * SAMPLE_RATE)))) >= HEADER_FRAMES
            ns, no, nc, base = (st, off, core, HEADER_FRAMES) if bd else (N_FAST, E_FAST, 320, 0)
            idx = min(max(0, (hdr.payload_len * 2 if bd else HEADER_NIBBLES) - 1), (pos - base) // ns)
            bar, af, cf = (idx // cl) & 3, freqs if bd else FREQS, MOOD_COEFFS[hdr.mood if bd else "bright"]
            chord, hit = f"{pr[bar][0]*50}+{pr[bar][1]*50}Hz" if bd else "HDR", "K."[bool(idx % 4)]
            hit = gr[idx & 7] if hdr.slow and bd else hit
            pw = goertzel_powers(samples[base + idx * ns + no : base + idx * ns + no + nc].tolist(), 0.0, cf)
            pk, wi = sqrt(max(pw)) or 1.0, max(range(16), key=pw.__getitem__)
            hist[bd, idx] = wi
            nh = "".join(_c(gc[n // 6], pal[n // 2]) for n in [*hist.values()][-66:]) + " " * max(0, 66 - len(hist))
            bars = " ".join(_c(gc[v // 3], pal[v]) for p in pw for v in (min(7, int(7.99 * sqrt(max(p, 0)) / pk)),))
            pads = " ".join(_c(_rgb(c), f"[{n}]") if hit == n[0] else _c(gc[0], f"[{n.lower()}]")
                            for n, c in (("KICK", rgb), ("SNARE", "251;191;36"), ("HAT", "125;211;252")))
            s1, fill = f"{af[wi]:4d} Hz  #{idx:04d} [{aud}]", round((pct := min(1.0, t / dur) if dur else 1.0) * 28)
            title = f"{pre} {chord} {sep} {dna if hdr.slow else 'BEAT ' + (b1 if hit in 'KS' else b0)}"
            s3 = f"PROG  [{f1 * fill + f0 * (28 - fill)}]  {t:04.1f}s / {dur:04.1f}s  {int(pct * 100):3d}%"
            kar = "[locked]" if hdr.locked else lyr[: len(lyr) * (idx + 1) // max(1, 2 * hdr.payload_len) * bd][-64:]
            print(("\x1b[7A" if drawn else "") + _box(title, rgb, [f"SPEC  {bars}  {s1:<33}", f"NOTE  {nh}",
                  f"BEAT  {pads}   CHORD {chord:<9}  {gv:<26}", f"{s3:<72}", f"TEXT  {kar:<66}"], ansi, 76), flush=True)
            if not tty or t >= dur: break
            drawn, _ = True, time.sleep(min(0.05, dur - t))
    except KeyboardInterrupt: pass
    finally:
        if ansi: print("\x1b[?25h", end="", flush=True)
        if proc and proc.poll() is None: proc.terminate()


def _demo(pick: str | None, no_audio: bool = False) -> None:
    """List curated examples/*.wav and play a chosen track by number or name."""
    _check(bool(ws := sorted((Path(__file__).resolve().parent / "examples").glob("*.wav"))), "io", "no examples")
    if not pick:
        print(_box("bytesong demo | run: bytesong demo <num|name>", "56;189;248", [
            f" {i:2d}. {w.name[:24]:<24} {h.mood:<7} {_tname(h):<8} {len(s)/16000:5.1f}s {'[locked]'*h.locked:<18}"
        for i, w in enumerate(ws, 1) for s in (read_wav_pcm(w),) for h in (decode_pcm(s, 1)[0],)], _use_ansi(), 76))
        try: pick = input("Play # or name (Enter=quit): ").strip() if sys.stdin.isatty() and sys.stdout.isatty() else ""
        except (EOFError, KeyboardInterrupt): return
        if not pick: return
    t = ws[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(ws) else next(
        (w for w in ws if pick.lower() in w.name.lower()), None)
    _check(t is not None, "io", f"no example matching {pick!r} (run 'bytesong demo')")
    _play_wav(t, no_audio)


def build_parser() -> argparse.ArgumentParser:
    """Build POSIX subcommand CLI grammar for encode, decode, verify, inspect, play, and demo."""
    p = argparse.ArgumentParser(prog="bytesong", description="Encode files or text into chiptune .wav melodies.")
    sub = p.add_subparsers(dest="command", required=True)
    pe, pd, pv, pi, pp = (sub.add_parser(k, aliases=[k[0]]) for k in ("encode", "decode", "verify", "inspect", "play"))
    pm = sub.add_parser("demo")
    for sp, args, kw in (
        (pe, ("input",), {"nargs": "?", "type": Path}), (pe, ("-t", "--text"), {}), (pv, ("input",), {"type": Path}),
        (pe, ("--mood",), {"choices": MOOD_NAMES, "default": "bright"}), (pm, ("pick",), {"nargs": "?"}),
        *((s, ("-o", "--output"), {"type": Path}) for s in (pe, pd)), *((s, ("--key",), {}) for s in (pe, pd, pv)),
        *((s, ("wav",), {"type": Path}) for s in (pd, pv, pi, pp)),
        *((s, (f,), {"action": "store_true"}) for s, f in ((pe, "--slow"), (pe, "--fast"), (pe, "--play"),
          (pp, "--no-audio"), (pm, "--no-audio"))),
    ): sp.add_argument(*args, **kw)
    return p


def main(argv: list[str] | None = None) -> int:
    """Run CLI with a clean stderr error boundary and zero unhandled tracebacks."""
    a, e0 = build_parser().parse_args(argv), lambda h: "zlib" if h.compressed else "raw"
    enc = lambda h, r=0: f"{e0(h)} ({h.payload_len if r else h.orig_len} B -> {h.orig_len if r else h.payload_len} B)"
    try:
        if a.command[0] == "e":
            _check((a.input is None) == (t := a.text is not None), "format", "pass input path, '-', or -t/--text")
            data, tag = (a.text.encode() if t else _read_in(a.input)), ("text" if t else "stdin"*(str(a.input)=="-"))
            # The default output must never overwrite the input: `e song.wav` writes song.bytesong.wav.
            ext = ".bytesong.wav" if a.input and a.input.suffix.lower() == ".wav" else ".wav"
            out = a.output or (Path("postcard.wav") if tag else a.input.with_suffix(ext))
            h, nb, pcm = encode_pcm(data, a.fast, _resolve_key(a.key), a.mood, a.slow or (t and not a.fast))
            write_wav_pcm(out, pcm)
            _show(h, "encode", input=f"<{tag}> ({len(data)} B)" if tag else _clip(a.input), output=_clip(out),
                  encoding=enc(h), audio=f"{32 + len(nb)} notes, {len(pcm) / 2 / SAMPLE_RATE:.2f} s, 16 kHz mono",
                  crc32=f"{h.crc32:08x}", sha256=_sha(data), roll=_pitch_roll(nb))
            if a.play: _play_wav(out)
        elif a.command in ("d", "decode"):
            h, _, data = decode_pcm(read_wav_pcm(a.wav), key=_resolve_key(a.key))
            if not (out := a.output):
                # Flush now so a closed pipe (`| head`) surfaces here as BrokenPipeError, not at interpreter exit.
                try: return print(data.decode("utf-8"), flush=True) or 0
                except UnicodeDecodeError as e: raise CodecError("format", "not valid UTF-8; pass -o <file>") from e
            try: out.write_bytes(data)
            except OSError as e: raise CodecError("io", f"could not write {out}: {e}") from e
            _show(h, "decode", True, input=_clip(a.wav), output=_clip(out), encoding=enc(h, 1),
                  crc32=f"{h.crc32:08x} (verified)", sha256=_sha(data))
        elif a.command[0] == "v":
            orig, (h, _, rec) = _read_in(a.input), decode_pcm(read_wav_pcm(a.wav), key=_resolve_key(a.key))
            _check(rec == orig, "mismatch", f"decoded bytes differ ({(s0 := _sha(orig))[:12]} != {_sha(rec)[:12]})")
            _show(h, "verify", input=_clip(a.input), audio=_clip(a.wav), status="OK (verified)",
                  bytes=f"{h.orig_len} B ({e0(h)} payload {h.payload_len} B)", crc32=f"{h.crc32:08x}", sha256=s0)
        elif a.command[0] == "i":
            h, prev, _, nf = *decode_pcm(s := read_wav_pcm(a.wav), inspect_only=True), len(s)
            (st, off, core, _), bn, hm, bm = _geom(h), h.payload_len * 2, [], []
            _decode_nibbles(s, 0, HEADER_NIBBLES, N_FAST, E_FAST, margins=hm)
            _decode_nibbles(s, HEADER_FRAMES, len(prev), st, off, MOOD_COEFFS[h.mood], core, bm)
            hs, bs, ms = (">9999" if r >= 9999 else f"{r:.1f}" for r in (min(hm), min(bm or hm), min(hm + bm)))
            _show(h, "inspect", input=_clip(a.wav), encoding=f"{e0(h)} (orig {h.orig_len} B, payload {bn // 2} B)",
                  notes=f"{32 + bn} (32 header + {bn} body)", duration=f"{nf / 16000:.2f} s ({nf} frames @ 16 kHz)",
                  margin=f"{ms}:1 min (hdr {hs}:1{(', body ' + bs + ':1') if prev else ''}; {32 + len(prev)} notes)",
                  crc32=f"{h.crc32:08x}", dna=_dna(h), roll=_pitch_roll(prev))
        elif a.command[0] == "p": _play_wav(a.wav, a.no_audio)
        else: _demo(a.pick, a.no_audio)
    except CodecError as exc: return print(f"bytesong: error: {exc}", file=sys.stderr) or 1
    # Ctrl+C (e.g. at the passphrase prompt): no traceback, conventional 128 + SIGINT exit code.
    except KeyboardInterrupt: return 130
    except BrokenPipeError:
        # The reader closed the pipe early (`bytesong d song.wav | head`): point stdout at devnull and exit quietly.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    return 0


if __name__ == "__main__": raise SystemExit(main())
