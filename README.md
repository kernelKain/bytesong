# bytesong

**Turn any short secret message (`-t`), piped stream (`-`), or local file (`0..64 KB`) into a playable 16-bit mono chiptune `.wav` across 4 orthogonal moods (`bright`, `lofi`, `8bit`, `synth` with a rhythmic `100 Hz` kick and optional `--key` lock), watch its live 20 FPS Goertzel beat visualizer (`play`), and recover the exact original bytes bit-for-bit from the PCM waveform—using zero third-party packages.**

- **Event & Discipline:** Code Olympics — Winter Championship 2026, **Sprint** lane (`<= 300` counted lines, standard library only)
- **Source Footprint:** **`295 / 300`** counted lines in [`bytesong.py`](bytesong.py) (`0` lines over 120 chars; 100% Python 3 standard library)
- **Tests:** `33` offline deterministic `unittest` cases across `5` modular files in [`tests/`](tests/) (free under Sprint rules)
- **Deep Dive:** Formal wire & DSP spec in [`SPEC.md`](SPEC.md) · Playable samples in [`examples/`](examples/README.md) · History in [`CHANGELOG.md`](CHANGELOG.md)

![bytesong terminal preview for a locked lo-fi musical postcard](assets/terminal_preview.svg)

---

## Listen First (Playable Samples Included)

Want to hear and watch `bytesong` before encoding anything? Five verified `.wav` tracks across all 4 moods are ready in [`examples/`](examples/README.md):

| Track | Mood & tempo | Duration | Try it right now |
|---|---|---|---|
| [`examples/dream_synth.wav`](examples/dream_synth.wav) | `synth` (`50 Hz` grid + kick), `--musical`, open | `4.90 s` | `python3 bytesong.py play examples/dream_synth.wav` |
| [`examples/arcade_8bit.wav`](examples/arcade_8bit.wav) | `8bit` (NES odd harmonics + kick), `--musical`, open | `4.70 s` | `python3 bytesong.py play examples/arcade_8bit.wav` |
| [`examples/secret_lofi.wav`](examples/secret_lofi.wav) | `lofi` (Minor Pentatonic), `--musical`, locked | `4.20 s` | `python3 bytesong.py decode examples/secret_lofi.wav --key rooftop` |
| [`examples/hello_musical.wav`](examples/hello_musical.wav) | `bright` (Major Pentatonic), `--musical`, open | `7.70 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_musical.wav` |
| [`examples/hello_fast.wav`](examples/hello_fast.wav) | `bright` (Major Pentatonic), `--fast`, open | `3.78 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_fast.wav` |

`python3 bytesong.py play <wav>` renders a live 20 FPS 16-bar Goertzel beat & spectrum visualizer synced to local OS audio (`afplay`, `pw-play`, `aplay`, or `ffplay`), automatically falling back to `[silent]` visual preview if no audio player is installed.

---

## 60-Second Judge Quick Start (Zero `pip install`)

**Prerequisite:** Python `3.10+` (verified on Python `3.14.4`). No virtual environment, packages, API keys, or network access required.

### 1. Musical Secret Postcard + Live Beat Visualizer

```bash
# Encode a secret message into a 4.20 s passphrase-locked lo-fi chiptune .wav and play it live
python3 bytesong.py encode -t "Meet at the rooftop at 9pm!" --mood lofi --key rooftop -o /tmp/secret.wav --play

# Try 8-bit NES arcade or 50 Hz-grid synthwave (with rhythmic 100 Hz kick):
python3 bytesong.py encode -t "PLAYER 1 READY" --mood 8bit -o /tmp/arcade.wav --play
printf "Meet at the rooftop at 9pm!" | python3 bytesong.py encode - --mood synth --key - -o /tmp/synth.wav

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
# Expected: 295  bytesong.py  /  295  TOTAL of 300: inside the limit (5 test files not counted)
```

---

## CLI Commands

| Command | Purpose | Flags |
|---|---|---|
| `python3 bytesong.py encode [<input> \| - \| -t <text>] -o <wav>` | Turn a `0..64 KB` file, raw `stdin` (`-`), or inline UTF-8 message into a click-free chiptune `.wav` | `--fast` (`22 ms/note`), `--mood bright\|lofi\|8bit\|synth`, `--key <passphrase\|->`, `--play`, `--ascii` |
| `python3 bytesong.py decode <wav> [-o <output>]` | Demodulate PCM waveform back to exact bytes (auto-detects tempo, mood, lock); omit `-o` to print UTF-8 text to `stdout` | `--key <passphrase\|->` |
| `python3 bytesong.py verify <input> <wav>` | Check bit-for-bit match against the original file (or `-` for `stdin`) without writing output | `--key <passphrase\|->` |
| `python3 bytesong.py inspect <wav>` | Read header, mode/mood/lock, note count, duration, live Goertzel `MARGIN`, `CRC32`, and pitch roll (header + first 64 notes) | `--ascii` |
| `python3 bytesong.py play <wav>` | Live 20 FPS 16-bar Goertzel spectrum & beat deck synced to OS audio (`afplay`/`pw-play`/`aplay`/`ffplay`, `[silent]` fallback) | `--no-audio`, `--ascii` |

- **Terminal UX & Pipe Safety:** Interactive UTF-8 TTYs get 78-column mood-tinted 24-bit ANSI boxed cards (`bright` cyan, `lofi` amber, `8bit` arcade green, `synth` magenta). Pipes, redirected `stdout`, `--ascii`, and `NO_COLOR=1` automatically suppress all ANSI escape codes and output plain `<= 80`-col Swiss key-value rows.
- **Exit codes:** `0` on success, `1` on typed `bytesong: error: <category>: <message>` (`stderr`, zero tracebacks across `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`, `locked`), `2` on CLI usage errors.

---

## How It Works (Architecture & Main Engineering Decisions)

![bytesong encoding and decoding pipeline](assets/pipeline.svg)

1. **Zero Steganography — Pure 16-Tone Musical FSK:** Every byte splits into two big-endian 4-bit nibbles (`0..15`), each mapped to a note in a 16-tone orthogonal scale (`500..4800 Hz`). Automated tests strip all WAV metadata into a fresh file and inject uniform integer noise from `±2` up to **`±512` LSB** (wiping out up to the lowest 10 bits of every sample) across all 4 moods and both tempos—and still recover 100% of the bytes bit-for-bit.
2. **Orthogonal `k × 25 Hz` Bins + Raised-Cosine Edges:** Every melody frequency is an exact integer multiple of `25 Hz` (`synth` uses exact `50 Hz` multiples). In `--musical` mode (`800` samples = `50 ms`), outer `80`-sample raised-cosine ramps start and end at `0` (zero speaker clicks), while the decoder analyzes the unwindowed middle `640` samples (`40 ms = 1 / 25 Hz`). Pure-tone crosstalk is `0`, yielding **`69.4:1`** (`bright`/`lofi`) and **`100.0:1`** (`8bit`/`synth`) musical separation—and `synth` keeps **`100.0:1`** separation even in `--fast` (`320`-sample) mode.
3. **4 Orthogonal Audio Moods + Zero-Crosstalk `100 Hz` Kick (`MOODS`):**
   - `bright` (`v1`): Major Pentatonic (`600..4800 Hz`) + `I–V–vi–IV` bass (`300, 450, 250, 400 Hz`) + `0.12` 2nd harmonic.
   - `lofi` (`v1`): Minor Pentatonic (`500..4000 Hz`) + `i–VI–III–VII` bass (`250, 200, 300, 450 Hz`) + `0.12` 2nd harmonic.
   - `8bit` (`v2`): NES/Game Boy odd-harmonic square (`0.10*sin(3w) + 0.05*sin(5w)`) + arcade walking bass (`300, 350, 400, 450 Hz`) + `100 Hz` kick on beats 1 & 3.
   - `synth` (`v2`): `50 Hz`-grid synthwave scale (`500..4000 Hz`) + sub-bass (`200, 250, 300, 350 Hz`) + `0.10` 2nd harmonic + four-on-the-floor `100 Hz` kick on beat 1.
   - All bass tones (`< 500 Hz`) and the `100 Hz` kick (`2` exact cycles in `320` samples, `4` in `640`) add `0.0` theoretical crosstalk into all 16 melody bins while keeping peak PCM `<= 21,810 / 32,767`.
4. **Backward-Compatible `v1`/`v2` Fixed-Tempo Header Rule:** The 16-byte header (`>2sBBIII`, `32` nibbles) *always* plays solo `bright` at `N_FAST = 352` samples (`0.704 s`). `vflags` high nibble uses `1` for `bright`/`lofi` (100% compatible with `v1` `.wav` files) and `2` for `8bit`/`synth`, so `decode`, `inspect`, and `play` auto-detect every mood and tempo with zero flags.
5. **Passphrase Lock (`--key`, `FLAG_LOCKED = 0x08`):** Prepends an 8-byte random salt (`os.urandom(8)`) and XORs the compressed/raw payload with `PBKDF2-HMAC-SHA256` (`50,000` iterations) + counter SHA-256. `--key -` prompts silently via stdlib `getpass.getpass`. Missing keys fail fast (`error: locked`); wrong keys fail `zlib` or `CRC32` (`error: corrupt`).
6. **Parseval-Accelerated Goertzel + Real-Time Visualizer:** Goertzel's 2-tap recurrence (`s0 = x + coeff * s1 - s2`) probes the steady `320`-sample center with an exact Parseval early exit (`0.30 * M * sum(x^2)`), falling back to full `640` samples on heavy noise. `test_21_exhaustive_784_config_parseval_proof` verifies all `784` mood/tempo/chord/kick combinations (`>= 1.35×` true, `<= 8%` wrong). `play` runs live single-note Goertzel at 20 FPS (`0 ms` startup lag even on 64 KB files).
7. **Defense Against Hostile `.wav` Inputs:** Pre-allocation WAV header checks, `zlib.decompressobj().decompress(payload, orig_len + 1)` zip-bomb bounding (`65,537 B` RAM cap), bounded `stdin` reads (`65,537 B`), and memory-first file writes (zero corrupt partial outputs on error).

![Bright vs. Lo-Fi orthogonal scales and bass bands](assets/bright_vs_lofi.svg)

![Measured note envelope and 16-bin Goertzel spectrum](assets/envelope_spectrum.svg)

### Why Not LSB Steganography or RIFF Metadata Tricks?

| Channel property | RIFF metadata chunks | LSB PCM steganography | `bytesong` (16-tone Acoustic MFSK) |
|---|---|---|---|
| Where the payload lives | Extra non-audio WAV tags | Lowest 1–2 bits of samples | **Audible musical frequencies** (`500–4800 Hz`) |
| Survives stripping WAV headers/chunks? | No (destroyed) | Yes | **Yes** (`test_07` strips into a fresh WAV) |
| Survives `±2` LSB sample dither? | N/A | **No (100% destroyed)** | **Yes (100% lossless)** |
| Survives `±512` LSB noise (10 LSBs wiped)? | N/A | **No (100% destroyed)** | **Yes (100% lossless across all 4 moods, `test_20`)** |
| Audible changes when data changes? | No | No | **Yes — every byte changes the melody** |

---

## Measured Verification & Honest Limits

| Check | Result (Python `3.14.4`, stdlib only) |
|---|---|
| Sprint line count (`bytesong.py`) | **`295 / 300`** counted lines, `0` lines `> 120` chars, `100%` stdlib imports, Python `3.10` syntax verified across all `.py` files |
| Modular test suite (`tests/`, `5` free files) | **33/33 PASS** (4-mood `±2..±512` LSB noise sweep, 784-config Parseval + `100 Hz` kick proof, ANSI/`NO_COLOR`, `play` & `encode --play`, `encode -`/`--key -`, real subprocesses, all 5 `examples/*.wav`) |
| Self-encode + self-decode (`bytesong.py`) | **`<= 4.7 s`** (`--musical`), bit-for-bit identical `SHA-256`, `recovered.py --help` exits `0` |
| Goertzel winner / runner-up ratio (all 784 configs) | **`69.4:1`** (`bright`/`lofi` musical), **`100.0:1`** (`8bit` musical, `synth` musical **and** fast), **`20.1:1`** (`--fast` / header) |
| Click-free note boundaries & headroom | Every note edge = `0` (`<= 64`); peak PCM `<= 21,810 / 32,767` (test cap `24,000`) |

**Known limits (by design):**
- **Input size ceiling:** `64 KB` (`65,536 B`) max (both files and `stdin`); larger inputs fail immediately (`< 0.2 s`) with `error: limit`.
- **Lossless PCM channel only:** Survives WAV metadata stripping and `±2..±512` LSB integer noise, but is **not** designed for lossy codecs (MP3/AAC/Opus) or noisy speaker-to-microphone air-gap rooms.
- **Lightweight passphrase lock:** `--key` uses stdlib `PBKDF2-HMAC-SHA256` + SHA-256 XOR + plaintext `CRC32` for playful musical postcards—not audited production cryptography.
- **Pure-Python decode speed scales with payload:** compressible `64 KB` code decodes in `~3.2 s`; incompressible `50 KB` random binary takes `~22 s` (`--musical`) or `~11 s` (`--fast`).
- **Audio playback in `play`:** Uses optional OS players (`afplay`, `pw-play`, `aplay`, `ffplay`) when available in an interactive TTY, and degrades cleanly to `[silent]` visual mode if none is installed or `--no-audio` is passed.

---

## Repository Layout

```text
bytesong.py               # Complete 295-line stdlib 4-mood codec, ANSI UI & live beat deck
README.md                 # Listen-first guide, quick start, architecture & limits
SPEC.md                   # Wire format (v1/v2), 4-mood tables, Goertzel/Parseval math
CHANGELOG.md              # Version history (v1.0 -> v1.5)
LICENSE                   # MIT License
assets/
  pipeline.svg            # End-to-end encode/decode signal-flow diagram
  bright_vs_lofi.svg      # Bright vs. Lo-Fi orthogonal scales & bass band chart
  envelope_spectrum.svg   # Real data-generated waveform envelope & Goertzel spectrum
  terminal_preview.svg    # Verbatim locked lo-fi postcard terminal session
examples/
  README.md               # Playable sample guide & play/verify/decode commands
  hello.txt               # 70-byte plaintext sample
  hello_musical.wav       # Bright mood, --musical (7.70 s)
  hello_fast.wav          # Bright mood, --fast (3.78 s)
  secret_lofi.wav         # Locked lo-fi postcard (4.20 s, passphrase: rooftop)
  arcade_8bit.wav         # Open 8-bit NES arcade postcard + beat 1/3 kick (4.70 s)
  dream_synth.wav         # Open 50 Hz-grid synthwave postcard + beat 1 kick (4.90 s)
tests/
  helpers.py              # Shared CLI runner, Goertzel & Sprint line-counter helpers
  test_framing.py         # v1/v2 header, zlib/raw, passphrase lock & zip-bomb tests
  test_acoustic.py        # 4-mood +-512 LSB noise sweep, 784-config Parseval/kick, perf
  test_cli_adversarial.py # Postcards, ANSI/NO_COLOR, play deck, stdin/-, getpass & errors
  test_sprint_budget.py   # AST stdlib-only, <= 295 lines, 0 width penalties, Py 3.10
```

---

## AI Usage Disclosure

This project was built solo during the Code Olympics Winter Championship 2026 72-hour window with AI assistance (Antigravity using Gemini 4 and Claude models) for architecture planning, code/test iteration, and documentation review. Every contract, DSP parameter, edge-case test, and line of [`bytesong.py`](bytesong.py) was manually reviewed, executed, and verified by the author, who can explain every component end-to-end.

## License

MIT — see [`LICENSE`](LICENSE).
