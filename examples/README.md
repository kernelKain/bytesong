# Playable `bytesong` Examples

Every `.wav` file here was generated directly by `bytesong.py` (16 kHz, 16-bit mono PCM, zero RIFF metadata tricks, zero LSB steganography). Listen to them with the built-in live Beat Visualizer (`play`) or any OS audio player, then inspect, verify, or decode them back to exact bytes.

| File | Source | Mode | Mood | Lock | Duration | Command to play / verify / decode |
|---|---|---|---|---|---|---|
| [`hello.txt`](hello.txt) | `70 B` plain text | — | — | — | — | Reference plaintext for `hello_*.wav` |
| [`hello_musical.wav`](hello_musical.wav) | `hello.txt` | `--musical` (`50 ms/note`) | `bright` | `open` | `7.70 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_musical.wav` |
| [`hello_fast.wav`](hello_fast.wav) | `hello.txt` | `--fast` (`22 ms/note`) | `bright` | `open` | `3.78 s` | `python3 bytesong.py verify examples/hello.txt examples/hello_fast.wav` |
| [`secret_lofi.wav`](secret_lofi.wav) | Inline `-t` postcard (`27 B`) | `--musical` (`50 ms/note`) | `lofi` | `locked` (`rooftop`) | `4.20 s` | `python3 bytesong.py decode examples/secret_lofi.wav --key rooftop` |
| [`arcade_8bit.wav`](arcade_8bit.wav) | Inline `-t` postcard (`40 B`) | `--musical` (`50 ms/note`) | `8bit` | `open` | `4.70 s` | `python3 bytesong.py play examples/arcade_8bit.wav` |
| [`dream_synth.wav`](dream_synth.wav) | Inline `-t` postcard (`42 B`) | `--musical` (`50 ms/note`) | `synth` | `open` | `4.90 s` | `python3 bytesong.py play examples/dream_synth.wav` |

## Try Them Right Now

```bash
# 1. Watch & hear the live 20 FPS 16-bar Goertzel Beat Visualizer (auto-falls back to silent preview if no OS player)
python3 bytesong.py play examples/dream_synth.wav
python3 bytesong.py play examples/arcade_8bit.wav

# 2. Inspect metadata, live Goertzel MARGIN, and pitch roll (read-only, < 0.2 s)
python3 bytesong.py inspect examples/dream_synth.wav
python3 bytesong.py inspect examples/secret_lofi.wav

# 3. Verify both bright-mood tempos against examples/hello.txt
python3 bytesong.py verify examples/hello.txt examples/hello_musical.wav
python3 bytesong.py verify examples/hello.txt examples/hello_fast.wav

# 4. Decode the 8-bit and synth postcards directly to stdout
python3 bytesong.py decode examples/arcade_8bit.wav
python3 bytesong.py decode examples/dream_synth.wav

# 5. Unlock the passphrase-protected Lo-Fi postcard (passphrase: rooftop)
python3 bytesong.py decode examples/secret_lofi.wav                  # fails: error: locked
python3 bytesong.py decode examples/secret_lofi.wav --key wrong      # fails: error: corrupt
python3 bytesong.py decode examples/secret_lofi.wav --key rooftop    # prints secret message
```
