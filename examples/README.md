# Example songs

Every `.wav` here was made by `bytesong.py` itself. Nothing was edited in an audio tool. Each file is 16 kHz, 16-bit mono PCM, and each one decodes back to its exact original bytes.

The quickest way to hear them is the built-in jukebox:

```bash
python3 bytesong.py demo            # menu: type a number or part of a name
python3 bytesong.py demo chill      # jump straight to one track
```

![Map of every note in chill_lofi_rain.wav](../assets/song_map.svg)

## The four `--slow` showcase tracks

Made with v1.7 from short text messages (`python3 bytesong.py e -t "<message>" --mood <mood> -o examples/<name>.wav`). Each mood has its own drum kit. The chord progression and drum groove come from the message's CRC32, so a different message gives a different song. The DNA column shows the names that `inspect` and `play` print.

| File | Message size | Mood | Musical DNA | Length | Try it |
|---|---|---|---|---|---|
| [`musicbox_bright.wav`](musicbox_bright.wav) | 36 B | `bright` | Pop + Half-Time | 11.5 s | `python3 bytesong.py demo musicbox` |
| [`chill_lofi_rain.wav`](chill_lofi_rain.wav) | 48 B | `lofi` | Lo-Fi Jazz + Boom-Bap | 15.1 s | `python3 bytesong.py demo chill` |
| [`arcade_boss_8bit.wav`](arcade_boss_8bit.wav) | 44 B | `8bit` | Emotional + Breakbeat | 13.9 s | `python3 bytesong.py demo boss` |
| [`midnight_synthwave.wav`](midnight_synthwave.wav) | 38 B | `synth` | Dark Synth + 4-on-the-Floor | 12.1 s | `python3 bytesong.py demo midnight` |

## Older files, kept on purpose

These were recorded with earlier releases and never re-made. They prove that today's decoder still reads old files exactly. The `hello_*` files and `secret_lofi.wav` come from v1.3 and have a single bass note. `arcade_8bit.wav` and `dream_synth.wav` come from v1.5 and add a 100 Hz kick. New encodes use chord pads instead, and the decoder ignores the accompaniment either way.

| File | Made from | Tempo | Mood | Lock | Length | Try it |
|---|---|---|---|---|---|---|
| [`hello.txt`](hello.txt) | 70 B of text | — | — | — | — | the original for both `hello_*.wav` files |
| [`hello_musical.wav`](hello_musical.wav) | `hello.txt` | `--musical` (50 ms/note) | `bright` | open | 7.7 s | `python3 bytesong.py v examples/hello.txt examples/hello_musical.wav` |
| [`hello_fast.wav`](hello_fast.wav) | `hello.txt` | `--fast` (22 ms/note) | `bright` | open | 3.8 s | `python3 bytesong.py v examples/hello.txt examples/hello_fast.wav` |
| [`secret_lofi.wav`](secret_lofi.wav) | 27 B of text | `--musical` | `lofi` | locked, key `rooftop` | 4.2 s | `python3 bytesong.py d examples/secret_lofi.wav --key rooftop` |
| [`arcade_8bit.wav`](arcade_8bit.wav) | 40 B of text | `--musical` | `8bit` | open | 4.7 s | `python3 bytesong.py demo arcade_8bit` |
| [`dream_synth.wav`](dream_synth.wav) | 42 B of text | `--musical` | `synth` | open | 4.9 s | `python3 bytesong.py demo dream` |

## More things to try

```bash
# Print a track's hidden message
python3 bytesong.py d examples/chill_lofi_rain.wav

# Show tempo, mood, Musical DNA, signal margin and pitch roll (read-only, under 0.2 s)
python3 bytesong.py i examples/midnight_synthwave.wav

# Check that a song holds exactly the bytes of a file
python3 bytesong.py v examples/hello.txt examples/hello_musical.wav

# Locked postcard: no key fails, the right key prints the message
python3 bytesong.py d examples/secret_lofi.wav
python3 bytesong.py d examples/secret_lofi.wav --key rooftop
```
