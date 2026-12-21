# Bytesong — Turn Any File Into a Playable Chiptune Song

Encode any file, piped stream, or short message (up to 64 KB) into a pleasant chiptune `.wav` track — and decode that audio back into the exact original bytes, bit for bit.

Built in a single Python file (**299 / 300** Sprint lines) with zero external dependencies, Bytesong maps every 4 bits of data to one of 16 mutually orthogonal pentatonic notes. Chords and drums are layered strictly outside the decoder's frequency and time windows, while Goertzel single-bin detection and CRC32 checks guarantee lossless recovery.

**Track:** Code Olympics Winter 2026 — **Sprint** (`<= 300` counted lines) · **Tech Stack:** Python 3.10+ · **Dependencies:** Standard library only (`0` external packages)

[![Watch the Bytesong demo on YouTube](https://img.youtube.com/vi/dywkeVZlIts/maxresdefault.jpg)](https://youtu.be/dywkeVZlIts)
*Watch the Bytesong demo video on YouTube: [`https://youtu.be/dywkeVZlIts`](https://youtu.be/dywkeVZlIts)*

![bytesong play: the song types out its own hidden message while it plays](assets/play_screen.svg)

## Demo, Write-Up & Documentation

- **Demo video (YouTube):** [Watch on YouTube](https://youtu.be/dywkeVZlIts)
- **Live audio & karaoke showcase (YouTube):** [Watch 8-track showcase](https://youtu.be/OuNy3x3JyNo)
- **Full write-up (DEV.to):** [I turned files into lo-fi chiptune music that decodes back bit-for-bit](https://dev.to/kernelkain/i-turned-files-into-lo-fi-chiptune-music-that-decodes-back-bit-for-bit-13p9)
- **Documentation:** [`SPEC.md`](SPEC.md) (wire & audio spec) · [`EXPERIMENTS.md`](EXPERIMENTS.md) (real-file lab & benchmarks) · [`examples/README.md`](examples/README.md) (9 curated songs) · [`CHANGELOG.md`](CHANGELOG.md) (version history)

## Sprint Line Budget

`sprint_count.py` is the official Code Olympics Sprint line counter. It checks that all non-blank, non-comment source lines across the repository stay within the 300-line cap (docstrings, comments, blank lines, and `tests/` are excluded):

```text
$ python3 sprint_count.py .
   299  bytesong.py
   299  TOTAL of 300: inside the limit
        6 test file(s) not counted
```

## Try It in 60 Seconds

No install, no virtual environment, no network, and no API keys. Run this sequence from top to bottom to experience every feature in order:

```bash
# 1. Clone the repository
git clone https://github.com/kernelKain/bytesong.git && cd bytesong

# 2. Launch the interactive jukebox over 9 curated songs (pick a number/name, or Enter to quit)
python3 bytesong.py demo

# 3. Encode a secret message into a locked lo-fi song and play it live
python3 bytesong.py e -t "Meet at the rooftop at 9pm!" --mood lofi --key rooftop --play

# 4. Verify lock protection: no key or wrong key fails cleanly; right key prints the message
python3 bytesong.py d postcard.wav                 # exit 1: error: locked
python3 bytesong.py d postcard.wav --key wrong     # exit 1: error: corrupt
python3 bytesong.py d postcard.wav --key rooftop   # prints: Meet at the rooftop at 9pm!

# 5. Inspect header metadata, Musical DNA, Goertzel signal margin, and pitch roll
python3 bytesong.py i postcard.wav

# 6. Self-encoding proof: encode bytesong.py itself, verify, decode, compare, and run the copy
python3 bytesong.py e bytesong.py -o /tmp/bytesong.wav
python3 bytesong.py v bytesong.py /tmp/bytesong.wav
python3 bytesong.py d /tmp/bytesong.wav -o /tmp/recovered.py
cmp bytesong.py /tmp/recovered.py && echo "identical"
python3 /tmp/recovered.py --help

# 7. Run the full offline test suite (42 tests, ~55 s)
python3 -m unittest discover -s tests -v
```

## Live Audio & Visualizer Showcase

Watch an unedited live terminal and audio showcase playing 8 real Bytesong tracks across all 4 moods (`bright`, `lofi`, `synth`, `8bit`) and all 3 tempos (`slow`, `musical`, `fast`), decoding each track's hidden bytes live as karaoke text.

[![Watch the Bytesong Live Audio Showcase on YouTube](https://img.youtube.com/vi/OuNy3x3JyNo/maxresdefault.jpg)](https://youtu.be/OuNy3x3JyNo)
*Watch the live audio & karaoke showcase on YouTube: [`https://youtu.be/OuNy3x3JyNo`](https://youtu.be/OuNy3x3JyNo)*

## Commands & Options

| Command | Alias | What it does |
|---|---|---|
| `encode <file>` / `encode -t "text"` / `encode -` | `e` | Encodes a file, inline text, or stdin into 16-bit mono 16 kHz `.wav`. Text defaults to `--slow` (`postcard.wav`); files/stdin default to `--musical` (`<name>.wav`, or `<name>.bytesong.wav` for `.wav` inputs so inputs are never overwritten). |
| `decode <wav>` | `d` | Recovers exact bytes (auto-detects tempo, mood, and lock). Prints UTF-8 to stdout when `-o` is omitted. |
| `verify <file> <wav>` | `v` | Decodes and confirms a `.wav` matches `<file>` bit-for-bit. |
| `inspect <wav>` | `i` | Fast read-only preview of header, Musical DNA, Goertzel signal margin, and first 64 notes. |
| `play <wav>` | `p` | Live 20 FPS terminal visualizer (16-bar spectrum, melody line, drum pads, progress, karaoke text) synced to OS audio. |
| `demo [num\|name]` | — | Interactive jukebox over the 9 songs in [`examples/`](examples/README.md). |

### Options

| Flag | Description |
|---|---|
| `--mood bright\|lofi\|8bit\|synth` | Selects the musical scale, harmonic timbre, color theme, and drum kit. |
| `--slow` / `--fast` | Sets note speed to `150 ms/note` (with drums & groove) or `22 ms/note`. Default for files is `50 ms/note` (`musical`). |
| `--key <pass>` / `--key -` | Locks or unlocks a song with a passphrase. Use `-` to enter it silently via `getpass` (kept out of shell history). |
| `--play` | Plays the song immediately after encoding. |
| `--no-audio` | Runs the `play` or `demo` terminal visualizer without audio playback. |

Color boxes render automatically on interactive UTF-8 terminals; pipes, redirects, and `NO_COLOR=1` output clean `<= 80`-column plain text.

## How It Works & Main Engineering Decisions

![Bytesong encode and decode pipeline](assets/pipeline.svg)

| Decision | Why |
|---|---|
| **16 notes on multiples of 25 Hz** | Each 25 Hz pitch fits a whole number of wave cycles inside the 40 ms decode window, so notes never bleed into each other. |
| **Goertzel instead of a full FFT** | We only check 16 known pitches, so a tiny 2-line loop is much faster and simpler than an FFT — and stops early as soon as one pitch clearly wins. |
| **Chords below 500 Hz, drums in the first 25 ms** | Chords stay lower than every melody note, and drums finish before the decoder starts listening (at 25 ms), so music never corrupts the data. |
| **Musical DNA from the file's CRC32** | The header already stores a CRC32 checksum, so we reuse 4 of its bits to pick the chord progression and drum groove for free. Change 1 byte, get a different song. |
| **Fixed-tempo header (v1–v4 compatible)** | The first 32 notes always play at one fixed speed and scale so the decoder can read the mood, tempo, and lock flag before decoding the rest — keeping older `.wav` files working. |

![Anatomy of one --slow note: drum window, Goertzel core, and release tail](assets/slow_note_anatomy.svg)

<details>
<summary>Real song note map &amp; 4-mood frequency plan</summary>

![Map of every note in examples/chill_lofi_rain.wav](assets/song_map.svg)
![Frequency plan of the four moods](assets/moods.svg)

</details>

## Robustness & Tests

Every bad input returns a one-line typed error on `stderr` with exit code `1`, zero tracebacks, and no partial output files:

| Hostile / Edge Input | Behavior |
|---|---|
| File or stdin `> 64 KB` | Rejected before full read (`error: limit`) |
| Non-WAV, wrong sample rate/channels, or forged chunk size | Rejected cleanly (`error: format`) |
| Truncated WAV | Rejected cleanly (`error: truncated`) |
| Flipped bits, noise bursts, wrong key, or forged zlib bomb | Rejected via header CRC8, bounded `orig_len + 1` zlib cap, and CRC32 (`error: corrupt`) |
| Locked song without key / binary decoded without `-o` | `error: locked` (before audio decode) / `error: format` (hint to pass `-o`) |
| `Ctrl+C` / closed pipe (`bytesong d song.wav \| head`) | Exit `130` / quiet exit, no traceback; binary control bytes sanitized in `play` |

The **42 `unittest` cases** (`python3 -m unittest discover -s tests -v`) cover:
- **Acoustics:** `±2..±512` LSB noise sweeps (0 bit errors across all moods/tempos), 65-table Parseval proofs, zero drum crosstalk, gain invariance.
- **Fuzzing:** 500 seeded hostile WAVs (bit flips, noise, truncation, garbage, forged headers) — every case exits `0` (exact bytes) or `1` (typed error). This caught a real stdlib `wave` `RuntimeError` on malformed chunk sizes.
- **CLI, Sprint rules & examples:** real subprocess exit codes, `stdin`/`getpass`, `NO_COLOR`, fake-TTY `play`/`demo`/karaoke, mocked Windows `winsound`, overwrite guard, stdlib-only AST check, `<= 300` lines, Python 3.10 syntax, and all 9 committed `examples/*.wav`.
- **Real-file lab experiments:** see [`EXPERIMENTS.md`](EXPERIMENTS.md) for measured compression-vs-duration charts, the 1-character Musical DNA butterfly effect, the 3-tempo / 4-mood Goertzel signal-margin matrix, `.pyc` binary & nested `.wav` round trips, and all 6 CLI error categories.

## Where the 300 Lines Go

| Module Area | Functions | Lines |
|---|---|---|
| Constants, scales, moods, Musical DNA tables, helpers | module level | 36 |
| Header, auto raw/`zlib`, and PBKDF2 passphrase lock | `CodecError`, `_check`, `nibbles_to_bytes`, `_xor_stream`, `pack_frame`, `unpack_header`, `unpack_payload` | 44 |
| Synthesizer, drum kits, and WAV writer | `_drum_buf`, `_note_table`, `encode_pcm`, `write_wav_pcm` | 36 |
| WAV reader and Goertzel/Parseval decoder | `read_wav_pcm`, `goertzel_powers`, `_decode_nibbles`, `decode_pcm` | 39 |
| ANSI/plain result cards, live visualizer, and jukebox | `_box`, `_show`, `_play_wav`, `_demo` | 68 |
| CLI parser, I/O guards, and error boundary | `_resolve_key`, `_read_in`, `build_parser`, `main` | 76 |
| **Total** | | **299** |

## Limits

- **64 KB cap:** Larger inputs fail immediately with `error: limit`.
- **Lossless WAV channel only:** Survives copying, metadata stripping, and `±512` LSB sample noise, but not lossy codecs (MP3/AAC/Opus) or speaker-to-mic recording.
- **Lightweight lock:** `--key` uses PBKDF2-HMAC-SHA256 + SHA-256 XOR stream with a plaintext CRC32 — great for postcards, not audited cryptography.
- **Audio playback:** Uses `afplay`, `pw-play`, `aplay`, `ffplay`, or stdlib `winsound` on Windows (Windows path tested via mocks); falls back to `[silent]` visualizer if none is installed.

## Repository Layout

| Path | Description |
|---|---|
| [`bytesong.py`](bytesong.py) | The complete program (299 counted lines, Python stdlib only) |
| [`tests/`](tests/) | 42 `unittest` cases including 500-case hostile-WAV fuzzing (excluded from Sprint count) |
| [`examples/`](examples/README.md) | 9 real `bytesong` `.wav` tracks (`v1.3–v1.7`) + listening guide |
| [`assets/`](assets/) | Diagrams, terminal captures, and measured lab charts from real program output |
| [`SPEC.md`](SPEC.md) | Wire format, scales, Musical DNA, Goertzel math, and CLI exit codes |
| [`EXPERIMENTS.md`](EXPERIMENTS.md) | Real-file lab experiments, benchmarks, and measured signal-margin matrix |
| [`CHANGELOG.md`](CHANGELOG.md) | Release history across the build window |
| [`LICENSE`](LICENSE) | MIT license |

## How I Used AI

Built solo inside the 72-hour window using Antigravity (Gemini 4):

- **Day 1 (Planning & Design):** Picked the Sprint lane and concept; collaborated with AI on the 16-byte header, orthogonal 25 Hz pitch grid, and test plan.
- **Day 2 (Build & Iteration):** AI drafted code and tests in small commits while I controlled scope, enforced the 300-line Sprint cap, ran the CLI, and listened to the songs (which drove the chords, moods, and drums).
- **Day 3 (Hardening & Review):** Added karaoke/DNA polish, fixed bugs surfaced by the 500-case fuzz suite, performed a line-by-line review of `bytesong.py`, verified fresh clones, and recorded the demo.

## License

MIT ([`LICENSE`](LICENSE)).
