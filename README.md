# bytesong

**Encode any small-to-medium file (`0..64 KB`) into a playable 16-bit mono two-voice pentatonic chiptune `.wav` (melody + chord bassline) and recover the exact original bytes bit-for-bit from the PCM waveform—using zero third-party packages.**

- **Event & Discipline:** Code Olympics — Winter Championship 2026, **Sprint** lane (`<= 300` counted lines, standard library only)
- **Source Footprint:** **`282 / 300`** counted lines in [`bytesong.py`](bytesong.py) (`0` lines over 120 chars; 100% Python 3 standard library)
- **Tests:** `20` offline deterministic `unittest` cases in [`tests/test_bytesong.py`](tests/test_bytesong.py) (free under Sprint rules)

---

## 60-Second Judge Quick Start (Zero `pip install`)

**Prerequisite:** Python `3.10+` (verified on Python `3.14.4`). No virtual environment, packages, API keys, or network access required.

### 1. Self-encode `bytesong.py` into music, listen, and recover it bit-for-bit

```bash
# Encode bytesong.py itself into a playable 16 kHz 16-bit mono pentatonic .wav
python3 bytesong.py encode bytesong.py -o /tmp/bytesong.wav

# Play a few seconds in your local player (optional — pick whichever is installed):
#   Linux: aplay /tmp/bytesong.wav   |   macOS: afplay /tmp/bytesong.wav   |   Any: ffplay -autoexit -t 8 /tmp/bytesong.wav

# Inspect metadata, live Goertzel MARGIN, and 64-note pitch roll read-only (< 0.2 s)
python3 bytesong.py inspect /tmp/bytesong.wav

# Verify the .wav decodes bit-for-bit identically to bytesong.py
python3 bytesong.py verify bytesong.py /tmp/bytesong.wav

# Decode the .wav back into a fresh Python script and execute it
python3 bytesong.py decode /tmp/bytesong.wav -o /tmp/recovered.py
cmp -s bytesong.py /tmp/recovered.py && echo "BIT-FOR-BIT IDENTICAL"
python3 /tmp/recovered.py --help
```

### 2. Run the full 16-case adversarial + Sprint-budget test suite

```bash
python3 -m unittest discover -s tests -v
```

### 3. Verify the official Sprint line count (if `sprint_count.py` is available)

```bash
python3 /path/to/sprint_count.py .
# Expected: 282  bytesong.py  /  282  TOTAL of 300: inside the limit (1 test file not counted)
```

---

## CLI Commands

| Command | Purpose | Flags |
|---|---|---|
| `python3 bytesong.py encode <input> -o <wav>` | Turn a `0..64 KB` file into a click-free pentatonic `.wav` | `--fast` (`22 ms/note` tempo), `--ascii` (plain ASCII pitch roll) |
| `python3 bytesong.py decode <wav> -o <output>` | Demodulate PCM waveform back to exact original bytes (auto-detects tempo & compression) | — |
| `python3 bytesong.py verify <input> <wav>` | Check bit-for-bit match against the original file without writing output | — |
| `python3 bytesong.py inspect <wav>` | Read header, mode, note count, duration, live Goertzel `MARGIN`, `CRC32`, and pitch roll (decodes only the header + first 64 notes) | `--ascii` |

- **Exit codes:** `0` on success, `1` on typed `bytesong: error: <category>: <message>` (`stderr`, zero tracebacks across `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`), `2` on CLI usage errors.
- **Sample `encode` output (`<= 80` cols, zero ANSI escapes):**

```text
ACTION     encode
INPUT      bytesong.py
OUTPUT     /tmp/bytesong.wav
MODE       musical (50 ms/note)
ENCODING   zlib (19802 B -> 6645 B)
AUDIO      13322 notes, 665.20 s, 16 kHz mono
CRC32      d6ac6776
SHA256     8c69845ebcbb62e2b7b1cbf0393b61902cbe57325cde0b0b3d2dbd3db16f5799
ROLL       ▄▅▇▆▆▇▂▇▄▆▄▄▇▆▆▄▅▂▇██▃▂▆▃▁█▄█▃▂██▅▃▁▆▂▂▃▂█▅▆█▆▃▄▂▅▇▄▃██▇▇▄▇▆▂▅▇▅
```

- **Sample `inspect` output** (the `MARGIN` row is measured live from the audio: the smallest winner / runner-up Goertzel energy ratio over the header and the first 64 body notes):

```text
ACTION     inspect
INPUT      /tmp/bytesong.wav
MODE       musical (50 ms/note)
ENCODING   zlib (orig 19802 B, payload 6645 B)
NOTES      13322 (32 header + 13290 body)
DURATION   665.20 s (10643264 frames @ 16 kHz)
MARGIN     21.4:1 min (hdr 21.4:1, body 69.4:1; 96 notes)
CRC32      d6ac6776
ROLL       ▄▅▇▆▆▇▂▇▄▆▄▄▇▆▆▄▅▂▇██▃▂▆▃▁█▄█▃▂██▅▃▁▆▂▂▃▂█▅▆█▆▃▄▂▅▇▄▃██▇▇▄▇▆▂▅▇▅
```

---

## How It Works (Architecture & Main Engineering Decisions)

```mermaid
flowchart LR
    IN["Input File (0..64 KB)"] --> COMP["Auto min(raw, zlib lvl 9)"]
    COMP --> HDR["16-B Header (>2sBBIII: BS, vflags, crc8, orig_len, pay_len, CRC32)"]
    HDR --> NIB["4-Bit Nibbles: 32 hdr @ 352 smp + 2*pay_len body @ 800 or 352 smp"]
    NIB --> SYN["16-Tone Just-Intonation Pentatonic Synth + I-V-vi-IV Bass (16 kHz mono, cosine edges)"]
    SYN --> WAV[".wav File"]
    WAV --> DEM["Center-Slice Goertzel + Parseval Early Exit (hdr 320, body 640 or 320)"]
    DEM --> VAL["Validate magic, crc8, frame count, bounded zlib, CRC32"]
    VAL --> OUT["Restored File (written only after CRC32 pass)"]
```

1. **Zero Steganography — Pure 16-Tone Musical FSK:** Every byte splits into two big-endian 4-bit nibbles (`0..15`), each mapped to a pure sine note in a 3-octave **Just-Intonation Major Pentatonic** scale (`600, 675, 750, 900, 1000, 1200, 1350, 1500, 1800, 2000, 2400, 2700, 3000, 3600, 4000, 4800 Hz`). Test Case 7 (`test_07_acoustic_honesty_dither_and_energy_ratio`) strips all WAV metadata into a fresh file and adds `±2` random integer LSB dither to *every single audio sample*—and still recovers 100% of the bytes bit-for-bit.
2. **Orthogonal `k × 25 Hz` Bins + Raised-Cosine Edges:** Every frequency is an exact integer multiple of `25 Hz`. In `--musical` mode (`800` samples = `50 ms`), the outer `80` samples on each side taper smoothly from `0` via a raised-cosine ramp (eliminating speaker clicks; edge amplitude = `0`), while the decoder analyzes only the unwindowed middle `640` samples (`40 ms = 1 / 25 Hz`). Because every note completes an exact whole number of cycles inside `640` samples, pure-tone crosstalk is `0`; the only energy that leaks into another bin is the deliberate `0.12` warm overtone, which lands on the octave-above bin (measured winner/runner-up energy ratio on the self-encoded `bytesong.py`, including bass: **`69.4 : 1`** in `--musical`, **`20.8 : 1`** in `--fast`, **`21.4 : 1`** in the fixed-tempo header; every ratio stays `>= 10 : 1` even after `±2` LSB dither).
3. **Two-Voice Chiptune: Orthogonal `I–V–vi–IV` Bassline + Warm Timbre:** The 32 header notes play solo like a boot chime. Every body note layers a quiet bass note (`BASS_FREQS = 300, 450, 250, 400 Hz`, amplitude `3800`) that advances one chord every `8` notes (`--musical`) or `16` notes (`--fast`). All four bass pitches are exact multiples of `50 Hz` and sit below the lowest melody tone (`600 Hz`), so each completes a whole number of cycles in both the `640`- and `320`-sample analysis windows: the bass is audible but adds `0` theoretical crosstalk to the 16 melody bins. Melody notes whose octave stays below Nyquist (`2 × f < 8000 Hz`) also get a `0.12` 2nd harmonic for a warmer timbre; the decoder still sees the true note with a large margin because the harmonic holds only `0.12² ≈ 1.4%` of the note's power. Peak PCM amplitude measured `19,635 / 32,767` (a test enforces `<= 24,000`, so no clipping), and the raised-cosine edges are applied to the whole mixed note, so chord changes stay click-free.
4. **Fixed-Tempo Header Rule (Auto-Detecting `--fast` vs `--musical`):** The 16-byte header (`>2sBBIII`, `32` nibbles) is *always* encoded at `N_FAST = 352` samples (`0.704 s`). `decode` reads those 32 notes first, checks magic `"BS"` and `hdr_crc8` in `< 2 ms`, reads `is_fast` and `is_zlib` from `vflags`, and switches automatically to `800` or `352` samples/note for the body.
5. **Auto `zlib`-vs-Raw Selection:** `encode` runs `zlib.compress(data, level=9)` and picks whichever of `compressed` or `raw` is strictly smaller—shrinking code/text by ~65–70% while guaranteeing zero expansion on random or already-compressed binaries.
6. **Parseval-Accelerated Pure-Python Goertzel:** Instead of a full FFT or `NumPy`, `bytesong` runs Goertzel's 2-tap real recurrence (`s0 = x + coeff * s1 - s2`) over the 16 known bins. By Parseval's theorem, a single bin can hold at most half of `M * sum(x^2)`, so the decoder stops scanning as soon as one bin passes `0.30 * M * sum(x^2)` (`> 60%` of that maximum), computed with C-speed `math.sumprod` on Python 3.12+ and a 3.10/3.11 fallback. This shortcut was checked exhaustively for all 16 notes × 4 bass chords in both tempos and for the solo header: the true note always clears the trigger by at least `1.46×`, and no wrong bin ever reaches more than `7.7%` of it, so the shortcut never picks the wrong note and every decode is exact.
7. **Live Acoustic Proof (`inspect` → `MARGIN`):** `inspect` re-measures the full 16-bin Goertzel energies for the header and the first 64 body notes and prints the smallest winner / runner-up ratio, so the separation between the right note and the next-best bin is shown from the actual audio, not asserted.
8. **Defense Against Hostile `.wav` Inputs:**
   - **Pre-allocation WAV guard:** Rejects non-RIFF files, wrong channel/bit-depth/sample-rate, and frame counts exceeding the `64 KB` ceiling before allocating PCM memory.
   - **Zip-bomb cap:** Uses `zlib.decompressobj().decompress(payload, orig_len + 1)` and aborts before `flush()` if `len(raw) > orig_len` or `unconsumed_tail` is non-empty, bounding RAM allocation to `65,537 B`.
   - **Atomic memory-first output:** Never opens `-o <output>` until frame count, decompression, and `CRC32` all pass—leaving zero corrupt partial files on error.

---

## Measured Verification & Honest Limits

| Check | Result (Python `3.14.4`, stdlib only) |
|---|---|
| Sprint line count (`bytesong.py`) | **`282 / 300`** counted lines, `0` lines `> 120` chars, `100%` stdlib imports |
| Full 16-case adversarial + two-voice (`AC-14`) + budget suite (`20` tests) | **20/20 PASS** in `~7.2 s` |
| Self-encode + self-decode (`bytesong.py`, `19,802 B` → `6,645 B` zlib) | **`~3.1 s`** (`--musical`), bit-for-bit identical `SHA-256`, `recovered.py --help` exits `0` |
| Goertzel winner / runner-up bin energy ratio (with bass + overtone) | **`69.4 : 1`** (`--musical` body), **`20.8 : 1`** (`--fast` body), **`21.4 : 1`** (header); `>= 10 : 1` required by a test, also under `±2` LSB dither |
| Click-free note boundaries and headroom (`AC-09`, `AC-14`) | First and last PCM sample of every note table (all 4 bass chords) = `0` (`<= 64`); peak PCM `19,635` on `bytesong.py` (test cap `24,000`) |

**Known limits (by design):**
- **Input size ceiling:** `64 KB` (`65,536 B`) max; larger files fail immediately (`< 0.2 s`) with `error: limit`.
- **Lossless PCM channel only:** Survives WAV metadata stripping and `±2` LSB integer dither, but is **not** designed for lossy audio compression (MP3, AAC, Opus) or noisy speaker-to-microphone air-gap rooms (which require slower 1-bit FSK + forward error correction).
- **Pure-Python decode speed scales with payload, not input size:** a `64 KB` source-code input (compresses to `~7 KB`) decodes in `~3.2 s`; an incompressible `50 KB` random binary takes `~22 s` (`--musical`) or `~11 s` (`--fast`) in pure Python (measured with `±2` LSB dither, Python `3.14.4`).
- **Audio playback:** `bytesong` writes standard `.wav` files and intentionally does not spawn OS audio players.

---

## Repository Layout

```text
bytesong.py            # Complete 282-line stdlib acoustic codec & CLI
tests/test_bytesong.py # 20 deterministic tests (16-case matrix + two-voice AC-14 + AST stdlib/line-budget + perf)
README.md              # This guide
LICENSE                # MIT License
```

---

## AI Usage Disclosure

This project was built solo during the Code Olympics Winter Championship 2026 72-hour window with AI assistance (Antigravity using Gemini 4 and Claude models) for architecture planning, code/test iteration, and documentation review. Every contract, DSP parameter, edge-case test, and line of [`bytesong.py`](bytesong.py) was manually reviewed, executed, and verified by the author, who can explain every component end-to-end.

## License

MIT — see [`LICENSE`](LICENSE).
