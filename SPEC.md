# `bytesong` Wire Format & Acoustic Specification (v1)

This document specifies the binary frame contract, acoustic frequency tables, two-voice synthesis geometry, Goertzel demodulator, Parseval early-exit bound, and CLI error taxonomy implemented in [`bytesong.py`](bytesong.py).

![Measured note envelope and 16-bin Goertzel spectrum](assets/envelope_spectrum.svg)

---

## 1. Binary Frame Contract (`HEADER_FMT = ">2sBBIII"`)

Every encoded stream begins with a fixed **16-byte (`32`-nibble) big-endian header** followed by `payload_len` bytes (`2 * payload_len` nibbles) of body data.

| Offset | Size | Field | Type | Specification |
|---|---|---|---|---|
| `0` | `2 B` | `magic` | `2s` | Constant ASCII `b"BS"` (`0x42 0x53`). |
| `2` | `1 B` | `vflags` | `uint8` | High nibble `(vflags >> 4) == 1` (version `1`). Low nibble bit flags: `0x01` (`FLAG_ZLIB`), `0x02` (`FLAG_FAST`), `0x04` (`FLAG_LOFI`), `0x08` (`FLAG_LOCKED`). |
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

### Orthogonal Pentatonic Scales (`f0 = 25 Hz`)

All 16 melody bins in both moods are exact integer multiples of `25 Hz`, completing an exact whole number of cycles inside the `640`-sample (`40 ms`) `--musical` analysis window (`0.0` theoretical inter-bin crosstalk):

| Nibble | `0` | `1` | `2` | `3` | `4` | `5` | `6` | `7` | `8` | `9` | `10` | `11` | `12` | `13` | `14` | `15` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `bright` (`FREQS`, Hz) | 600 | 675 | 750 | 900 | 1000 | 1200 | 1350 | 1500 | 1800 | 2000 | 2400 | 2700 | 3000 | 3600 | 4000 | 4800 |
| `lofi` (`LOFI_FREQS`, Hz) | 500 | 600 | 675 | 750 | 900 | 1000 | 1200 | 1350 | 1500 | 1800 | 2000 | 2400 | 2700 | 3000 | 3600 | 4000 |

### Orthogonal 4-Chord Bassline & Warm Timbre
- **Header (`32` notes):** Always solo `bright` `FREQS` at `N_FAST = 352` samples (`0.704 s`), with zero bass, so `decode` and `inspect` auto-detect tempo, mood, and lock status without flags.
- **Body bassline (amplitude `3800.0`):**
  - `bright`: `BASS_FREQS = (300, 450, 250, 400)` Hz (`I–V–vi–IV`)
  - `lofi`: `LOFI_BASS = (250, 200, 300, 450)` Hz (`i–VI–III–VII`)
  - Advances one chord every `8` body notes (`--musical`) or `16` body notes (`--fast`). All bass tones are exact multiples of `50 Hz` strictly below the lowest melody tone (`500 Hz`), giving `0.0` theoretical crosstalk in both `640`- and `320`-sample windows.
- **Melody amplitude & 2nd harmonic:** `amp(f) = 15500.0 * ((600.0 / f) ** 0.2)`, plus `0.12 * sin(2 * w * i)` whenever `2 * f < 8000 Hz` (Nyquist-safe). Peak mixed PCM stays `<= 20,200 / 32,767` (zero clipping).
- **Raised-cosine edges:** Outer `E` samples on each side multiply by `0.5 * (1 - cos(pi * i / E))` (`i = 0..E-1`), forcing note boundaries to `0` (`|edge| <= 64`).

### Frame Geometry

| Region | Stride (`N`) | Duration | Ramp (`E`/side) | Goertzel Core (`M = N - 2E`) |
|---|---|---|---|---|
| Header (`32` notes, always fixed) | `352` smp | `22.0 ms` (`0.704 s` total) | `16` smp | `320` smp (`20.0 ms`, `50 Hz` bin) |
| Body `--musical` (`FLAG_FAST = 0`) | `800` smp | `50.0 ms` | `80` smp | `640` smp (`40.0 ms`, `25 Hz` bin) |
| Body `--fast` (`FLAG_FAST = 1`) | `352` smp | `22.0 ms` (`44%` of musical) | `16` smp | `320` smp (`20.0 ms`, `50 Hz` bin) |

---

## 3. Goertzel Demodulation & Parseval Early-Exit

For a center slice `x[0..M-1]` and frequency `f`:

```text
coeff = 2 * cos(2 * pi * f / 16000)
for sample in x:
    s1, s2 = sample + coeff * s1 - s2, s1
power(f) = s1*s1 + s2*s2 - coeff*s1*s2
```

By Parseval's theorem, a real single-bin Goertzel energy is bounded above by `0.5 * M * sum(x^2)`. During `decode`, the scanner probes the first `320` samples of each note's unwindowed steady center and stops early as soon as a bin exceeds `0.30 * M * sum(x^2)` (`> 60%` of the theoretical single-bin maximum), falling back to the full `640`-sample `--musical` slice if no bin clears the bound. Permanent unit test `test_21_exhaustive_272_config_parseval_proof` verifies across all `272` bright, lo-fi, and header note/chord configurations that the true bin clears this threshold by `>= 1.46×` while every wrong bin remains `<= 7.7%`, and `test_20_noise_tolerance_sweep_up_to_512_lsb` verifies bit-exact recovery under `±2..±512` LSB uniform PCM noise.

---

## 4. CLI Exit Codes & Error Taxonomy

| Exit code | Meaning | Format |
|---|---|---|
| `0` | Success | Aligned `<= 80`-col Swiss key-value table on `stdout` (or raw UTF-8 text on `decode` without `-o`). |
| `1` | Typed codec error | `bytesong: error: <category>: <message>` on `stderr`, zero Python tracebacks, zero partial output files. |
| `2` | CLI argument usage error | Standard `argparse` message on `stderr`. |

Error categories: `io`, `limit`, `format`, `truncated`, `corrupt`, `mismatch`, `locked`.
