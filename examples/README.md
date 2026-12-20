# Playable `bytesong` Examples

Every `.wav` file here was generated directly by `bytesong.py` (16 kHz, 16-bit mono PCM, zero RIFF metadata tricks, zero LSB steganography). Listen to any track right away with the built-in interactive jukebox (`python3 bytesong.py demo`) or jump directly to one by number or name, then inspect, verify, or decode it back to exact bytes.

## Curated `--slow` Listening Gallery (`150 ms/note`, `v3`/`v4` — 4 Moods × 4 Progressions × 4 Drum Grooves)

| File | Source | Mood | Musical DNA (`orig_crc32`) | Duration | Quick play / decode |
|---|---|---|---|---|---|
| [`musicbox_bright.wav`](musicbox_bright.wav) | Inline `-t` (`36 B`) | `bright` | Pop `I–V–vi–IV` (`p1`) · Chill Half-Time (`K..HS..H`) | `11.50 s` | `python3 bytesong.py demo musicbox` |
| [`chill_lofi_rain.wav`](chill_lofi_rain.wav) | Inline `-t` (`48 B`) | `lofi` | Lo-Fi Jazz `ii–V–I–vi` (`p3`) · Boom-Bap (`K.HS.KHS`) | `15.10 s` | `python3 bytesong.py demo chill` |
| [`arcade_boss_8bit.wav`](arcade_boss_8bit.wav) | Inline `-t` (`44 B`) | `8bit` | Emotional `vi–IV–I–V` (`p2`) · Breakbeat (`K.HS..KS`) | `13.90 s` | `python3 bytesong.py demo boss` |
| [`midnight_synthwave.wav`](midnight_synthwave.wav) | Inline `-t` (`38 B`) | `synth` | Dark Synth `i–VII–VI–V` (`p4`) · Four-on-the-Floor (`K.H.KSH.`) | `12.10 s` | `python3 bytesong.py demo midnight` |

## Classic `--musical` & `--fast` Showcase (`v1`/`v2` Backward-Compatibility Proof)

| File | Source | Mode | Mood | Lock | Duration | Quick play / verify / decode |
|---|---|---|---|---|---|---|
| [`hello.txt`](hello.txt) | `70 B` plain text | — | — | — | — | Reference plaintext for `hello_*.wav` |
| [`hello_musical.wav`](hello_musical.wav) | `hello.txt` | `--musical` (`50 ms/note`) | `bright` | `open` | `7.70 s` | `python3 bytesong.py v examples/hello.txt examples/hello_musical.wav` |
| [`hello_fast.wav`](hello_fast.wav) | `hello.txt` | `--fast` (`22 ms/note`) | `bright` | `open` | `3.78 s` | `python3 bytesong.py v examples/hello.txt examples/hello_fast.wav` |
| [`secret_lofi.wav`](secret_lofi.wav) | Inline `-t` (`27 B`) | `--musical` (`50 ms/note`) | `lofi` | `locked` (`rooftop`) | `4.20 s` | `python3 bytesong.py d examples/secret_lofi.wav --key rooftop` |
| [`arcade_8bit.wav`](arcade_8bit.wav) | Inline `-t` (`40 B`) | `--musical` (`50 ms/note`) | `8bit` | `open` | `4.70 s` | `python3 bytesong.py demo arcade_8bit` |
| [`dream_synth.wav`](dream_synth.wav) | Inline `-t` (`42 B`) | `--musical` (`50 ms/note`) | `synth` | `open` | `4.90 s` | `python3 bytesong.py demo dream` |

## Try Them Right Now

```bash
# 1. Open the interactive jukebox menu and pick any track by # or name
python3 bytesong.py demo

# 2. Or jump directly to each of the 4 slow showcase tracks (live 24-bit EQ + drum pads)
python3 bytesong.py demo musicbox
python3 bytesong.py demo chill
python3 bytesong.py demo boss
python3 bytesong.py demo midnight

# 3. Decode any track straight back to its exact message
python3 bytesong.py d examples/chill_lofi_rain.wav
python3 bytesong.py d examples/midnight_synthwave.wav
python3 bytesong.py d examples/arcade_boss_8bit.wav
python3 bytesong.py d examples/musicbox_bright.wav

# 4. Inspect live Goertzel MARGIN, tempo, and pitch roll (read-only, < 0.2 s)
python3 bytesong.py i examples/chill_lofi_rain.wav

# 5. Verify bright-mood file encodings and unlock the passphrase-protected Lo-Fi postcard
python3 bytesong.py v examples/hello.txt examples/hello_musical.wav
python3 bytesong.py v examples/hello.txt examples/hello_fast.wav
python3 bytesong.py d examples/secret_lofi.wav --key rooftop
```
