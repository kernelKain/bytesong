# Changelog

Notable changes to bytesong during the Code Olympics — Winter Championship
2026 Sprint build. Test results and line counts below are snapshots from
each release.

## v1.8 — 2026-12-21

- **Musical DNA names.** `inspect` gained a `DNA` row that names the chord
  progression and, for `--slow` songs, the drum groove. The `--slow` playback
  title now shows names such as `Lo-Fi Jazz + Boom-Bap` instead of `p3·b1`.
- **Melody in the visualizer.** The new `NOTE` row traces the last 66 pitches.
  The display is now seven rows tall and redraws in place on a terminal.
- **Documentation.** Rewrote the README around the Sprint rules, how to run
  the codec, design decisions, error handling, tests, limits, and AI use.
  Added visuals from actual output and song data: the playback screen, a
  locked session, the `chill_lofi_rain.wav` song map, slow-note anatomy, mood
  frequencies, and an updated pipeline. Removed two outdated bass diagrams.
- **Verification.** 42/42 tests passed; 299 of 300 counted lines, with no
  width penalties. Added coverage for the DNA names of the four showcase tracks
  and the growing `NOTE` row. The budget test now uses the official 300-line
  limit instead of the earlier 295-line internal cap.

## v1.7 — 2026-12-21

- **Chord pads at every tempo.** `--musical` and `--fast` now use the same
  two-note progressions as `--slow`, replacing the single bass note and
  100 Hz kick. `MOODS` entries now hold the scale, harmonics, color, and drum
  kit. Older files still decode bit-exactly because the decoder ignores the
  accompaniment.
- **Arrangement.** The header plays over the first chord. Bar downbeats are
  accented (`1.0×` versus `0.85×`), and the fade factor reaches `0.5×` at the
  end. Each mood has its own slow drum kit. The four showcase tracks were
  regenerated from the same messages, keeping their CRC32-based DNA and
  durations.
- **Karaoke.** `play` and `demo` reveal an open song's message as it plays.
  Locked tracks show `[locked]` without decoding the payload; non-printable
  characters appear as spaces instead of reaching the terminal.
- **Windows audio.** Playback falls back to a child Python process using
  the standard library's `winsound`. This fallback was tested with a mock.
- **CLI fixes.** `e song.wav` without `-o` writes `song.bytesong.wav` instead
  of overwriting the input. A closed stdout pipe exits silently with `1`;
  Ctrl+C exits with `130` and no traceback. Invalid WAV chunk sizes that
  raised `RuntimeError` now return `error: format`.
- **Removed.** Dropped `--ascii` because pipes, redirects, and `NO_COLOR=1`
  already disable color. The pitch roll still falls back to ASCII on
  non-UTF-8 terminals. Removed the legacy test-only aliases `GOERTZEL_COEFFS`,
  `LOFI_COEFFS`, `BASS_FREQS`, `LOFI_BASS`, `FrameHeader.lofi`, and `lofi=`.
- **Verification.** 41/41 tests passed; 295 of 300 counted lines, with no
  width penalties. Coverage included 500 seeded malformed WAVs, 65 chord
  and timing tables, accent and fade invariance, drum isolation, karaoke
  for open and locked files, binary text handling, mocked `winsound`, and
  the CLI fixes above. Added comments explaining the DSP, framing, and
  security decisions without increasing the counted lines.

## v1.6 — 2026-12-21

- **Slow tempo.** Added `--slow` at 150 ms per note (2,400 samples), with a
  400-sample attack, 640-sample decoder core, and 1,360-sample release.
  The pitch-swept kick (150 to 45 Hz), noise-and-tone snare, and metallic
  hi-hat are confined to the attack, leaving the core unchanged.
- **Musical DNA.** Wire versions `v3` and `v4` use `orig_crc32` to select
  one of four two-note chord progressions below 500 Hz and one of four
  eight-step drum grooves. The `--slow` melody follows the chord through
  reversible nibble shifts. No new header bytes were needed; `v1` and `v2`
  WAVs still decode.
- **CLI and playback.** Added `e`, `d`, `v`, `i`, and `p` aliases and made
  `encode -o` optional (`postcard.wav` or `<stem>.wav`). Inline text defaults
  to `--slow`, while file input stays `--musical`. Added the `demo` jukebox for
  `examples/*.wav`, with a non-interactive listing when piped. The visualizer
  gained a three-stop, 24-bit gradient spectrum, drum pads, chord frequencies,
  the groove pattern, and a DNA tag. The display stays within 80 columns,
  without ANSI in pipes, with `--ascii`, or with `NO_COLOR=1`.
- **Showcase.** Added `musicbox_bright.wav`, `chill_lofi_rain.wav`,
  `arcade_boss_8bit.wav`, and `midnight_synthwave.wav` alongside five existing
  songs. The new tracks cover all four moods, progressions, and grooves.
  Updated the README, specification, and examples guide.
- **Verification.** 37/37 tests passed; 295 of 300 counted lines, with no
  width penalties. Added coverage for `v3`/`v4` framing, attack-only drums,
  slow-mode bin separation and recovery under noise up to `±512` LSB, aliases,
  `demo`, and the visualizer.

## v1.5 — 2026-12-21

- **Four audio moods.** Added `8bit` and `synth` alongside `bright` and
  `lofi`, and moved the settings into `MOODS`. `8bit` used NES-style third
  and fifth harmonics (`0.10` and `0.05`), walking bass, and a 100 Hz kick
  on beats 1 and 3. `synth` used a 50 Hz frequency grid, sub-bass, and a 100 Hz
  kick on beat 1. The `synth` margin was at least `100.0:1` at both tempos.
  Wire version `v2` added the two moods while preserving `v1` playback and
  decoding.
- **Terminal playback.** Added 78-column, 24-bit ANSI result cards on UTF-8
  terminals and a 20 FPS visualizer via `play` or `encode --play`. It showed
  a 16-bar Goertzel spectrum, winning frequency, chord bass, beat pulse, and
  progress. Audio used an optional OS player (`afplay`, `pw-play`, `aplay`,
  or `ffplay`), with a `[silent]` fallback. Pipes, `--ascii`, and `NO_COLOR=1`
  disabled ANSI.
- **Examples.** Added `arcade_8bit.wav` and `dream_synth.wav`.
- **Verification.** 33/33 tests passed; 295 of 300 counted lines, with no
  width penalties. Tested 784 mood, tempo, chord, and kick combinations,
  noise from `±2` to `±512` LSB across all four moods, terminal color, and
  playback through both commands.

## v1.4 — 2026-12-21

- **Pipe input.** `encode -` and `verify -` accept raw stdin, read at most
  65,537 bytes to detect oversized input, and label it `<stdin>` in the
  results.
- **Silent passphrase prompt.** `--key -` uses the standard library's
  `getpass` prompt. Empty passphrases return `error: locked`.
- **Documentation.** Added a bright/lofi frequency diagram, fixed text
  spacing in all four diagrams, and added a listening guide and a comparison
  with steganography. Added comments on the DSP and security choices.
- **Verification.** 30/30 tests passed; counted lines fell from 294 to 292
  of 300. Added noise sweeps from `±2` to `±512` LSB, 272 Parseval cases, CLI
  subprocess exit-code tests (`0`, `1`, and `2`), example WAV verification,
  stdin and passphrase tests, and Python 3.10 syntax checks for tests. Fixed
  an intermittent `--fast` bass-measurement check.

## v1.3 — 2026-12-20

- **Text postcards.** `encode -t` (`--text`) accepts inline text. `decode`
  without `-o` writes UTF-8 to stdout; non-UTF-8 payloads return
  `error: format`.
- **Passphrase locking.** `--key` sets `FLAG_LOCKED` (`0x08`) and stores an
  8-byte random salt before the locked data. The format uses
  PBKDF2-HMAC-SHA256 (50,000 iterations) and a counter-mode SHA-256 XOR
  stream. A missing key returns `error: locked` before body demodulation.
- **Lo-fi mood.** `--mood lofi` uses `FLAG_LOFI` (`0x04`), a 500–4,000 Hz
  minor pentatonic scale, and an `i–VI–III–VII` bass line (`250`, `200`,
  `300`, `450` Hz). Goertzel bin separation was `69.4:1` in `--musical`
  mode and `20.8:1` in `--fast` mode.
- **Docs and tests.** Added this changelog, the wire specification, diagrams
  from actual data, and playable WAVs. Split the test suite into five modules.
- **Verification.** 25/25 tests passed; 294 of 300 counted lines, with no
  counted lines added by documentation or tests. The decoder probes 320
  samples from the note core, with a 640-sample fallback.

## v1.2 — 2026-12-20

- **Two-voice synthesis.** Added an `I–V–vi–IV` bass line (`300`, `450`,
  `250`, `400` Hz) and a Nyquist-safe second harmonic at `0.12` amplitude.
  Notes kept zero-amplitude edges and a peak of at most 24,000.
- **Signal inspection.** The new `MARGIN` row reports the lowest
  winner-to-runner-up Goertzel energy ratio across the inspected notes.

## v1.1 — 2026-12-20

- **Adversarial checks.** Added 16 cases covering `±2` LSB dither,
  decompression bounds, truncated or corrupt WAVs, and Sprint syntax and
  line-budget rules.
- **Documentation.** Added a README for Sprint judges.

## v1.0 — 2026-12-19

- **First codec and CLI.** Added a 16-byte self-checking header (`>2sBBIII`),
  automatic raw-or-zlib storage, a 16-tone just-intonation pentatonic WAV
  synthesizer, and Goertzel decoding from the center of each note.
  The CLI shipped with `encode`, `decode`, `verify`, and `inspect`, plus a
  64-note terminal pitch roll.
