# bytesong wire format and audio specification

This document describes wire versions `v1`–`v4` as implemented in
[`bytesong.py`](bytesong.py). A bytesong WAV starts with 32 fixed-tempo header
notes. The header tells the decoder how to read the body notes and recover the
original bytes.

- [Binary frame](#binary-frame): header fields, flags, compression, and locking
- [Note timing and pitch](#note-timing-and-pitch): PCM format, tempos, and frequency tables
- [Musical DNA](#musical-dna): chord progressions, note shifts, and drum grooves
- [Decoding and signal checks](#decoding-and-signal-checks): Goertzel and Parseval
- [Command-line behavior](#command-line-behavior): defaults, playback, and exit codes

## Binary frame

The frame starts with a 16-byte big-endian header (`HEADER_FMT = ">2sBBIII"`),
followed by `payload_len` body bytes. Each byte is sent as two 4-bit symbols
(`0`–`15`), high nibble first: `hi = (b >> 4) & 0x0F`, `lo = b & 0x0F`.
That makes 32 header notes and `2 * payload_len` body notes.

| Byte offset | Size (bytes) | Field | Type | Meaning |
| --- | ---: | --- | --- | --- |
| `0` | 2 | `magic` | `2s` | ASCII `b"BS"` (`0x42 0x53`). |
| `2` | 1 | `vflags` | `uint8` | Wire version in the high nibble; flags in the low nibble. |
| `3` | 1 | `hdr_crc8` | `uint8` | Low byte of the CRC32 of the other 15 header bytes. |
| `4` | 4 | `orig_len` | `uint32` | Original byte length, from `0` to `65,536`. |
| `8` | 4 | `payload_len` | `uint32` | Body length in bytes, including the salt if locked. |
| `12` | 4 | `orig_crc32` | `uint32` | `zlib.crc32(original_bytes) & 0xFFFFFFFF`. Also seeds the [Musical DNA](#musical-dna). |

Compute the header checksum without `hdr_crc8` itself:

```python
lengths_and_crc = struct.pack(">III", orig_len, payload_len, orig_crc32)
hdr_crc8 = zlib.crc32(magic + bytes([vflags]) + lengths_and_crc) & 0xFF
```

### Versions and flags

| Mask | Flag | Meaning when set |
| --- | --- | --- |
| `0x01` | `FLAG_ZLIB` | The body data is compressed with zlib. |
| `0x02` | `FLAG_FAST` | Use `--fast` for the body. Valid only in `v1` and `v2`. |
| `0x04` | `FLAG_LOFI` | Select the alternate mood for this wire version. |
| `0x08` | `FLAG_LOCKED` | The body starts with an 8-byte salt followed by locked data. |

The decoder reads `ver = vflags >> 4`. Versions `v1` and `v2` use `--musical`
when `FLAG_FAST` is clear and remain backward-compatible. Versions `v3` and
`v4` always use `--slow` and require `FLAG_FAST` to be clear.

| Wire version | Mood bit clear | Mood bit set |
| --- | --- | --- |
| `v1`, `v3` | `bright` | `lofi` |
| `v2`, `v4` | `8bit` | `synth` |

### Body length and compression

Let `pad = 8` for a locked frame and `pad = 0` otherwise. Valid headers satisfy
`pad <= payload_len <= orig_len + pad`. If `FLAG_ZLIB` is clear, then
`payload_len == orig_len + pad`.

The encoder runs `zlib.compress(data, level=9)` and uses the result only if it
is shorter than the original. Otherwise, it stores the original bytes.

The decoder calls `zlib.decompressobj().decompress(payload, orig_len + 1)` on
the compressed data after removing any lock. The initial decompression is
capped at 65,537 bytes. The decoder rejects output longer than `orig_len` or
a nonempty `unconsumed_tail` before calling `flush()`. It then requires a
complete zlib stream, no trailing data, and exactly `orig_len` output bytes.
Finally, it checks the recovered data against `orig_crc32`.

### Passphrase locking

Pass `--key <passphrase>` to lock or unlock a frame, or `--key -` to enter the
passphrase at a silent prompt. An empty passphrase returns `error: locked`.

To write a locked frame, generate an 8-byte salt with `os.urandom(8)`. Derive
the 32-byte key `dk` with
`hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, 50_000)`.
XOR the raw or compressed data with the counter-mode keystream
`SHA256(dk || uint32_be(ctr))`, then prepend the salt.

The decoder rejects a missing passphrase with `error: locked` before
demodulating the body. If the recovered data fails zlib or CRC32 validation,
it returns `error: corrupt`.

**Security scope:** This is lightweight locking for musical postcards, not
authenticated encryption. CRC32 checks integrity against accidental
corruption; it is not an authentication tag. An empty locked payload has no
ciphertext bytes after the salt.

## Note timing and pitch

The WAV uses **16,000 Hz, signed 16-bit little-endian mono PCM**. The 32 header
notes always use the `bright` scale and fixed 22 ms timing, regardless of the
body's mood and tempo. The decoder reads only the steady portion of each note
(the Goertzel core). All sample ranges below are inclusive and relative to
the start of a note.

| Region | Samples per note | Duration per note | Attack | Goertzel core | Release |
| --- | ---: | ---: | ---: | --- | ---: |
| Header (32 notes) | 352 | 22 ms | 16 samples | 320 samples (`16`–`335`) | 16 samples |
| `--slow` body | 2,400 | 150 ms | 400 samples (`0`–`399`, with drums) | 640 samples (`400`–`1039`) | 1,360 samples (`1040`–`2399`) |
| `--musical` body | 800 | 50 ms | 80 samples | 640 samples (`80`–`719`) | 80 samples |
| `--fast` body | 352 | 22 ms | 16 samples | 320 samples (`16`–`335`) | 16 samples |

The header lasts 0.704 s. The decoder expects `32 * 352 + 2 * payload_len * N`
PCM frames, where `N` is the body stride in samples per note.

![One slow note, showing the drum attack, decoder core, and release tail](assets/slow_note_anatomy.svg)

### Melody frequency table

Each nibble selects one frequency. Every frequency is a multiple of 25 Hz
and completes a whole number of cycles in a 640-sample (40 ms) core. On that
window the melody bins are orthogonal, with zero theoretical crosstalk.
`synth` uses only multiples of 50 Hz, so its bins are also orthogonal in a
320-sample (20 ms) window.

| Nibble | `bright` and `8bit` (Hz) | `lofi` (Hz) | `synth` (Hz) |
| ---: | ---: | ---: | ---: |
| `0` | 600 | 500 | 500 |
| `1` | 675 | 600 | 600 |
| `2` | 750 | 675 | 700 |
| `3` | 900 | 750 | 750 |
| `4` | 1,000 | 900 | 900 |
| `5` | 1,200 | 1,000 | 1,000 |
| `6` | 1,350 | 1,200 | 1,200 |
| `7` | 1,500 | 1,350 | 1,400 |
| `8` | 1,800 | 1,500 | 1,500 |
| `9` | 2,000 | 1,800 | 1,800 |
| `10` | 2,400 | 2,000 | 2,000 |
| `11` | 2,700 | 2,400 | 2,400 |
| `12` | 3,000 | 2,700 | 2,800 |
| `13` | 3,600 | 3,000 | 3,000 |
| `14` | 4,000 | 3,600 | 3,600 |
| `15` | 4,800 | 4,000 | 4,000 |

![Melody frequencies for the four moods and the lower chord band](assets/moods.svg)

### Mood voices and release

Harmonics are added only below the 8 kHz Nyquist limit. In the `--slow`
release, the envelope is `exp(-d * u) * (1 - u)`, where `d` is the mood's
decay constant and `u = (sample - 1040) / 1360`.

| Mood | Added harmonics (`w` is the fundamental phase) | Release decay `d` | Character |
| --- | --- | ---: | --- |
| `bright` | `0.12 * sin(2w)` | 5.0 | Kalimba pluck |
| `lofi` | `0.12 * sin(2w)` | 3.0 | Warm Rhodes ring |
| `8bit` | `0.10 * sin(3w) + 0.05 * sin(5w)` | 8.0 | NES staccato |
| `synth` | `0.10 * sin(2w)` | 1.5 | Synth pad |

## Musical DNA

Musical DNA is the progression and, for `--slow`, the drum groove selected
from `orig_crc32`. The low two bits (`orig_crc32 & 3`) select the progression;
the next two (`(orig_crc32 >> 2) & 3`) select the groove. No extra header
bytes are needed.

### Chords and note shifts

Since release v1.7, the header plays over the first chord and each body note
plays over its current bar's chord. Chord tones sit on the 50 Hz grid below
500 Hz, with an amplitude of 2,200 per tone. A bar is 8 body notes in
`--musical` and `--slow` and 16 in `--fast`.

| Index | Progression | Chord pairs in bar order (Hz) | Root offsets (`--slow` only) |
| ---: | --- | --- | --- |
| `0` (`p1`) | Pop | `200+300`, `300+450`, `250+400`, `200+350` | `(0, 3, 4, 2)` |
| `1` (`p2`) | Emotional | `250+400`, `200+350`, `200+300`, `300+450` | `(4, 2, 0, 3)` |
| `2` (`p3`) | Lo-Fi Jazz | `250+350`, `300+450`, `200+300`, `250+400` | `(1, 3, 0, 4)` |
| `3` (`p4`) | Dark Synth | `200+300`, `150+350`, `200+400`, `250+450` | `(0, 5, 3, 2)` |

In `--slow`, body note `i` uses bar `(i // 8) & 3`. If that bar's root offset
is `shift`, the encoder transmits `(n + shift) & 15` for nibble `n`. The
decoder subtracts the same offset, `(rx - shift) & 15`, before reassembling
bytes. Header notes and other tempos are not shifted.

### Phrasing and legacy accompaniment

Since release v1.7, downbeats start at full gain and other notes at `0.85×`,
with a fade toward the end. For zero-based body note `i`, `count` body notes,
and `cl` notes per bar:

```python
accent = 1.0 if i % cl == 0 else 0.85
fade = 1 - 0.5 * max(0, i + cl + 1 - count) / cl
g = round(accent * fade, 3)
```

The fade factor reaches `0.5` on the last note. A constant gain for a
note does not change the winning Goertzel bin or the Parseval ratios.

Releases v1.2–v1.6 used one bass tone per bar at amplitude 3,800 instead of
chord pairs. The bass frequencies were `300, 450, 250, 400` Hz for `bright`;
`250, 200, 300, 450` Hz for `lofi`; `300, 350, 400, 450` Hz for `8bit`; and
`200, 250, 300, 350` Hz for `synth`. The old `8bit` and `synth` arrangements
also used a 100 Hz kick in `--musical` and `--fast`. These files still decode
bit-exactly because the decoder ignores the accompaniment.

### Slow-mode grooves and drum kits

Each `--slow` bar repeats an eight-step groove. `K` is kick, `S` is snare,
`H` is closed hi-hat, and `.` is a rest.

| Index | Groove | Pattern |
| ---: | --- | --- |
| `0` (`b1`) | Boom-Bap | `K.HS.KHS` |
| `1` (`b2`) | 4-on-the-Floor | `K.H.KSH.` |
| `2` (`b3`) | Breakbeat | `K.HS..KS` |
| `3` (`b4`) | Half-Time | `K..HS..H` |

| Mood | Kick tail (Hz) | Snare noise share | Hi-hat decay (samples) |
| --- | ---: | ---: | ---: |
| `bright` | 45 | 0.7 | 35 |
| `lofi` | 40 | 0.5 | 60 |
| `8bit` | 60 | 0.9 | 18 |
| `synth` | 35 | 0.6 | 50 |

- **Kick (`0`–`399`):** Pitch-swept chirp from roughly 105 Hz above the kick
  tail toward the tail frequency. Amplitude setting: 9,000.
- **Snare (`0`–`319`):** Deterministic linear congruential generator (LCG)
  noise mixed with a 200 Hz tone according to the mood's noise share.
  Amplitude setting: 5,500.
- **Hi-hat (`0`–`159`):** High-passed LCG noise (`ns[i] - ns[i - 1]`) with the
  mood's decay. Amplitude setting: 3,200.

All drum samples are confined to the attack. With or without drums, samples
`400`–`2399` are identical. The measured combined peak was at most 20,844
against a positive PCM limit of 32,767.

## Decoding and signal checks

The decoder uses Goertzel to measure the energy in each of the 16 known
melody bins. For a core slice `x` of `M` samples and a frequency `f`:

```text
coeff = 2 * cos(2 * pi * f / 16000)
s1 = s2 = 0
for sample in x:
    s1, s2 = sample + coeff * s1 - s2, s1
power(f) = s1*s1 + s2*s2 - coeff*s1*s2
```

The decoder first probes 320 samples and stops evaluating bins when one
exceeds `0.30 * M * sum(x^2)`. That threshold is 60% of the Parseval
single-bin upper bound `0.5 * M * sum(x^2)` for an on-grid frequency. If the
probe does not clear the threshold, a note with a 640-sample core is
evaluated over that full core. This gives `--slow` and `--musical` the same
decoder window sizes even though their note durations differ.

The [acoustic tests](tests/test_acoustic.py) cover:

- **Bin separation** (`test_21`, `test_28`): Across the tested chord and drum
  combinations, the correct bin reaches at least `1.35×` the early-exit
  threshold, and all other bins stay at or below 8% of it. The full-core
  winner-to-runner-up ratio is at least `69:1` for `--slow` and `--musical`
  and at least `20:1` for `--fast`. The `synth` 320-sample probe reaches at
  least `99:1` at every tempo.
- **Noise tolerance** (`test_20`, `test_27`): The tests recover the original
  bytes under injected noise ranging from `±2` to `±512` PCM steps (LSBs).

## Command-line behavior

| Command | Alias | Purpose |
| --- | --- | --- |
| `encode` | `e` | Turn a file, stdin, or inline text into a WAV. |
| `decode` | `d` | Recover the original bytes. Without `-o`, print UTF-8 text or return `error: format` for non-UTF-8 data. |
| `verify` | `v` | Compare decoded bytes with the original file or stdin. |
| `inspect` | `i` | Show header metadata, a pitch preview, and the minimum full-core winner-to-runner-up ratio (`MARGIN`) across inspected notes. |
| `play` | `p` | Show the visualizer and optionally play a WAV. |
| `demo [num\|name]` | — | List the bundled examples or play one by number or name. |

Inline text (`encode -t "..."`) defaults to `--slow` unless `--fast` is
passed. Files and stdin default to `--musical`; use `--slow` or `--fast` to
override it.

| `encode` input | Default output when `-o` is omitted |
| --- | --- |
| Inline text (`-t`) or stdin (`-`) | `postcard.wav` |
| File path | `<stem>.wav` |
| WAV file path | `<stem>.bytesong.wav`, leaving the input untouched |

`encode -` and `verify -` read raw bytes with
`sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)`. The read takes at most
65,537 bytes so the CLI can reject inputs over 65,536 bytes with
`error: limit` before writing output.

### Playback and visualizer

On a TTY, `play` and `demo` analyze the current note with `goertzel_powers` at
20 frames per second. The seven-row display redraws in place and uses a
76-column box layout. Non-TTY playback prints a single frame.

| Row | What it shows |
| --- | --- |
| `SPEC` | A 16-bar Goertzel spectrum with a 24-bit color gradient on supported terminals. |
| `NOTE` | A scrolling melody line of up to 66 recent pitches. |
| `BEAT` | `[KICK]`, `[SNARE]`, and `[HAT]` pads, the chord frequencies, and the groove for `--slow`. |
| `PROG` | A progress bar and elapsed time. |
| `TEXT` | Decoded text revealed in step with the body notes, or `[locked]`. |

For open songs, the `TEXT` row reveals the first
`len(text) * (note + 1) // body_notes` characters during the body and shows the
last 64 revealed characters. Non-printable characters appear as spaces.
Locked songs are inspected without decoding their payload.

`inspect` shows the progression in its `DNA` row and adds the groove name
for `--slow`. The visualizer title shows both names for `--slow` (for example,
`Lo-Fi Jazz + Boom-Bap`). For recordings made before release v1.7, these
names describe what the current encoder would select from the checksum, not
the old bass accompaniment.

Audio runs in a separate process. Playback chooses the first available player
from `afplay`, `pw-play`, `aplay -q`, and `ffplay -nodisp -autoexit`. On Windows
it can fall back to a child Python process running
`winsound.PlaySound(path, SND_FILENAME)`. The display reports `[silent]` when
audio cannot start, output is not a TTY, or `--no-audio` is passed.

### Exit codes and output

| Code | Meaning | Output |
| ---: | --- | --- |
| `0` | Success | Result cards use 78-column 24-bit ANSI on a UTF-8 TTY, or plain rows up to 80 columns when piped or with `NO_COLOR=1`. `decode` without `-o` prints UTF-8 text instead. |
| `1` | Codec error or a closed stdout pipe | Codec errors print `bytesong: error: <category>: <message>` to stderr without a traceback. A closed pipe exits silently. |
| `2` | Invalid CLI arguments | Standard `argparse` usage message on stderr, including when no command is given. |
| `130` | Interrupted (Ctrl+C) | No traceback. |

Codec error categories: `io`, `limit`, `format`, `truncated`, `corrupt`,
`mismatch`, and `locked`.
