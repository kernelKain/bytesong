# Playable `bytesong` Examples

Every `.wav` file here was generated directly by `bytesong.py` (16 kHz, 16-bit mono PCM, zero RIFF metadata tricks, zero LSB steganography). Listen to them in any audio player, then inspect, verify, or decode them back to exact bytes.

| File | Source | Mode | Mood | Lock | Duration | Command to verify / decode |
|---|---|---|---|---|---|---|
| [`hello.txt`](hello.txt) | `70 B` plain text | — | — | — | — | Reference plaintext for `hello_*.wav` |
| [`hello_musical.wav`](hello_musical.wav) | `hello.txt` | `--musical` (`50 ms/note`) | `bright` | `open` | `7.70 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_musical.wav` |
| [`hello_fast.wav`](hello_fast.wav) | `hello.txt` | `--fast` (`22 ms/note`) | `bright` | `open` | `3.78 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_fast.wav` |
| [`secret_lofi.wav`](secret_lofi.wav) | Inline `-t` postcard (`27 B`) | `--musical` (`50 ms/note`) | `lofi` | `locked` (`rooftop`) | `4.20 s` | `python3 bytesong.py decode examples/secret_lofi.wav --key rooftop` |

## Try Them Right Now

```bash
# 1. Inspect metadata, live Goertzel MARGIN, and pitch roll (read-only, < 0.2 s)
python3 bytesong.py inspect examples/hello_musical.wav
python3 bytesong.py inspect examples/secret_lofi.wav

# 2. Verify both bright-mood tempos against examples/hello.txt
python3 bytesong.py verify examples/hello.txt examples/hello_musical.wav
python3 bytesong.py verify examples/hello.txt examples/hello_fast.wav

# 3. Decode the unlocked postcard directly to stdout
python3 bytesong.py decode examples/hello_musical.wav

# 4. Unlock the passphrase-protected Lo-Fi postcard (passphrase: rooftop)
python3 bytesong.py decode examples/secret_lofi.wav                  # fails: error: locked
python3 bytesong.py decode examples/secret_lofi.wav --key wrong      # fails: error: corrupt
python3 bytesong.py decode examples/secret_lofi.wav --key rooftop    # prints secret message
```
