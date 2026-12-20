# Changelog

All notable changes to `bytesong` during the Code Olympics — Winter Championship 2026 (Sprint lane) build window.

## v1.6 — 2026-12-21
- **Slow Groovy Tempo (`--slow`, `150 ms/note`), Attack-Window Drums, & File-Unique Musical DNA (`v3`/`v4` Header):** Added `N_SLOW = 2400` (`0..399` attack, `400..1039` clean Goertzel core, `1040..2399` mood-specific release tails), synthesized pitch-swept 808 Kick (`150 → 45 Hz`), LCG noise+body Snare, and metallic Hi-Hat strictly in `0..399` (`0` sample diff in the decode window), and `orig_crc32`-seeded Musical DNA (`4` two-note `< 500 Hz` orthogonal chord progressions, `4` eight-step drum grooves, and lossless chord-following melodic transposition `(n ± bar_shift) & 15`) with zero extra header bytes and 100% `v1`/`v2` compatibility. Inline `-t` postcards auto-default to `--slow`; files stay `--musical`.
- **Short CLI Aliases, Optional `-o`, `demo` Jukebox, & 24-Bit Drum-Pad Visualizer (`295 / 300` lines, `0` penalties):** Added one-letter aliases (`e`, `d`, `v`, `i`, `p`), optional `-o` smart defaults (`postcard.wav` / `<stem>.wav`), built-in `demo [num|name]` interactive/non-TTY-safe jukebox over `examples/*.wav`, and upgraded `play` with a 3-stop 24-bit gradient 16-bar EQ, live `[KICK] [SNARE] [HAT]` drum pads, chord Hz, groove pattern, and musical DNA tag (`<= 80` visible cols, zero ANSI on pipes/`--ascii`/`NO_COLOR`).
- **Curated `--slow` Showcase Gallery & Expanded Verification (`37/37` tests):** Added 4 curated `--slow` tracks (`musicbox_bright.wav`, `chill_lofi_rain.wav`, `arcade_boss_8bit.wav`, `midnight_synthwave.wav` — showcasing all 4 moods × 4 progressions × 4 grooves alongside the 5 existing `v1`/`v2` tracks), expanded `0`-line `tests/` to 37 cases covering `v3`/`v4` framing, attack-window drum zero-crosstalk, exhaustive `--slow` Parseval & `±512` LSB noise proofs, aliases, `demo` jukebox, and drum-pad deck, and synced `README.md`, `SPEC.md`, and `examples/README.md`.

## v1.5 — 2026-12-21
- **4 Orthogonal Audio Moods + `100 Hz` Rhythmic Kick (`v1`/`v2` Header):** Refactored scales into table-driven `MOODS` and added `8bit` (NES odd harmonics `0.10*sin(3w) + 0.05*sin(5w)` + walking bass + beat-1/3 `100 Hz` kick) and `synth` (`50 Hz`-grid scale + sub-bass + beat-1 `100 Hz` kick, `100.0:1` margin in both `--musical` and `--fast`) using backward-compatible `VERSION = 2` (`v1` `examples/*.wav` stay 100% compatible).
- **100%-Stdlib ANSI Mood Cards & Live 20 FPS Beat Visualizer (`play` / `encode --play`):** Added 78-col mood-tinted 24-bit ANSI boxed cards on UTF-8 TTYs (automatically emitting zero ANSI escape codes on pipes, `--ascii`, or `NO_COLOR=1`) and `play <wav>` / `encode --play` rendering a real-time 16-bar Goertzel spectrum, winning Hz, chord bass, beat pulse, and progress bar synced to optional OS audio playback (`afplay`/`pw-play`/`aplay`/`ffplay`, `[silent]` fallback) inside **`295 / 300`** counted lines (`0` width penalties).
- **Expanded `0`-Line Verification & Examples (`33/33` tests):** Upgraded Parseval proof to all `784` mood/tempo/chord/kick configs (with `100 Hz` kick verification), expanded `±2..±512` LSB noise sweep across all 4 moods, added ANSI/`NO_COLOR` and `play`/`encode --play` tests, and added playable `examples/arcade_8bit.wav` and `examples/dream_synth.wav`.

## v1.4 — 2026-12-21
- **UNIX Pipe & Silent Passphrase Ergonomics:** Added raw `stdin` input (`encode -` / `verify -`, bounded at `65,537 B` with `<stdin>` Swiss display label) and silent stdlib `getpass.getpass` prompting (`--key -`, rejecting empty passphrases with `error: locked`) while trimming `bytesong.py` from `294` → **`292 / 300`** counted lines and adding standalone DSP/security *why*-comments.
- **Expanded `0`-Line Verification Suite (`30/30` tests):** Added `±2..±512` LSB noise-tolerance sweep (wiping up to 10 LSBs per sample), permanent exhaustive 272-config Parseval proof, real OS subprocess CLI (`exit 0/1/2`), committed `examples/*.wav` verification, `encode -`/`--key -` tests, Python `3.10` AST checks across all `tests/*.py`, and fixed a `6.25%` `--fast` bass-measurement test flake.
- **Visual & README Polish:** Added `assets/bright_vs_lofi.svg` comparing both orthogonal scales and the `< 500 Hz` bass band, fixed SVG text bounds/spacing across all 4 diagrams, and added a "Listen First" guide and anti-steganography comparison table to `README.md`.

## v1.3 — 2026-12-20
- **Musical Secret Postcards:** Added inline `-t` / `--text` input on `encode` and direct UTF-8 `stdout` output on `decode` when `-o` is omitted (with a clean `error: format` guard for non-UTF-8 binary payloads).
- **Passphrase Locking (`--key`):** Activated `FLAG_LOCKED = 0x08` with an 8-byte random salt (`os.urandom(8)`), `PBKDF2-HMAC-SHA256` (`50,000` iterations), and counter-mode SHA-256 XOR stream; fast-fails missing keys with `error: locked` before body demodulation.
- **Lo-Fi Mood (`--mood bright|lofi`):** Activated `FLAG_LOFI = 0x04` using an orthogonal Minor Pentatonic scale (`500..4000 Hz`) and `i–VI–III–VII` bass (`250, 200, 300, 450 Hz`) with `69.4:1` (`--musical`) / `20.8:1` (`--fast`) Goertzel separation.
- **Modular Test Suite & Documentation:** Split `tests/` into 5 focused modules (`helpers.py`, `test_framing.py`, `test_acoustic.py`, `test_cli_adversarial.py`, `test_sprint_budget.py`, 25/25 passing) and added `SPEC.md`, `CHANGELOG.md`, real-data `assets/*.svg`, and playable `examples/*.wav` (`0` extra counted Sprint lines; `bytesong.py` at `294 / 300` lines, with steady-center `320`-sample Goertzel probe + `640`-sample fallback).

## v1.2 — 2026-12-20
- **Two-Voice Chiptune Synth:** Layered an orthogonal `I–V–vi–IV` bassline (`300, 450, 250, 400 Hz`) and Nyquist-safe `0.12` 2nd harmonic onto body notes while keeping peak amplitude `<= 24,000` and click-free `0`-amplitude edges.
- **Live Acoustic Proof:** Added the `MARGIN` row to `inspect` reporting the measured minimum winner/runner-up Goertzel energy ratio across inspected notes.

## v1.1 — 2026-12-20
- **Adversarial Verification & Docs:** Added the 16-case adversarial evaluation matrix (`±2` LSB dither, zip-bomb bounds, truncated/corrupt WAVs, Sprint AST/line-budget checks) and judge-ready `README.md`.

## v1.0 — 2026-12-19
- **Initial Codec & CLI:** Implemented the 16-byte self-checking binary header (`>2sBBIII`), auto raw-vs-`zlib` selection, 16-tone Just-Intonation pentatonic `.wav` synth, center-slice Goertzel demodulator, and 4-subcommand CLI (`encode`, `decode`, `verify`, `inspect`) with 64-note terminal pitch roll.
