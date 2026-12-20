# bytesong

**Turn any short secret message (`-t`), piped stream (`-`), or local file (`0..64 KB`) into a playable 16-bit mono two-voice pentatonic chiptune `.wav` (`bright` or `lofi` mood, optional `--key` passphrase lock) and recover the exact original bytes bit-for-bit from the PCM waveform—using zero third-party packages.**

- **Event & Discipline:** Code Olympics — Winter Championship 2026, **Sprint** lane (`<= 300` counted lines, standard library only)
- **Source Footprint:** **`292 / 300`** counted lines in [`bytesong.py`](bytesong.py) (`0` lines over 120 chars; 100% Python 3 standard library)
- **Tests:** `30` offline deterministic `unittest` cases across `5` modular files in [`tests/`](tests/) (free under Sprint rules)
- **Deep Dive:** Formal wire & DSP spec in [`SPEC.md`](SPEC.md) · Playable samples in [`examples/`](examples/README.md) · History in [`CHANGELOG.md`](CHANGELOG.md)

![bytesong terminal preview for a locked lo-fi musical postcard](assets/terminal_preview.svg)

---

## Listen First (Playable Samples Included)

Want to hear `bytesong` before encoding anything? Three verified `.wav` tracks are ready in [`examples/`](examples/README.md):

| Track | Mood & tempo | Duration | Try it right now |
|---|---|---|---|
| [`examples/secret_lofi.wav`](examples/secret_lofi.wav) | `lofi`, `--musical`, locked | `4.20 s` | `python3 bytesong.py decode examples/secret_lofi.wav --key rooftop` |
| [`examples/hello_musical.wav`](examples/hello_musical.wav) | `bright`, `--musical`, open | `7.70 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_musical.wav` |
| [`examples/hello_fast.wav`](examples/hello_fast.wav) | `bright`, `--fast`, open | `3.78 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_fast.wav` |

Play any `.wav` locally with `aplay` (Linux), `afplay` (macOS), or `ffplay -autoexit` (cross-platform).

---

## 60-Second Judge Quick Start (Zero `pip install`)

**Prerequisite:** Python `3.10+` (verified on Python `3.14.4`). No virtual environment, packages, API keys, or network access required.

### 1. Musical Secret Postcard (4-second locked Lo-Fi chiptune)

```bash
# Encode a secret message into a 4.20 s passphrase-locked lo-fi chiptune .wav
python3 bytesong.py encode -t "Meet at the rooftop at 9pm!" --mood lofi --key rooftop -o /tmp/secret.wav

# Or pipe from stdin (`-`) and prompt silently without shell-history leaks (`--key -`):
printf "Meet at the rooftop at 9pm!" | python3 bytesong.py encode - --mood lofi --key - -o /tmp/secret.wav

# Inspect metadata, mood, lock status, live Goertzel MARGIN, and pitch roll (< 0.2 s)
python3 bytesong.py inspect /tmp/secret.wav

# Missing or wrong keys fail cleanly; right key prints the message straight to stdout
python3 bytesong.py decode /tmp/secret.wav                 # exit 1: error: locked
python3 bytesong.py decode /tmp/secret.wav --key wrong     # exit 1: error: corrupt
python3 bytesong.py decode /tmp/secret.wav --key rooftop   # prints: Meet at the rooftop at 9pm!
```

### 2. Self-encode `bytesong.py` into music, verify, and execute the recovered script

```bash
python3 bytesong.py encode bytesong.py -o /tmp/bytesong.wav
python3 bytesong.py verify bytesong.py /tmp/bytesong.wav
python3 bytesong.py decode /tmp/bytesong.wav -o /tmp/recovered.py
cmp -s bytesong.py /tmp/recovered.py && echo "BIT-FOR-BIT IDENTICAL"
python3 /tmp/recovered.py --help
```

### 3. Run the modular test suite & check Sprint line budget

```bash
python3 -m unittest discover -s tests -v
# Optional (if sprint_count.py is available):
# python3 /path/to/sprint_count.py .
# Expected: 292  bytesong.py  /  292  TOTAL of 300: inside the limit (5 test files not counted)
```

---

## CLI Commands

| Command | Purpose | Flags |
|---|---|---|
| `python3 bytesong.py encode [<input> \| - \| -t <text>] -o <wav>` | Turn a `0..64 KB` file, raw `stdin` (`-`), or inline UTF-8 message into a click-free 2-voice `.wav` | `--fast` (`22 ms/note`), `--mood bright\|lofi`, `--key <passphrase\|->`, `--ascii` |
| `python3 bytesong.py decode <wav> [-o <output>]` | Demodulate PCM waveform back to exact bytes (auto-detects tempo, mood, lock); omit `-o` to print UTF-8 text to `stdout` | `--key <passphrase\|->` |
| `python3 bytesong.py verify <input> <wav>` | Check bit-for-bit match against the original file (or `-` for `stdin`) without writing output | `--key <passphrase\|->` |
| `python3 bytesong.py inspect <wav>` | Read header, mode/mood/lock, note count, duration, live Goertzel `MARGIN`, `CRC32`, and pitch roll (header + first 64 notes) | `--ascii` |

- **Exit codes:** `0` on success, `1` on typed `bytesong: error: <category>: <message>` (`stderr`, zero tracebacks across `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`, `locked`), `2` on CLI usage errors.

---

## How It Works (Architecture & Main Engineering Decisions)

![bytesong encoding and decoding pipeline](assets/pipeline.svg)

1. **Zero Steganography — Pure 16-Tone Musical FSK:** Every byte splits into two big-endian 4-bit nibbles (`0..15`), each mapped to a note in a 3-octave orthogonal pentatonic scale (`bright` Major Pentatonic `600..4800 Hz` or `lofi` Minor Pentatonic `500..4000 Hz`). Automated tests strip all WAV metadata into a fresh file and inject uniform integer noise from `±2` up to **`±512` LSB** (wiping out up to the lowest 10 bits of every sample)—and still recover 100% of the bytes bit-for-bit.
2. **Orthogonal `k × 25 Hz` Bins + Raised-Cosine Edges:** Every frequency is an exact integer multiple of `25 Hz`. In `--musical` mode (`800` samples = `50 ms`), the outer `80` samples on each side taper smoothly from `0` via a raised-cosine ramp (eliminating speaker clicks; edge amplitude = `0`), while the decoder analyzes only the unwindowed middle `640` samples (`40 ms = 1 / 25 Hz`). Pure-tone crosstalk is `0`; only the deliberate `0.12` warm 2nd harmonic lands on the octave-above bin, leaving **`69.4 : 1`** (`--musical`) and **`20.8 : 1`** (`--fast`) separation even under `±2` LSB dither.
3. **Two-Voice Chiptune (`bright` & `lofi` Moods):** The 32 header notes play solo like a boot chime. Body notes layer an orthogonal 4-chord bass (`I–V–vi–IV` `300, 450, 250, 400 Hz` for `bright`; `i–VI–III–VII` `250, 200, 300, 450 Hz` for `lofi`) advancing every `8` (`--musical`) or `16` (`--fast`) notes. All bass frequencies are exact `50 Hz` multiples strictly below `500 Hz`, adding `0` theoretical crosstalk to the 16 melody bins while keeping peak PCM `<= 20,200 / 32,767` (zero clipping).
4. **Fixed-Scale, Fixed-Tempo Header Rule:** The 16-byte header (`>2sBBIII`, `32` nibbles) is *always* encoded in solo `bright` at `N_FAST = 352` samples (`0.704 s`). `decode` reads those 32 notes first, checks magic `"BS"` and `hdr_crc8`, and auto-detects tempo, compression, mood, and lock status before touching the body.
5. **Passphrase Lock (`--key`, `FLAG_LOCKED = 0x08`):** Prepends an 8-byte random salt (`os.urandom(8)`) and XORs the compressed/raw payload with a `PBKDF2-HMAC-SHA256` (`50,000` iterations) + counter SHA-256 keystream. Passing `--key -` reads the passphrase silently via stdlib `getpass.getpass` so secrets stay out of shell history. Missing keys fail fast after the header (`error: locked`); wrong keys fail `zlib` or `CRC32` (`error: corrupt`).
6. **Parseval-Accelerated Goertzel + Live `MARGIN`:** Instead of an FFT or `NumPy`, Goertzel's 2-tap recurrence (`s0 = x + coeff * s1 - s2`) probes the steady `320`-sample interior slice and stops early once a bin exceeds `0.30 * M * sum(x^2)` (`> 60%` of the Parseval single-bin bound), falling back to the full `640`-sample `--musical` window if no bin clears the threshold. `test_21_exhaustive_272_config_parseval_proof` proves all 272 note/chord configurations clear this bound by `>= 1.46×` while wrong bins stay `<= 7.7%`. `inspect` runs the full 16-bin scan on the header + first 64 body notes to print the live measured `MARGIN`.
7. **Defense Against Hostile `.wav` Inputs:** Pre-allocation WAV header checks, `zlib.decompressobj().decompress(payload, orig_len + 1)` zip-bomb bounding (`65,537 B` RAM cap), bounded `stdin` reads (`65,537 B`), and atomic memory-first file writes (zero corrupt partial output files on error).

![Bright vs. Lo-Fi orthogonal scales and bass bands](assets/bright_vs_lofi.svg)

![Measured note envelope and 16-bin Goertzel spectrum](assets/envelope_spectrum.svg)

### Why Not LSB Steganography or RIFF Metadata Tricks?

| Channel property | RIFF metadata chunks | LSB PCM steganography | `bytesong` (16-tone Acoustic MFSK) |
|---|---|---|---|
| Where the payload lives | Extra non-audio WAV tags | Lowest 1–2 bits of samples | **Audible pentatonic frequencies** (`500–4800 Hz`) |
| Survives stripping WAV headers/chunks? | No (destroyed) | Yes | **Yes** (`test_07` strips into a fresh WAV) |
| Survives `±2` LSB sample dither? | N/A | **No (100% destroyed)** | **Yes (100% lossless)** |
| Survives `±512` LSB noise (10 LSBs wiped)? | N/A | **No (100% destroyed)** | **Yes (100% lossless, `test_20`)** |
| Audible changes when data changes? | No | No | **Yes — every byte changes the melody** |

---

## Measured Verification & Honest Limits

| Check | Result (Python `3.14.4`, stdlib only) |
|---|---|
| Sprint line count (`bytesong.py`) | **`292 / 300`** counted lines, `0` lines `> 120` chars, `100%` stdlib imports, Python `3.10` syntax verified across all `.py` files |
| Modular test suite (`tests/`, `5` free files) | **30/30 PASS** in `~10 s` (framing, `±2..±512` LSB noise sweep, 272-config Parseval proof, `encode -`/`--key -`, real subprocesses, committed `examples/*.wav`) |
| Self-encode + self-decode (`bytesong.py`) | **`~1.8–3.6 s`** (`--musical`), bit-for-bit identical `SHA-256`, `recovered.py --help` exits `0` |
| Goertzel winner / runner-up bin ratio (all 272 configs) | **`69.4 : 1`** (`--musical` body), **`20.8 : 1`** (`--fast` body), **`21.4 : 1`** (header) |
| Click-free note boundaries & headroom | Every note edge = `0` (`<= 64`); peak PCM `<= 20,200 / 32,767` (test cap `24,000`) |

**Known limits (by design):**
- **Input size ceiling:** `64 KB` (`65,536 B`) max (both files and `stdin`); larger inputs fail immediately (`< 0.2 s`) with `error: limit`.
- **Lossless PCM channel only:** Survives WAV metadata stripping and `±2..±512` LSB integer noise, but is **not** designed for lossy codecs (MP3/AAC/Opus) or noisy speaker-to-microphone air-gap rooms.
- **Lightweight passphrase lock:** `--key` uses stdlib `PBKDF2-HMAC-SHA256` + SHA-256 XOR + plaintext `CRC32` for playful musical postcards—not audited production cryptography.
- **Pure-Python decode speed scales with payload:** compressible `64 KB` code decodes in `~3.2 s`; incompressible `50 KB` random binary takes `~22 s` (`--musical`) or `~11 s` (`--fast`).
- **Audio playback:** `bytesong` writes standard `.wav` files and intentionally does not spawn OS audio players.

---

## Repository Layout

```text
bytesong.py               # Complete 292-line stdlib acoustic codec & CLI
README.md                 # Listen-first guide, quick start, architecture & limits
SPEC.md                   # Wire format, frequency/chord tables, Goertzel/Parseval math
CHANGELOG.md              # Version history (v1.0 -> v1.4)
LICENSE                   # MIT License
assets/
  pipeline.svg            # End-to-end encode/decode signal-flow diagram
  bright_vs_lofi.svg      # Bright vs. Lo-Fi orthogonal scales & bass band chart
  envelope_spectrum.svg   # Real data-generated waveform envelope & Goertzel spectrum
  terminal_preview.svg    # Verbatim locked lo-fi postcard terminal session
examples/
  README.md               # Playable sample guide & verify/decode commands
  hello.txt               # 70-byte plaintext sample
  hello_musical.wav       # Bright mood, --musical (7.70 s)
  hello_fast.wav          # Bright mood, --fast (3.78 s)
  secret_lofi.wav         # Locked lo-fi postcard (4.20 s, passphrase: rooftop)
tests/
  helpers.py              # Shared CLI runner, Goertzel & Sprint line-counter helpers
  test_framing.py         # Binary header, zlib/raw, passphrase lock & zip-bomb tests
  test_acoustic.py        # Dual-tempo, +-2..+-512 LSB noise sweep, 272-config Parseval, perf
  test_cli_adversarial.py # Postcards, stdin/-, getpass, subprocesses, examples & errors
  test_sprint_budget.py   # AST stdlib-only, <= 295 lines, 0 width penalties, Py 3.10
```

---

## AI Usage Disclosure

This project was built solo during the Code Olympics Winter Championship 2026 72-hour window with AI assistance (Antigravity using Gemini 4 and Claude models) for architecture planning, code/test iteration, and documentation review. Every contract, DSP parameter, edge-case test, and line of [`bytesong.py`](bytesong.py) was manually reviewed, executed, and verified by the author, who can explain every component end-to-end.

## License

MIT — see [`LICENSE`](LICENSE).
