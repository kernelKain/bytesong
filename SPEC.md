# `bytesong` Wire Format & Acoustic Specification (v1 / v2)

This document specifies the binary frame contract, 4-mood acoustic frequency/harmonic/kick tables, synthesis geometry, Goertzel demodulator, Parseval early-exit bound, and CLI/visualizer behavior implemented in [`bytesong.py`](bytesong.py).

![Measured note envelope and 16-bin Goertzel spectrum](assets/envelope_spectrum.svg)

---

## 1. Binary Frame Contract (`HEADER_FMT = ">2sBBIII"`)

Every encoded stream begins with a fixed **16-byte (`32`-nibble) big-endian header** followed by `payload_len` bytes (`2 * payload_len` nibbles) of body data.

| Offset | Size | Field | Type | Specification |
|---|---|---|---|---|
| `0` | `2 B` | `magic` | `2s` | Constant ASCII `b"BS"` (`0x42 0x53`). |
| `2` | `1 B` | `vflags` | `uint8` | High nibble `ver = (vflags >> 4) in (1, 2)`. Low nibble flags: `0x01` (`FLAG_ZLIB`), `0x02` (`FLAG_FAST`), `0x04` (`FLAG_LOFI` / mood bit), `0x08` (`FLAG_LOCKED`). `(ver, mood_bit)` maps `(1,0) -> bright`, `(1,1) -> lofi`, `(2,0) -> 8bit`, `(2,1) -> synth` (`v1` `.wav` files remain 100% compatible). |
| `3` | `1 B` | `hdr_crc8` | `uint8` | `zlib.crc32(magic + bytes([vflags]) + struct.pack(">III", orig_len, payload_len, orig_crc32)) & 0xFF`. |
| `4` | `4 B` | `orig_len` | `uint32` | Original uncompressed input byte length (`0 <= orig_len <= 65_536`). |
| `8` | `4 B` | `payload_len` | `uint32` | Encoded body length in bytes. Let `pad = 8` if `FLAG_LOCKED` else `0`: must satisfy `pad <= payload_len <= orig_len + pad`, and `payload_len == orig_len + pad` when `FLAG_ZLIB == 0`. |
| `12` | `4 B` | `orig_crc32` | `uint32` | `zlib.crc32(original_bytes) & 0xFFFFFFFF`. |

### Auto Compression & Bounded Decompression
- `encode` runs `zlib.compress(data, level=9)` and sets `FLAG_ZLIB = 1` **only if** `len(compressed) < len(data)`. Incompressible or tiny inputs stay raw (`FLAG_ZLIB = 0`).
- `decode` decompresses with `zlib.decompressobj().decompress(payload, orig_len + 1)` and aborts before `flush()` if `len(raw) > orig_len` or `unconsumed_tail` is non-empty, bounding zip-bomb expansion to `65,537 B`.

### Passphrase Locking (`FLAG_LOCKED = 0x08`)
- When `--key <passphrase>` (or `--key -` for a silent `getpass.getpass` prompt) is supplied, `pack_frame` generates `salt = os.urandom(8)`, derives a 32-byte key via `hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, 50_000)`, generates a counter-mode SHA-256 keystream `SHA256(dk || uint32_be(ctr))`, XORs the compressed/raw payload, and prepends `salt` (`payload_len` increases by `8 B`). Empty passphrases are rejected with `error: locked`.
- `decode` checks `header.locked and not key` immediately after decoding the 32 header nibbles (failing fast with `error: locked`). A wrong key produces pseudorandom bytes that fail `zlib` decompression or `CRC32` (`error: corrupt`).
- **Scope note:** Intended as lightweight stdlib stream locking for playful musical postcards, not audited production encryption (no AEAD MAC beyond plaintext `CRC32`; a 0-byte locked payload has 0 ciphertext bytes).

### UNIX Pipe Input (`encode -` / `verify -`)
- Passing `-` as `<input>` reads raw bytes from `sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)` (`65,537 B` ceiling), rejecting oversized streams immediately with `error: limit` without writing output.

### Byte-to-Nibble Order
Each byte `b` splits big-endian into two 4-bit symbols `0..15`: `hi = (b >> 4) & 0x0F`, `lo = b & 0x0F`.

---

## 2. Acoustic & DSP Contract (`16,000 Hz`, 16-bit Signed Little-Endian Mono PCM)

![Bright vs. Lo-Fi orthogonal scales and bass bands](assets/bright_vs_lofi.svg)

### 4 Orthogonal Scales (`f0 = 25 Hz`; `synth` on `50 Hz` Grid)

All 16 melody bins in every mood are exact integer multiples of `25 Hz` (completing whole cycles in `640` samples = `40 ms` with `0.0` theoretical crosstalk). `synth` uses exact `50 Hz` multiples so every bin also completes whole cycles in the `320`-sample `--fast` window (`100.0:1` minimum ratio in both tempos):

| Nibble | `0` | `1` | `2` | `3` | `4` | `5` | `6` | `7` | `8` | `9` | `10` | `11` | `12` | `13` | `14` | `15` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `bright` & `8bit` (Hz) | 600 | 675 | 750 | 900 | 1000 | 1200 | 1350 | 1500 | 1800 | 2000 | 2400 | 2700 | 3000 | 3600 | 4000 | 4800 |
| `lofi` (Hz) | 500 | 600 | 675 | 750 | 900 | 1000 | 1200 | 1350 | 1500 | 1800 | 2000 | 2400 | 2700 | 3000 | 3600 | 4000 |
| `synth` (`50 Hz` grid, Hz) | 500 | 600 | 700 | 750 | 900 | 1000 | 1200 | 1400 | 1500 | 1800 | 2000 | 2400 | 2800 | 3000 | 3600 | 4000 |

### Mood Bass Progressions, Harmonics & `100 Hz` Rhythmic Kick

| Mood | Version / Bit | 4-Chord Bass (`3800` amp, `< 500 Hz`) | Nyquist-Safe Harmonics (`< 8 kHz`) | `100 Hz` Kick (`2400` amp) |
|---|---|---|---|---|
| `bright` | `v1` / `0` | `(300, 450, 250, 400)` Hz (`I–V–vi–IV`) | `0.12 * sin(2w)` | None |
| `lofi` | `v1` / `1` | `(250, 200, 300, 450)` Hz (`i–VI–III–VII`) | `0.12 * sin(2w)` | None |
| `8bit` | `v2` / `0` | `(300, 350, 400, 450)` Hz (arcade walk) | `0.10 * sin(3w) + 0.05 * sin(5w)` | Beats 1 & 3 (`i % 4 in (0, 2)`) |
| `synth` | `v2` / `1` | `(200, 250, 300, 350)` Hz (sub-bass) | `0.10 * sin(2w)` | Beat 1 (`i % 4 == 0`) |

- **Header (`32` notes):** Always solo `bright` `FREQS` at `N_FAST = 352` samples (`0.704 s`), with zero bass and zero kick, so `decode`, `inspect`, and `play` auto-detect tempo, mood, and lock status without flags.
- **Zero-crosstalk rhythm & bass:** Every bass tone (`200..450 Hz`) and the `100 Hz` kick sit strictly on the `50 Hz` grid below the `500+ Hz` melody band, completing exact integer cycles in both `320`- and `640`-sample Goertzel windows (`0.0` theoretical crosstalk).
- **Amplitude & click-free envelope:** Melody uses `amp(f) = 15500.0 * ((600.0 / f) ** 0.2)`; peak combined PCM stays `<= 21,810 / 32,767` across all 784 configurations. Outer `E` samples use `0.5 * (1 - cos(pi * d / E))`, forcing note boundaries to `0` (`|edge| <= 64`).

### Frame Geometry

| Region | Stride (`N`) | Duration | Ramp (`E`/side) | Goertzel Core (`M = N - 2E`) |
|---|---|---|---|---|
| Header (`32` notes, always fixed) | `352` smp | `22.0 ms` (`0.704 s` total) | `16` smp | `320` smp (`20.0 ms`, `50 Hz` bin) |
| Body `--musical` (`FLAG_FAST = 0`) | `800` smp | `50.0 ms` | `80` smp | `640` smp (`40.0 ms`, `25 Hz` bin) |
| Body `--fast` (`FLAG_FAST = 1`) | `352` smp | `22.0 ms` (`44%` of musical) | `16` smp | `320` smp (`20.0 ms`, `50 Hz` bin) |

---

## 3. Goertzel Demodulation, Parseval Proof & Live Visualizer

For a center slice `x[0..M-1]` and frequency `f`:

```text
coeff = 2 * cos(2 * pi * f / 16000)
for sample in x:
    s1, s2 = sample + coeff * s1 - s2, s1
power(f) = s1*s1 + s2*s2 - coeff*s1*s2
```

By Parseval's theorem, real single-bin Goertzel energy is bounded above by `0.5 * M * sum(x^2)`. `decode` probes the steady `320`-sample center and exits early once a bin exceeds `0.30 * M * sum(x^2)` (`> 60%` of the bound), falling back to `640` samples on heavy noise. Permanent test `test_21_exhaustive_784_config_parseval_proof` verifies all `784` mood/tempo/chord/kick configurations (`true >= 1.35×`, `wrong <= 8%`, `ratio >= 69:1` musical / `>= 20:1` fast, `synth >= 99:1` in both tempos, plus `100 Hz` kick presence/absence), and `test_20_noise_tolerance_sweep_up_to_512_lsb` proves bit-exact recovery under `±2..±512` LSB noise across all 4 moods × 2 tempos.

`play <wav>` (and `encode --play`) runs single-note `goertzel_powers` at 20 FPS on the PCM note playing at `time.monotonic() - t0` synced to non-blocking OS audio playback (`afplay`, `pw-play`, `aplay`, or `ffplay`, with `[silent]` fallback if absent or `--no-audio` is passed), rendering a `<= 76`-col 16-bar spectrum, winning Hz, chord bass, beat pulse, and progress bar.

---

## 4. CLI Output, Exit Codes & Error Taxonomy

| Exit code | Meaning | Format |
|---|---|---|
| `0` | Success | 78-col 24-bit ANSI mood card on UTF-8 TTY; zero-ANSI `<= 80`-col Swiss rows when piped, on `--ascii`, or with `NO_COLOR=1` (or raw UTF-8 text on `decode` without `-o`). |
| `1` | Typed codec error | `bytesong: error: <category>: <message>` on `stderr`, zero Python tracebacks, zero partial output files. |
| `2` | CLI argument usage error | Standard `argparse` message on `stderr` (including no-args invocation). |

Error categories: `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`, `locked`.
