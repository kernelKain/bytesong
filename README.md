# bytesong

**Turn any short secret message (`-t`), piped stream (`-`), or local file (`0..64 KB`) into a playable 16-bit mono chiptune `.wav` across 4 orthogonal moods (`bright`, `lofi`, `8bit`, `synth`) with `--slow` (`150 ms/note`) synthesized 808 kick/snare/hi-hat drums, file-unique chord progressions, a built-in interactive `demo` jukebox, and a live 20 FPS 24-bit gradient EQ + drum-pad visualizer (`play`)—recovering the exact original bytes bit-for-bit from the PCM waveform using zero third-party packages.**

- **Event & Discipline:** Code Olympics — Winter Championship 2026, **Sprint** lane (`<= 300` counted lines, standard library only)
- **Source Footprint:** **`295 / 300`** counted lines in [`bytesong.py`](bytesong.py) (`0` lines over 120 chars; 100% Python 3 standard library)
- **Tests:** `37` offline deterministic `unittest` cases across `5` modular files in [`tests/`](tests/) (free under Sprint rules)
- **Deep Dive:** Formal wire & DSP spec in [`SPEC.md`](SPEC.md) · Playable gallery in [`examples/`](examples/README.md) · History in [`CHANGELOG.md`](CHANGELOG.md)

![bytesong terminal preview for a locked lo-fi musical postcard](assets/terminal_preview.svg)

---

## Listen First (Built-In `demo` Jukebox & 9 Playable Samples)

Want to hear and watch `bytesong` right away? Run the built-in interactive jukebox to browse and play all 9 verified `.wav` tracks in [`examples/`](examples/README.md):

```bash
python3 bytesong.py demo              # interactive menu (pick 1-9 or type a name)
python3 bytesong.py demo chill        # lofi --slow · Lo-Fi Jazz + Boom-Bap (15.1 s)
python3 bytesong.py demo midnight     # synth --slow · Dark Synth + Four-on-the-Floor (12.1 s)
python3 bytesong.py demo boss         # 8bit --slow · Emotional + Breakbeat (13.9 s)
python3 bytesong.py demo musicbox     # bright --slow · Pop + Chill Half-Time (11.5 s)
```

| Track | Mood, tempo & Musical DNA (`orig_crc32`) | Duration | Try it right now |
|---|---|---|---|
| [`examples/chill_lofi_rain.wav`](examples/chill_lofi_rain.wav) | `lofi`, `--slow`, Lo-Fi Jazz (`p3`) · Boom-Bap (`K.HS.KHS`) | `15.10 s` | `python3 bytesong.py demo chill` |
| [`examples/midnight_synthwave.wav`](examples/midnight_synthwave.wav) | `synth`, `--slow`, Dark Synth (`p4`) · Four-on-the-Floor (`K.H.KSH.`) | `12.10 s` | `python3 bytesong.py demo midnight` |
| [`examples/arcade_boss_8bit.wav`](examples/arcade_boss_8bit.wav) | `8bit`, `--slow`, Emotional (`p2`) · Breakbeat (`K.HS..KS`) | `13.90 s` | `python3 bytesong.py demo boss` |
| [`examples/musicbox_bright.wav`](examples/musicbox_bright.wav) | `bright`, `--slow`, Pop (`p1`) · Chill Half-Time (`K..HS..H`) | `11.50 s` | `python3 bytesong.py demo musicbox` |
| [`examples/dream_synth.wav`](examples/dream_synth.wav) | `synth` (`50 Hz` grid + `100 Hz` kick), `--musical`, open | `4.90 s` | `python3 bytesong.py demo dream` |
| [`examples/arcade_8bit.wav`](examples/arcade_8bit.wav) | `8bit` (NES odd harmonics + kick), `--musical`, open | `4.70 s` | `python3 bytesong.py demo arcade_8bit` |
| [`examples/secret_lofi.wav`](examples/secret_lofi.wav) | `lofi` (Minor Pentatonic), `--musical`, locked (`rooftop`) | `4.20 s` | `python3 bytesong.py d examples/secret_lofi.wav --key rooftop` |
| [`examples/hello_musical.wav`](examples/hello_musical.wav) | `bright` (Major Pentatonic), `--musical`, open | `7.70 s` | `python3 bytesong.py v examples/hello.txt examples/hello_musical.wav` |
| [`examples/hello_fast.wav`](examples/hello_fast.wav) | `bright` (Major Pentatonic), `--fast`, open | `3.78 s` | `python3 bytesong.py v examples/hello.txt examples/hello_fast.wav` |

`python3 bytesong.py p <wav>` (or `play`) renders a live 20 FPS 24-bit gradient 16-bar Goertzel spectrum + live `[KICK] [SNARE] [HAT]` drum pads synced to local OS audio (`afplay`, `pw-play`, `aplay`, or `ffplay`), automatically falling back to `[silent]` visual preview if no audio player is installed.

---

## 60-Second Judge Quick Start (Zero `pip install`)

**Prerequisite:** Python `3.10+` (verified on Python `3.14.4`). No virtual environment, packages, API keys, or network access required.

### 1. Easy Short Commands — Encode, Listen, & Unlock a Secret Postcard

```bash
# Encode an inline postcard (auto-defaults to --slow 150 ms/note and postcard.wav!) and play live
python3 bytesong.py e -t "Meet at the rooftop at 9pm!" --mood lofi --key rooftop --play

# Inspect metadata, mood, tempo, lock status, live Goertzel MARGIN, and pitch roll (< 0.2 s)
python3 bytesong.py i postcard.wav

# Missing or wrong keys fail cleanly; right key prints the message straight to stdout
python3 bytesong.py d postcard.wav                 # exit 1: error: locked
python3 bytesong.py d postcard.wav --key wrong     # exit 1: error: corrupt
python3 bytesong.py d postcard.wav --key rooftop   # prints: Meet at the rooftop at 9pm!
```

### 2. Self-encode `bytesong.py` into music, verify, and execute the recovered script

```bash
python3 bytesong.py e bytesong.py -o /tmp/bytesong.wav
python3 bytesong.py v bytesong.py /tmp/bytesong.wav
python3 bytesong.py d /tmp/bytesong.wav -o /tmp/recovered.py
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

## CLI Commands (Short Aliases & Full Names)

| Command (alias) | Purpose | Flags |
|---|---|---|
| `python3 bytesong.py encode` (`e`) `[<input> \| - \| -t <text>] [-o <wav>]` | Turn a `0..64 KB` file, raw `stdin` (`-`), or inline UTF-8 text into a `.wav` (`-t` defaults to `--slow` & `postcard.wav`; files default to `--musical` & `<stem>.wav`) | `--slow` (`150 ms`), `--fast` (`22 ms`), `--mood bright\|lofi\|8bit\|synth`, `--key <pass\|->`, `--play`, `--ascii` |
| `python3 bytesong.py decode` (`d`) `<wav> [-o <output>]` | Demodulate PCM waveform back to exact bytes (auto-detects `v1..v4` tempo, mood, lock); omit `-o` to print UTF-8 text to `stdout` | `--key <passphrase\|->` |
| `python3 bytesong.py verify` (`v`) `<input> <wav>` | Check bit-for-bit match against the original file (or `-` for `stdin`) without writing output | `--key <passphrase\|->` |
| `python3 bytesong.py inspect` (`i`) `<wav>` | Read header, mode/mood/lock, note count, duration, live Goertzel `MARGIN`, `CRC32`, and pitch roll (header + first 64 notes) | `--ascii` |
| `python3 bytesong.py play` (`p`) `<wav>` | Live 20 FPS 24-bit gradient 16-bar Goertzel spectrum + `[KICK] [SNARE] [HAT]` drum pads synced to OS audio (`[silent]` fallback) | `--no-audio`, `--ascii` |
| `python3 bytesong.py demo [num\|name]` | Interactive numbered jukebox over `examples/*.wav` (non-TTY safe); jump straight to a track by number or name substring | `--no-audio`, `--ascii` |

- **Terminal UX & Pipe Safety:** Interactive UTF-8 TTYs get 78-col mood-tinted 24-bit ANSI boxed cards (`bright` cyan, `lofi` amber, `8bit` arcade green, `synth` magenta) and the live drum-pad deck. Pipes, redirected `stdout`, `--ascii`, and `NO_COLOR=1` automatically suppress all ANSI escapes and stay strictly `<= 80` columns.
- **Exit codes:** `0` on success, `1` on typed `bytesong: error: <category>: <message>` (`stderr`, zero tracebacks across `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`, `locked`), `2` on CLI usage errors.

---

## How It Works (Architecture & Main Engineering Decisions)

![bytesong encoding and decoding pipeline](assets/pipeline.svg)

1. **Zero Steganography — Pure 16-Tone Musical FSK:** Every byte splits into two big-endian 4-bit nibbles (`0..15`), each mapped to a note in a 16-tone orthogonal scale (`500..4800 Hz`). Automated tests strip all WAV metadata into a fresh file and inject uniform integer noise from `±2` up to **`±512` LSB** (wiping out up to the lowest 10 bits of every sample) across all 4 moods and all 3 tempos—and still recover 100% of the bytes bit-for-bit.
2. **Slow Groovy Tempo (`--slow`, `150 ms/note`) + Attack-Window Drums & Mood Tails (`v3`/`v4`):**
   - Each `--slow` note is `2400` samples (`150 ms` ≈ 100 BPM 16th-note groove) split into 3 zones: `0..399` (`25 ms` attack), `400..1039` (`40 ms` clean Goertzel core, `640` samples), and `1040..2399` (`85 ms` release tail).
   - Because Goertzel only reads `400..1039`, synthesized **pitch-swept 808 Kick (`150 → 45 Hz`)**, **LCG noise+body Snare**, and **metallic Hi-Hat** transients live strictly in `0..399` with **exact `0` sample difference** in the decode window.
   - Mood-specific release decays in `1040..2399` give each mood a distinct instrument voice: sparkly kalimba (`bright`), warm Rhodes ring (`lofi`), punchy NES staccato (`8bit`), and sustained synthwave pad (`synth`).
3. **File-Unique Musical DNA + Chord-Following Melody (`orig_crc32`, `0` Extra Header Bytes):**
   - Because `orig_crc32` is decoded from the 32-note header before any body note is read, `--slow` uses its bits to deterministically compose a unique song per file:
     - **4 two-note `< 500 Hz` orthogonal chord progressions (`crc32 & 3`):** Pop (`I–V–vi–IV`), Emotional (`vi–IV–I–V`), Lo-Fi Jazz (`ii–V–I–vi`), and Dark Synth (`i–VII–VI–V`), sitting on the `50 Hz` grid with `0.0` theoretical crosstalk.
     - **4 eight-step drum grooves (`(crc32 >> 2) & 3`):** Boom-Bap (`K.HS.KHS`), Four-on-the-Floor (`K.H.KSH.`), Syncopated Breakbeat (`K.HS..KS`), and Chill Half-Time (`K..HS..H`).
     - **Lossless chord-following melodic transposition:** Each bar shifts nibbles along the pentatonic scale by the active chord's root offset (`(n + bar_shift) & 15`) on encode and subtracts it on decode (`(n - bar_shift) & 15`), breaking ASCII `0x6x`/`0x7x` pitch repetition so different messages sound like distinct compositions.
4. **4 Orthogonal Audio Moods (`MOODS`) & Backward-Compatible `v1..v4` Framing:**
   - The 16-byte header (`>2sBBIII`, `32` nibbles) *always* plays solo `bright` at `N_FAST = 352` samples (`0.704 s`). `vflags` high nibble maps `v1` (`bright`/`lofi`), `v2` (`8bit`/`synth` + `100 Hz` kick), `v3` (`bright`/`lofi` slow), and `v4` (`8bit`/`synth` slow) — keeping `v1`/`v2` `.wav` files 100% compatible with zero extra header bytes.
5. **Passphrase Lock (`--key`, `FLAG_LOCKED = 0x08`):** Prepends an 8-byte random salt (`os.urandom(8)`) and XORs the compressed/raw payload with `PBKDF2-HMAC-SHA256` (`50,000` iterations) + counter SHA-256. `--key -` prompts silently via stdlib `getpass.getpass`. Missing keys fail fast (`error: locked`); wrong keys fail `zlib` or `CRC32` (`error: corrupt`).
6. **Parseval-Accelerated Goertzel + Real-Time Drum-Pad Deck:** Goertzel probes `320` samples inside each note's steady core (`0.30 * M * sum(x^2)` early exit) with `640`-sample fallback on heavy noise — decoding a `150 ms` `--slow` note costs the exact same CPU as a `50 ms` note. `play` runs live single-note Goertzel at 20 FPS (`0 ms` startup lag even on 64 KB files).
7. **Defense Against Hostile `.wav` Inputs:** Pre-allocation WAV header checks, `zlib.decompressobj().decompress(payload, orig_len + 1)` zip-bomb bounding (`65,537 B` RAM cap), bounded `stdin` reads (`65,537 B`), and memory-first file writes (zero corrupt partial outputs on error).

![Bright vs. Lo-Fi orthogonal scales and bass bands](assets/bright_vs_lofi.svg)

![Measured note envelope and 16-bin Goertzel spectrum](assets/envelope_spectrum.svg)

### Why Not LSB Steganography or RIFF Metadata Tricks?

| Channel property | RIFF metadata chunks | LSB PCM steganography | `bytesong` (16-tone Acoustic MFSK) |
|---|---|---|---|
| Where the payload lives | Extra non-audio WAV tags | Lowest 1–2 bits of samples | **Audible musical frequencies** (`500–4800 Hz`) |
| Survives stripping WAV headers/chunks? | No (destroyed) | Yes | **Yes** (`test_07` strips into a fresh WAV) |
| Survives `±2` LSB sample dither? | N/A | **No (100% destroyed)** | **Yes (100% lossless)** |
| Survives `±512` LSB noise (10 LSBs wiped)? | N/A | **No (100% destroyed)** | **Yes (100% lossless across all 4 moods × 3 tempos)** |
| Audible changes when data changes? | No | No | **Yes — melody, chords, and drums change with the file** |

---

## Measured Verification & Honest Limits

| Check | Result (Python `3.14.4`, stdlib only) |
|---|---|
| Sprint line count (`bytesong.py`) | **`295 / 300`** counted lines, `0` lines `> 120` chars, `100%` stdlib imports, Python `3.10` syntax verified across all `.py` files |
| Modular test suite (`tests/`, `5` free files) | **37/37 PASS** (`v1..v4` framing, 4-mood `±2..±512` LSB noise sweep across `--slow`/`--musical`/`--fast`, exhaustive `v1..v4` Parseval + K/S/H zero-crosstalk proof, aliases, `demo` jukebox, ANSI/`NO_COLOR`, drum-pad `play`, `encode -`/`--key -`, real subprocesses, all 9 `examples/*.wav`) |
| Self-encode + self-decode (`bytesong.py`) | **`<= 4.5 s`** (`--musical`), bit-for-bit identical `SHA-256`, `recovered.py --help` exits `0` |
| Goertzel winner / runner-up ratio | **`69.4:1`** (`bright`/`lofi` slow & musical), **`100.0:1`** (`8bit` slow & musical, `synth` across all 3 tempos), **`20.1:1`** (`--fast` / header) |
| Click-free note boundaries & headroom | Every note edge `<= 2` (test cap `64`); peak PCM `<= 21,810 / 32,767` (test cap `24,000`) |

**Known limits (by design):**
- **Input size ceiling:** `64 KB` (`65,536 B`) max (both files and `stdin`); larger inputs fail immediately (`< 0.2 s`) with `error: limit`.
- **Lossless PCM channel only:** Survives WAV metadata stripping and `±2..±512` LSB integer noise, but is **not** designed for lossy codecs (MP3/AAC/Opus) or noisy speaker-to-microphone air-gap rooms.
- **Lightweight passphrase lock:** `--key` uses stdlib `PBKDF2-HMAC-SHA256` + SHA-256 XOR + plaintext `CRC32` for playful musical postcards—not audited production cryptography.
- **Pure-Python decode speed scales with payload:** compressible `64 KB` code decodes in `~3.2 s`; incompressible `50 KB` random binary takes `~22 s` (`--musical`/`--slow`) or `~11 s` (`--fast`).
- **Audio playback in `play` / `demo`:** Uses optional OS players (`afplay`, `pw-play`, `aplay`, `ffplay`) when available in an interactive TTY, and degrades cleanly to `[silent]` visual mode if none is installed or `--no-audio` is passed.

---

## Repository Layout

```text
bytesong.py               # Complete 295-line stdlib 4-mood codec, drum synth, jukebox & visualizer
README.md                 # Listen-first guide, quick start, architecture & limits
SPEC.md                   # Wire format (v1-v4), 4-mood & drum tables, Goertzel/Parseval math
CHANGELOG.md              # Version history (v1.0 -> v1.6)
LICENSE                   # MIT License
assets/
  pipeline.svg            # End-to-end encode/decode signal-flow diagram
  bright_vs_lofi.svg      # Bright vs. Lo-Fi orthogonal scales & bass band chart
  envelope_spectrum.svg   # Real data-generated waveform envelope & Goertzel spectrum
  terminal_preview.svg    # Verbatim locked lo-fi postcard terminal session
examples/
  README.md               # Playable gallery guide & demo/play/verify/decode commands
  chill_lofi_rain.wav     # Slow lofi · Lo-Fi Jazz + Boom-Bap (15.10 s)
  midnight_synthwave.wav  # Slow synth · Dark Synth + Four-on-the-Floor (12.10 s)
  arcade_boss_8bit.wav    # Slow 8bit · Emotional + Breakbeat (13.90 s)
  musicbox_bright.wav     # Slow bright · Pop + Chill Half-Time (11.50 s)
  hello.txt               # 70-byte plaintext sample
  hello_musical.wav       # Classic bright --musical (v1, 7.70 s)
  hello_fast.wav          # Classic bright --fast (v1, 3.78 s)
  secret_lofi.wav         # Locked lo-fi postcard (v1, 4.20 s, passphrase: rooftop)
  arcade_8bit.wav         # Classic 8-bit --musical + kick (v2, 4.70 s)
  dream_synth.wav         # Classic synth --musical + kick (v2, 4.90 s)
tests/
  helpers.py              # Shared CLI runner, Goertzel & Sprint line-counter helpers
  test_framing.py         # v1-v4 header, zlib/raw, passphrase lock & zip-bomb tests
  test_acoustic.py        # 4-mood +-512 LSB noise sweep, v1-v4 Parseval/drum/DNA, perf
  test_cli_adversarial.py # Aliases, demo jukebox, drum-pad play, ANSI/NO_COLOR, stdin/- & errors
  test_sprint_budget.py   # AST stdlib-only, <= 295 lines, 0 width penalties, Py 3.10
```

---

## AI Usage Disclosure

This project was built solo during the Code Olympics Winter Championship 2026 72-hour window with AI assistance (Antigravity using Gemini 4 and Claude models) for architecture planning, code/test iteration, and documentation review. Every contract, DSP parameter, edge-case test, and line of [`bytesong.py`](bytesong.py) was manually reviewed, executed, and verified by the author, who can explain every component end-to-end.

## License

MIT — see [`LICENSE`](LICENSE).
