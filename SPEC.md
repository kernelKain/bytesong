# `bytesong` Wire Format & Acoustic Specification (v1 – v4)

This document specifies the binary frame contract (`v1..v4`), 4-mood acoustic scales, `--slow` attack-window percussion (`K`/`S`/`H`), mood release tails, `orig_crc32`-seeded Musical DNA + chord-following melodic transposition, Goertzel demodulator, Parseval early-exit bound, and CLI/jukebox/visualizer behavior implemented in [`bytesong.py`](bytesong.py).

![Measured note envelope and 16-bin Goertzel spectrum](assets/envelope_spectrum.svg)

---

## 1. Binary Frame Contract (`HEADER_FMT = ">2sBBIII"`)

Every encoded stream begins with a fixed **16-byte (`32`-nibble) big-endian header** followed by `payload_len` bytes (`2 * payload_len` nibbles) of body data.

| Offset | Size | Field | Type | Specification |
|---|---|---|---|---|
| `0` | `2 B` | `magic` | `2s` | Constant ASCII `b"BS"` (`0x42 0x53`). |
| `2` | `1 B` | `vflags` | `uint8` | High nibble `ver = (vflags >> 4) in (1, 2, 3, 4)`. Low nibble flags: `0x01` (`FLAG_ZLIB`), `0x02` (`FLAG_FAST`), `0x04` (`FLAG_LOFI` / mood bit), `0x08` (`FLAG_LOCKED`). `ver > 2` denotes `--slow` (`FLAG_FAST` must be `0` when `ver > 2`). `(ver, mood_bit)` maps `(1,0)/(3,0) -> bright`, `(1,1)/(3,1) -> lofi`, `(2,0)/(4,0) -> 8bit`, `(2,1)/(4,1) -> synth` (`v1`/`v2` `.wav` files remain 100% compatible). |
| `3` | `1 B` | `hdr_crc8` | `uint8` | `zlib.crc32(magic + bytes([vflags]) + struct.pack(">III", orig_len, payload_len, orig_crc32)) & 0xFF`. |
| `4` | `4 B` | `orig_len` | `uint32` | Original uncompressed input byte length (`0 <= orig_len <= 65_536`). |
| `8` | `4 B` | `payload_len` | `uint32` | Encoded body length in bytes. Let `pad = 8` if `FLAG_LOCKED` else `0`: must satisfy `pad <= payload_len <= orig_len + pad`, and `payload_len == orig_len + pad` when `FLAG_ZLIB == 0`. |
| `12` | `4 B` | `orig_crc32` | `uint32` | `zlib.crc32(original_bytes) & 0xFFFFFFFF`. In `v3`/`v4` (`--slow`) streams, also deterministically seeds the file's Musical DNA (`prog = orig_crc32 & 3`, `groove = (orig_crc32 >> 2) & 3`) with zero extra header bytes. |

### Auto Compression & Bounded Decompression
- `encode` runs `zlib.compress(data, level=9)` and sets `FLAG_ZLIB = 1` **only if** `len(compressed) < len(data)`. Incompressible or tiny inputs stay raw (`FLAG_ZLIB = 0`).
- `decode` decompresses with `zlib.decompressobj().decompress(payload, orig_len + 1)` and aborts before `flush()` if `len(raw) > orig_len` or `unconsumed_tail` is non-empty, bounding zip-bomb expansion to `65,537 B`.

### Passphrase Locking (`FLAG_LOCKED = 0x08`)
- When `--key <passphrase>` (or `--key -` for a silent `getpass.getpass` prompt) is supplied, `pack_frame` generates `salt = os.urandom(8)`, derives a 32-byte key via `hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, 50_000)`, generates a counter-mode SHA-256 keystream `SHA256(dk || uint32_be(ctr))`, XORs the compressed/raw payload, and prepends `salt` (`payload_len` increases by `8 B`). Empty passphrases are rejected with `error: locked`.
- `decode` checks `header.locked and not key` immediately after decoding the 32 header nibbles (failing fast with `error: locked`). A wrong key produces pseudorandom bytes that fail `zlib` decompression or `CRC32` (`error: corrupt`).
- **Scope note:** Intended as lightweight stdlib stream locking for playful musical postcards, not audited production encryption (no AEAD MAC beyond plaintext `CRC32`; a 0-byte locked payload has 0 ciphertext bytes).

### UNIX Pipe Input (`encode -` / `verify -`)
- Passing `-` as `<input>` reads raw bytes from `sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)` (`65,537 B` ceiling), rejecting oversized streams immediately with `error: limit` without writing output.

### Byte-to-Nibble Order & Chord-Following Transposition (`v3`/`v4`)
- Each byte `b` splits big-endian into two 4-bit symbols `0..15`: `hi = (b >> 4) & 0x0F`, `lo = b & 0x0F`.
- In `v3`/`v4` (`--slow`) streams, each 8-note bar (`bar = (i // 8) & 3`) shifts the transmitted nibble along the pentatonic scale by the active chord's root offset (`tx = (n + prog[bar][2]) & 15`), and `decode` inverts it (`n = (rx - prog[bar][2]) & 15`) before reassembling bytes.

---

## 2. Acoustic & DSP Contract (`16,000 Hz`, 16-bit Signed Little-Endian Mono PCM)

![Bright vs. Lo-Fi orthogonal scales and bass bands](assets/bright_vs_lofi.svg)

### 4 Orthogonal Scales (`f0 = 25 Hz`; `synth` on `50 Hz` Grid)

All 16 melody bins in every mood are exact integer multiples of `25 Hz` (completing whole cycles in `640` samples = `40 ms` with `0.0` theoretical crosstalk). `synth` uses exact `50 Hz` multiples so every bin also completes whole cycles in the `320`-sample `--fast` window (`100.0:1` minimum ratio across all 3 tempos):

| Nibble | `0` | `1` | `2` | `3` | `4` | `5` | `6` | `7` | `8` | `9` | `10` | `11` | `12` | `13` | `14` | `15` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `bright` & `8bit` (Hz) | 600 | 675 | 750 | 900 | 1000 | 1200 | 1350 | 1500 | 1800 | 2000 | 2400 | 2700 | 3000 | 3600 | 4000 | 4800 |
| `lofi` (Hz) | 500 | 600 | 675 | 750 | 900 | 1000 | 1200 | 1350 | 1500 | 1800 | 2000 | 2400 | 2700 | 3000 | 3600 | 4000 |
| `synth` (`50 Hz` grid, Hz) | 500 | 600 | 700 | 750 | 900 | 1000 | 1200 | 1400 | 1500 | 1800 | 2000 | 2400 | 2800 | 3000 | 3600 | 4000 |

### Mood Voices, Harmonics, `v1`/`v2` Bass, & `v3`/`v4` Release Decays

| Mood | Versions / Bit | `v1`/`v2` Bass (`3800` amp) & Kick | Nyquist-Safe Harmonics (`< 8 kHz`) | `v3`/`v4` Slow Release Decay (`1040..2399`) |
|---|---|---|---|---|
| `bright` | `v1`,`v3` / `0` | `(300, 450, 250, 400)` Hz · no kick | `0.12 * sin(2w)` | `exp(-5.0 u) * (1 - u)` (kalimba pluck) |
| `lofi` | `v1`,`v3` / `1` | `(250, 200, 300, 450)` Hz · no kick | `0.12 * sin(2w)` | `exp(-3.0 u) * (1 - u)` (warm Rhodes ring) |
| `8bit` | `v2`,`v4` / `0` | `(300, 350, 400, 450)` Hz · `100 Hz` beats 1&3 | `0.10 * sin(3w) + 0.05 * sin(5w)` | `exp(-8.0 u) * (1 - u)` (NES staccato gate) |
| `synth` | `v2`,`v4` / `1` | `(200, 250, 300, 350)` Hz · `100 Hz` beat 1 | `0.10 * sin(2w)` | `exp(-1.5 u) * (1 - u)` (lush synth pad) |

### File-Unique Musical DNA (`v3`/`v4` `--slow`, Seeded by `orig_crc32`)
- **4 Two-Note Orthogonal Chord Progressions (`prog = orig_crc32 & 3`, `< 500 Hz` `50 Hz` grid, `2200` amp each):**
  - `p1` Pop: `(200+300, 300+450, 250+400, 200+350) Hz`, shifts `(0, 3, 4, 2)`
  - `p2` Emotional: `(250+400, 200+350, 200+300, 300+450) Hz`, shifts `(4, 2, 0, 3)`
  - `p3` Lo-Fi Jazz: `(250+350, 300+450, 200+300, 250+400) Hz`, shifts `(1, 3, 0, 4)`
  - `p4` Dark Synth: `(200+300, 150+350, 200+400, 250+450) Hz`, shifts `(0, 5, 3, 2)`
- **4 Eight-Step Attack-Window Drum Grooves (`groove = (orig_crc32 >> 2) & 3`):**
  - `b1` Boom-Bap: `K.HS.KHS` · `b2` Four-on-the-Floor: `K.H.KSH.` · `b3` Breakbeat: `K.HS..KS` · `b4` Chill Half-Time: `K..HS..H`
- **Attack-Window Percussion (`0..399`, strictly outside Goertzel core `400..1039`):**
  - `K` (808 Kick, `0..399`): Pitch-swept chirp `150 Hz -> 45 Hz` (`amp = 9000`), fading smoothly to `0` at sample `399`.
  - `S` (Snare, `0..319`): Deterministic LCG noise burst + `200 Hz` body snap (`amp = 5500`).
  - `H` (Closed Hi-Hat, `0..159`): High-passed LCG metallic tick (`ns[i] - ns[i-1]`, `amp = 3200`).
  - Verified exact `0` sample difference across `400..2399` and peak combined PCM `<= 20,844 / 32,767`.

### Frame Geometry

| Region | Stride (`N`) | Duration | Attack / Ramp | Goertzel Core (`M`) | Release Tail |
|---|---|---|---|---|---|
| Header (`32` notes, always fixed) | `352` smp | `22.0 ms` (`0.704 s` total) | `16` smp/side | `320` smp (`20.0 ms`, `50 Hz` bin) | `16` smp |
| Body `--slow` (`ver in (3, 4)`) | `2400` smp | `150.0 ms` | `400` smp (`0..399` + drums) | `640` smp (`400..1039`, `25 Hz` bin) | `1360` smp (`1040..2399`) |
| Body `--musical` (`ver in (1, 2)`, `FAST=0`) | `800` smp | `50.0 ms` | `80` smp/side | `640` smp (`80..719`, `25 Hz` bin) | `80` smp |
| Body `--fast` (`ver in (1, 2)`, `FAST=1`) | `352` smp | `22.0 ms` (`44%` of musical) | `16` smp/side | `320` smp (`16..335`, `50 Hz` bin) | `16` smp |

- **Smart CLI default:** Inline text postcards (`encode -t "..."`) default to `--slow` unless `--fast` is passed; file encodes default to `--musical` (override with `--slow` or `--fast`).

---

## 3. Goertzel Demodulation, Parseval Proof & Live Visualizer

For a steady-core slice `x[0..M-1]` and frequency `f`:

```text
coeff = 2 * cos(2 * pi * f / 16000)
for sample in x:
    s1, s2 = sample + coeff * s1 - s2, s1
power(f) = s1*s1 + s2*s2 - coeff*s1*s2
```

By Parseval's theorem, real single-bin Goertzel energy is bounded above by `0.5 * M * sum(x^2)`. `decode` probes the first `320` samples of each note's steady core and exits early once a bin exceeds `0.30 * M * sum(x^2)` (`> 60%` of the bound), falling back to `640` samples on heavy noise — so decoding a `150 ms` `--slow` note uses the exact same CPU as a `50 ms` note. Permanent tests `test_21_exhaustive_784_config_parseval_proof` and `test_28_slow_drums_zero_crosstalk_and_parseval_proof` verify every `v1..v4` mood/tempo/chord/drum combination (`true >= 1.35×`, `wrong <= 8%`, `ratio >= 69:1` slow/musical, `>= 20:1` fast, `synth >= 99:1` across all 3 tempos), while `test_20` and `test_27` prove bit-exact recovery under `±2..±512` LSB noise.

`play <wav>` (`p`) and `demo [num|name]` run single-note `goertzel_powers` at 20 FPS synced to non-blocking OS audio playback (`afplay`, `pw-play`, `aplay`, or `ffplay`, with `[silent]` fallback if absent or `--no-audio` is passed), rendering a `<= 76`-col 24-bit gradient 16-bar EQ, live `[KICK]` / `[SNARE]` / `[HAT]` drum pads, chord Hz, groove pattern, musical DNA tag (`dna p..·b..`), and progress bar.

---

## 4. CLI Output, Aliases, Exit Codes & Error Taxonomy

- **Subcommands & Aliases:** `encode` (`e`), `decode` (`d`), `verify` (`v`), `inspect` (`i`), `play` (`p`), `demo [num|name]`.
- **Smart `-o` default on `encode`:** `-o` is optional; `-t` / `-` defaults to `postcard.wav`, file paths default to `<stem>.wav`.

| Exit code | Meaning | Format |
|---|---|---|
| `0` | Success | 78-col 24-bit ANSI mood card on UTF-8 TTY; zero-ANSI `<= 80`-col Swiss rows when piped, on `--ascii`, or with `NO_COLOR=1` (or raw UTF-8 text on `decode` without `-o`). |
| `1` | Typed codec error | `bytesong: error: <category>: <message>` on `stderr`, zero Python tracebacks, zero partial output files. |
| `2` | CLI argument usage error | Standard `argparse` message on `stderr` (including no-args invocation). |

Error categories: `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`, `locked`.
