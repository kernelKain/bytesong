# Bytesong Lab Experiments & Real-File Benchmarks

Beyond the 42 automated `unittest` cases in [`tests/`](tests/), Bytesong was tested end-to-end on real files — everyday Python scripts, compiled `.pyc` bytecode, multilingual UTF-8 with control characters, high-entropy random data, passphrase-locked songs, a nested `.wav` inside a `.wav`, an exact 64 KB boundary file, and intentionally oversized or malformed inputs.

Every valid sample ran the full verification loop: **encode → inspect → play → decode → verify → execute**.

**Related docs:** [`README.md`](README.md) · [`SPEC.md`](SPEC.md) · [`examples/README.md`](examples/README.md) · [`CHANGELOG.md`](CHANGELOG.md) · [8-Track Live Audio Showcase (YouTube)](https://youtu.be/OuNy3x3JyNo)

---

## 1. Song Duration Depends on Compressibility, Not Raw File Size

![Original size vs encoded payload and song duration across all 11 real-file samples](assets/bytesong-compression-vs-duration.svg)

At any fixed tempo, song length is determined by the **stored payload size** (`0.704 s` fixed 32-note header + `2 notes` per stored byte). During encoding, `bytesong.py` runs `zlib` compression (`level 9`) and keeps the compressed stream only when it is strictly smaller than the raw input; otherwise it falls back to `raw` storage automatically.

That produces three counterintuitive results on real files:

- **A 10 KB script makes a shorter song than a 401 B script.** A repetitive 225-line script (`10,307 B`) compressed by **97.7%** down to `236 B`, yielding a `71.5 s` `--slow` song — **22 seconds shorter** than a 401 B everyday script (`309 B` compressed, `93.4 s`).
- **The maximum 64 KB file fits in under 2.5 minutes.** A structured `65,536 B` boundary script shrank by **99.3%** to `465 B` (`140.2 s` in `--slow`).
- **Incompressible data is never bloated.** On both a `32 B` one-liner and a `2,080 B` high-entropy binary/random script, `zlib` would have added framing overhead (`40 B` and `2,091 B`). Bytesong chose `raw` automatically, leaving the `2 KB` random file with **4.5× more encoded bytes** than the `64 KB` compressible file.

---

## 2. Touch One Character, Get a Different Song (Musical DNA & Salted Locks)

![Musical DNA butterfly effect from a one-character edit and random salt melody fingerprints](assets/bytesong-musical-dna-comparison.svg)

Every track derives its **Musical DNA** from the lowest 4 bits of the file's `CRC32` checksum — costing zero extra header bytes:

- **Bits `0–1` → Chord progression** (all tempos): `Pop`, `Emotional`, `Lo-Fi Jazz`, or `Dark Synth`.
- **Bits `2–3` → Drum groove** (`--slow` only): `Boom-Bap`, `4-on-the-Floor`, `Breakbeat`, or `Half-Time`.

Measured behaviors across real samples:

- **One-character butterfly effect:** Changing a single digit in a 401 B Python script (`2 + 2` → `2 + 3`) kept the exact same file size (`401 B`), compressed payload (`309 B`), note count (`650`), and duration (`93.40 s`), yet flipped its checksum from `ea04a2e5` (**Emotional + 4-on-the-Floor**) to `ebc6c8d2` (**Lo-Fi Jazz + Boom-Bap**) and cascaded into an entirely different melody through `zlib`.
- **Same file + same passphrase = two unique melodies:** Encoding the same 401 B script twice with `--key secret123` prepends a fresh 8-byte random salt each time (`309 B → 317 B`, `+2.4 s`). Both tracks keep the same Musical DNA (derived from the plaintext `CRC32`), but their pitch rolls diverge completely from note 1. During `play`, locked tracks inspect only the header and print `[locked]` in the `TEXT` row without ever decrypting the message in memory.
- **Harmonic melody transposition in `--slow`:** In `--slow` mode, each bar shifts its transmitted melody pitches to match the active chord; `decode` reads the progression from the header and subtracts the exact shift automatically.
- **Empty files still sing:** A `0 B` file hashes to `CRC32 = 00000000` and produces a valid `0.70 s` 32-note header chime (`Pop + Boom-Bap`) that decodes back to `0 B`.

---

## 3. Tempo vs. Duration, Size, and Goertzel Signal Margin

![Measured duration, WAV file size, and Goertzel winner-to-runner-up signal margins across tempos and moods](assets/bytesong-tempo-signal-margin.svg)

Encoding the same 401 B script (`650` notes: `32` header + `618` body) in `lofi` across all three tempos isolates the exact speed-versus-musicality tradeoff:

| Tempo | Note stride | Duration | WAV size | Accompaniment | Body signal margin |
|---|---|---|---|---|---|
| `--slow` | `150 ms/note` | `93.40 s` | `2.99 MB` | Chords + mood drum kit + harmony shift | `69.4:1` |
| `musical` *(file default)* | `50 ms/note` | `31.60 s` | `1.01 MB` | Chords only (`3.0×` faster) | `69.4:1` |
| `--fast` | `22 ms/note` | `14.30 s` | `458 KB` | Chords only (`6.5×` faster) | `20.8:1` |

### Why `synth` keeps a `100:1` signal margin even at `--fast`

Testing all four moods on the same `32 B` `raw` sample (`96` notes) at both `--slow` (`10.30 s`) and `--fast` (`2.11 s`) demonstrates the underlying Goertzel frequency math:

| Mood | `--slow` body margin | `--fast` body margin | Reason |
|---|---|---|---|
| `bright` | `69.4:1` | `20.8:1` | Warm 2nd harmonic + pitches on 25 Hz steps (`675`, `1350`, `2700 Hz`) |
| `lofi` | `69.4:1` | `20.8:1` | Warm 2nd harmonic + pitches on 25 Hz steps |
| `8bit` | `100.0:1` | `20.6:1` | Clean odd harmonics on 25 Hz grid, off-bin on the 50 Hz `--fast` grid |
| `synth` | `100.0:1` | `100.0:1` | Every scale pitch sits on an exact **50 Hz multiple** (`500–4000 Hz`) |

- In `--slow` and `musical`, the decoder's `640`-sample (`40 ms`) steady core defines a **25 Hz** orthogonal bin grid where all four scales sit exactly on-bin.
- In `--fast`, the shorter `320`-sample (`20 ms`) core widens bin spacing to **50 Hz**. Pitches on `25 Hz` half-steps spill slight energy into adjacent bins, reducing margin to `~21:1` (still more than `20×` above the runner-up for lossless recovery), while `synth` stays completely orthogonal at `100.0:1`.
- Across all experiments, the fixed 32-note `22 ms` header consistently measured `20.9:1–21.2:1`.

---

## 4. Real-World Safety Guards & Verified Error Categories

Every hostile input and special I/O path exited cleanly with a single-line error on `stderr`, zero Python tracebacks, and no partial output files written.

### Special I/O paths verified

- **Compiled `.pyc` binary protection:** Encoded a `324 B` Python bytecode file (`8bit --fast` → `264 B` zlib, `12.32 s`). Decoding without `-o` refused to dump raw binary to the terminal (`error: format: not valid UTF-8; pass -o <file>`); decoding with `-o` restored the `.pyc` bit-for-bit.
- **Audio-inside-audio overwrite guard:** Encoding an existing `.wav` (`22,572 B`) without `-o` automatically wrote `<stem>.bytesong.wav` (`3,163 B` zlib, `139.88 s` in `--fast`) instead of overwriting its input, and `verify` confirmed the inner `.wav` survived bit-for-bit.
- **Stdin piping:** `printf "Hello from stdin pipe! 🎵\n" | python3 bytesong.py e -` encoded `28 B` (`raw`, `3.50 s`) and decoded identically back to `stdout`.

### All 6 CLI error categories verified (exit code `1`)

| Category | Trigger tested | Observed `stderr` message |
|---|---|---|
| `limit` | `66,681 B` file (above `65,536 B` cap) | `bytesong: error: limit: exceeds 65536 B (66681 B)` *(no `.wav` created)* |
| `locked` | Decode a `--key`-locked `.wav` without `--key` | `bytesong: error: locked: passphrase required (pass --key <passphrase>)` |
| `corrupt` | Decode a locked `.wav` with `--key wrongpass` | `bytesong: error: corrupt: zlib failed: Error -3 while decompressing data: incorrect header check` |
| `mismatch` | `verify` script A against script B's `.wav` | `bytesong: error: mismatch: decoded bytes differ (395e12ee7e21 != 2c14319561d6)` |
| `format` | `.pyc` without `-o`, `--slow --fast`, or non-WAV input | `not valid UTF-8; pass -o <file>` · `invalid mood/tempo` · `file does not start with RIFF id` |
| `truncated` | Valid `.wav` truncated to `5,000 B` | `bytesong: error: truncated: WAV PCM ended early` |

---

## 5. Full Real-File Matrix (11 Samples + `.pyc` Binary)

All 10 valid samples (`01–10`) plus the `.pyc` binary (`08b`) passed every stage (`encode → inspect → play → decode → verify → run`, exit `0`). Sample `11` was intentionally over the 64 KB cap and rejected cleanly before writing output.

| # | Sample type | Mood / Tempo | Orig → Payload | Mode | Notes (Hdr + Body) | Duration | WAV size | Margin (Hdr / Body) | CRC32 | Musical DNA |
|---|---|---|---|---|---|---|---|---|---|---|
| 01 | Everyday script + emoji | `lofi` / `slow` | `401 B → 309 B` | `zlib` (-22.9%) | `650` (`32 + 618`) | `93.40 s` | `2.99 MB` | `20.9:1` / `69.4:1` | `ea04a2e5` | Emotional + 4-on-the-Floor |
| 02 | Tiny one-liner | `bright` / `slow` | `32 B → 32 B` | `raw` (0%) | `96` (`32 + 64`) | `10.30 s` | `330 KB` | `21.1:1` / `69.4:1` | `38821a88` | Pop + Breakbeat |
| 03 | Empty file (`0 B`) | `bright` / `slow` | `0 B → 0 B` | `raw` (0%) | `32` (`32 + 0`) | `0.70 s` | `22.6 KB` | `21.2:1` / — | `00000000` | Pop + Boom-Bap |
| 04 | `01` with 1 digit edited | `lofi` / `slow` | `401 B → 309 B` | `zlib` (-22.9%) | `650` (`32 + 618`) | `93.40 s` | `2.99 MB` | `21.0:1` / `69.4:1` | `ebc6c8d2` | Lo-Fi Jazz + Boom-Bap |
| 05 | Repetitive 225-line script | `8bit` / `slow` | `10,307 B → 236 B` | `zlib` (-97.7%) | `504` (`32 + 472`) | `71.50 s` | `2.29 MB` | `21.1:1` / `100.0:1` | `18b861fc` | Pop + Half-Time |
| 06 | High-entropy random data | `synth` / `fast` | `2,080 B → 2,080 B` | `raw` (0%) | `4,192` (`32 + 4,160`) | `92.22 s` | `2.95 MB` | `21.2:1` / `100.0:1` | `cafcc80b` | Dark Synth |
| 07 | Multilingual UTF-8 + ctrl | `synth` / `slow` | `482 B → 397 B` | `zlib` (-17.6%) | `826` (`32 + 794`) | `119.80 s` | `3.83 MB` | `21.1:1` / `100.0:1` | `10058173` | Dark Synth + Boom-Bap |
| 08 | Python source for `.pyc` | `8bit` / `slow` | `339 B → 255 B` | `zlib` (-24.8%) | `542` (`32 + 510`) | `77.20 s` | `2.47 MB` | `20.9:1` / `100.0:1` | `5c1c5cfd` | Emotional + Half-Time |
| 08b | Compiled `.pyc` bytecode | `8bit` / `fast` | `324 B → 264 B` | `zlib` (-18.5%) | `560` (`32 + 528`) | `12.32 s` | `394 KB` | `21.1:1` / `20.6:1` | `78d91f64` | Pop |
| 09 | Large runnable module | `8bit` / `fast` | `35,132 B → 3,961 B` | `zlib` (-88.7%) | `7,954` (`32 + 7,922`) | `174.99 s` | `5.60 MB` | `20.9:1` / `20.6:1` | `afebe045` | Emotional |
| 10 | Exact `64 KB` boundary | `bright` / `slow` | `65,536 B → 465 B` | `zlib` (-99.3%) | `962` (`32 + 930`) | `140.20 s` | `4.49 MB` | `21.1:1` / `69.4:1` | `0f4febdb` | Dark Synth + Breakbeat |
| 11 | Over `64 KB` (`66,681 B`) | `lofi` / `slow` | *blocked* | *rejected* | — | — | — | — | — | *`error: limit`* |

---

## 6. Reproduce Any Experiment Locally

You can verify these behaviors yourself from a clean clone without extra files:

```bash
# 1. One-character Musical DNA butterfly effect (compare DNA and ROLL)
python3 bytesong.py e -t "Check: 2 + 2 = 4" --mood lofi -o /tmp/dna_a.wav
python3 bytesong.py e -t "Check: 2 + 3 = 5" --mood lofi -o /tmp/dna_b.wav
python3 bytesong.py i /tmp/dna_a.wav
python3 bytesong.py i /tmp/dna_b.wav

# 2. Same input + same passphrase twice -> fresh random salt, distinct melodies
python3 bytesong.py e -t "Meet at 9pm" --mood lofi --key secret123 -o /tmp/lock1.wav
python3 bytesong.py e -t "Meet at 9pm" --mood lofi --key secret123 -o /tmp/lock2.wav
python3 bytesong.py i /tmp/lock1.wav
python3 bytesong.py i /tmp/lock2.wav

# 3. Tempo and signal-margin comparison (compare MARGIN on bright vs synth at --fast)
python3 bytesong.py e examples/hello.txt --mood bright --fast -o /tmp/bright_fast.wav
python3 bytesong.py e examples/hello.txt --mood synth  --fast -o /tmp/synth_fast.wav
python3 bytesong.py i /tmp/bright_fast.wav
python3 bytesong.py i /tmp/synth_fast.wav

# 4. Audio-inside-audio overwrite guard (.bytesong.wav auto-naming)
python3 bytesong.py e -t "hi" --fast -o /tmp/inner.wav
python3 bytesong.py e /tmp/inner.wav --fast
python3 bytesong.py v /tmp/inner.wav /tmp/inner.bytesong.wav
```

To hear all 4 moods and 3 tempos back-to-back with live karaoke decoding, watch the [8-Track Live Audio Showcase on YouTube](https://youtu.be/OuNy3x3JyNo) or run `python3 bytesong.py demo` over the 9 tracks in [`examples/`](examples/README.md).
