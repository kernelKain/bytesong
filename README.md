# bytesong

**Encode any small-to-medium file (`0..64 KB`) into a playable 16-bit mono pentatonic chiptune `.wav` melody and recover the exact original bytes bit-for-bit from the PCM waveform—using zero third-party packages.**

- **Event & Discipline:** Code Olympics — Winter Championship 2026, **Sprint** lane (`<= 300` counted lines, standard library only)
- **Source Footprint:** **`269 / 300`** counted lines in [`bytesong.py`](bytesong.py) (`0` lines over 120 chars; 100% Python 3 standard library)
- **Tests:** `19` offline deterministic `unittest` cases in [`tests/test_bytesong.py`](tests/test_bytesong.py) (free under Sprint rules)

---

## 60-Second Judge Quick Start (Zero `pip install`)

**Prerequisite:** Python `3.10+` (verified on Python `3.14.4`). No virtual environment, packages, API keys, or network access required.

### 1. Self-encode `bytesong.py` into music, listen, and recover it bit-for-bit

```bash
# Encode bytesong.py itself into a playable 16 kHz 16-bit mono pentatonic .wav
python3 bytesong.py encode bytesong.py -o /tmp/bytesong.wav

# Play a few seconds in your local player (optional — pick whichever is installed):
#   Linux: aplay /tmp/bytesong.wav   |   macOS: afplay /tmp/bytesong.wav   |   Any: ffplay -autoexit -t 8 /tmp/bytesong.wav

# Inspect metadata and 64-note pitch roll read-only (< 20 ms)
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
# Expected: 269  bytesong.py  /  269  TOTAL of 300: inside the limit (1 test file not counted)
```

---

## CLI Commands

| Command | Purpose | Flags |
|---|---|---|
| `python3 bytesong.py encode <input> -o <wav>` | Turn a `0..64 KB` file into a click-free pentatonic `.wav` | `--fast` (`22 ms/note` tempo), `--ascii` (plain ASCII pitch roll) |
| `python3 bytesong.py decode <wav> -o <output>` | Demodulate PCM waveform back to exact original bytes (auto-detects tempo & compression) | — |
| `python3 bytesong.py verify <input> <wav>` | Check bit-for-bit match against the original file without writing output | — |
| `python3 bytesong.py inspect <wav>` | Read header, mode, note count, duration, `CRC32`, and pitch roll in `< 20 ms` | `--ascii` |

- **Exit codes:** `0` on success, `1` on typed `bytesong: error: <category>: <message>` (`stderr`, zero tracebacks across `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`), `2` on CLI usage errors.
- **Sample `encode` output (`<= 80` cols, zero ANSI escapes):**

```text
ACTION     encode
INPUT      bytesong.py
OUTPUT     /tmp/bytesong.wav
MODE       musical (50 ms/note)
ENCODING   zlib (18073 B -> 6060 B)
AUDIO      12152 notes, 606.70 s, 16 kHz mono
CRC32      f0520701
SHA256     111c1e4abae01e30af90f4851564c0042898c7e21c5e816131b757a8ca2c1bab
ROLL       ▄▅▇▆▆▇▂▇▄▆▄▄▇▆▆▄▅▂▇██▃▂▆▃▁█▃█▃▂██▅▃▁▆▂▂▇▂█▅▆█▆▃▃▂▅▇▄▄▄█▇▇▄▇▆▂▅▇▅
```

---

## How It Works (Architecture & Main Engineering Decisions)

```mermaid
flowchart LR
    IN["Input File (0..64 KB)"] --> COMP["Auto min(raw, zlib lvl 9)"]
    COMP --> HDR["16-B Header (>2sBBIII: BS, vflags, crc8, orig_len, pay_len, CRC32)"]
    HDR --> NIB["4-Bit Nibbles: 32 hdr @ 352 smp + 2*pay_len body @ 800 or 352 smp"]
    NIB --> SYN["16-Tone Just-Intonation Pentatonic Synth (16 kHz mono, cosine edges)"]
    SYN --> WAV[".wav File"]
    WAV --> DEM["Center-Slice Goertzel + Parseval Early Exit (hdr 320, body 640 or 320)"]
    DEM --> VAL["Validate magic, crc8, frame count, bounded zlib, CRC32"]
    VAL --> OUT["Restored File (written only after CRC32 pass)"]
```

1. **Zero Steganography — Pure 16-Tone Musical FSK:** Every byte splits into two big-endian 4-bit nibbles (`0..15`), each mapped to a pure sine note in a 3-octave **Just-Intonation Major Pentatonic** scale (`600, 675, 750, 900, 1000, 1200, 1350, 1500, 1800, 2000, 2400, 2700, 3000, 3600, 4000, 4800 Hz`). Test Case 7 (`test_07_acoustic_honesty_dither_and_energy_ratio`) strips all WAV metadata into a fresh file and adds `±2` random integer LSB dither to *every single audio sample*—and still recovers 100% of the bytes bit-for-bit.
2. **Orthogonal `k × 25 Hz` Bins + Raised-Cosine Edges:** Every frequency is an exact integer multiple of `25 Hz`. In `--musical` mode (`800` samples = `50 ms`), the outer `80` samples on each side taper smoothly from `0` via a raised-cosine ramp (eliminating speaker clicks; edge amplitude = `0`), while the decoder analyzes only the unwindowed middle `640` samples (`40 ms = 1 / 25 Hz`). Because every note completes an exact whole number of cycles inside `640` samples, inter-bin crosstalk vanishes (measured winner/runner-up energy ratio: **`4.54 × 10⁹ : 1`** in `--musical`, **`21.34 : 1`** in `--fast`).
3. **Fixed-Tempo Header Rule (Auto-Detecting `--fast` vs `--musical`):** The 16-byte header (`>2sBBIII`, `32` nibbles) is *always* encoded at `N_FAST = 352` samples (`0.704 s`). `decode` reads those 32 notes first, checks magic `"BS"` and `hdr_crc8` in `< 2 ms`, reads `is_fast` and `is_zlib` from `vflags`, and switches automatically to `800` or `352` samples/note for the body.
4. **Auto `zlib`-vs-Raw Selection:** `encode` runs `zlib.compress(data, level=9)` and picks whichever of `compressed` or `raw` is strictly smaller—shrinking code/text by ~65–70% while guaranteeing zero expansion on random or already-compressed binaries.
5. **Parseval-Accelerated Pure-Python Goertzel:** Instead of a full FFT or `NumPy`, `bytesong` runs Goertzel's 2-tap real recurrence (`s0 = x + coeff * s1 - s2`) over the 16 known bins. By Parseval's theorem, once a bin captures `> 60%` of the note's total signal energy (`power > 0.30 * M * sum(x^2)` using C-speed `math.sumprod` on Python 3.12+ with a 3.10/3.11 fallback), no other orthogonal bin can win, cutting pure-Python self-decode time by ~3.5× with zero approximation.
6. **Defense Against Hostile `.wav` Inputs:**
   - **Pre-allocation WAV guard:** Rejects non-RIFF files, wrong channel/bit-depth/sample-rate, and frame counts exceeding the `64 KB` ceiling before allocating PCM memory.
   - **Zip-bomb cap:** Uses `zlib.decompressobj().decompress(payload, orig_len + 1)` and aborts before `flush()` if `len(raw) > orig_len` or `unconsumed_tail` is non-empty, bounding RAM allocation to `65,537 B`.
   - **Atomic memory-first output:** Never opens `-o <output>` until frame count, decompression, and `CRC32` all pass—leaving zero corrupt partial files on error.

---

## Measured Verification & Honest Limits

| Check | Result (Python `3.14.4`, stdlib only) |
|---|---|
| Sprint line count (`bytesong.py`) | **`269 / 300`** counted lines, `0` lines `> 120` chars, `100%` stdlib imports |
| Full 16-case adversarial + budget suite (`19` tests) | **19/19 PASS** in `~6.8 s` |
| Self-encode + self-decode (`bytesong.py`, `18,073 B` → `6,060 B` zlib) | **`~3.2 s`** (`--musical`), bit-for-bit identical `SHA-256`, `recovered.py --help` exits `0` |
| Goertzel winner / runner-up bin energy ratio | **`4.54 × 10⁹ : 1`** (`--musical`), **`21.34 : 1`** (`--fast`) |
| Click-free note boundaries (`AC-09`) | First and last PCM sample of every note = `0` (`<= 64`) |

**Known limits (by design):**
- **Input size ceiling:** `64 KB` (`65,536 B`) max; larger files fail immediately (`< 0.2 s`) with `error: limit`.
- **Lossless PCM channel only:** Survives WAV metadata stripping and `±2` LSB integer dither, but is **not** designed for lossy audio compression (MP3, AAC, Opus) or noisy speaker-to-microphone air-gap rooms (which require slower 1-bit FSK + forward error correction).
- **Pure-Python worst-case decode speed:** Compressible source/text up to `64 KB` decodes in `< 3.5 s`; an incompressible `50 KB` random binary takes ~`23 s` (`--musical`) or ~`11.5 s` (`--fast`) in pure Python.
- **Audio playback:** `bytesong` writes standard `.wav` files and intentionally does not spawn OS audio players.

---

## Repository Layout

```text
bytesong.py            # Complete 269-line stdlib acoustic codec & CLI
tests/test_bytesong.py # 19 deterministic tests (16-case matrix + AST stdlib/line-budget + perf)
README.md              # This guide
LICENSE                # MIT License
```

---

## AI Usage Disclosure

This project was built solo during the Code Olympics Winter Championship 2026 72-hour window with AI assistance (Antigravity using Gemini 4 and Claude models) for architecture planning, code/test iteration, and documentation review. Every contract, DSP parameter, edge-case test, and line of [`bytesong.py`](bytesong.py) was manually reviewed, executed, and verified by the author, who can explain every component end-to-end.

## License

MIT — see [`LICENSE`](LICENSE).
