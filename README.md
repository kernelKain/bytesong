# bytesong

**bytesong turns a file or a short message into a chiptune song, and turns the song back into the exact same bytes.**

You give it up to 64 KB: a text message, a file, or piped input. It writes a `.wav` you can actually listen to. Each 4 bits of data become one note, and chords and drums are added on top. Decoding listens to the melody and rebuilds the original bytes bit for bit. Everything is one Python file using only the standard library.

![bytesong play: the song types out its own hidden message while it plays](assets/play_screen.svg)

## Entry details for judges

| | |
|---|---|
| Event | Code Olympics, Winter Championship 2026 |
| Lane | **Sprint** (300 counted lines, standard library only) |
| Line count | **299 / 300** with the official `sprint_count.py`, 0 lines over 120 characters (output below) |
| Dependencies | None. Python 3.10 or newer, standard library only. Tested on Python 3.14.4 (Linux). |
| Tests | 42 `unittest` cases in `tests/`, one command, offline, about 55 s |
| Demo video | _link added at submission_ |
| Built | Solo, inside the 72-hour window (Dec 18 to Dec 21, 2026). The commit history shows the build. |

```text
$ python3 sprint_count.py .
   299  bytesong.py
   299  TOTAL of 300: inside the limit
        6 test file(s) not counted
```

## Try it in 60 seconds

No install, no virtual environment, no network, no API keys.

```bash
git clone https://github.com/kernelKain/bytesong.git && cd bytesong

# 1. Hear and watch the example songs (pick a number, or Enter to quit)
python3 bytesong.py demo

# 2. Turn a message into a locked song and watch it play
python3 bytesong.py e -t "Meet at the rooftop at 9pm!" --mood lofi --key rooftop --play

# 3. Get the message back. No key or a wrong key fails cleanly.
python3 bytesong.py d postcard.wav                 # exit 1: error: locked
python3 bytesong.py d postcard.wav --key wrong     # exit 1: error: corrupt
python3 bytesong.py d postcard.wav --key rooftop   # prints: Meet at the rooftop at 9pm!

# 4. Look inside a song: tempo, mood, Musical DNA, signal margin, pitch roll
python3 bytesong.py i postcard.wav

# 5. Run the tests
python3 -m unittest discover -s tests -v
```

The program can also turn itself into a song and back. On my machine, encoding its own source takes 0.3 s and decoding takes 2.8 s:

```bash
python3 bytesong.py e bytesong.py -o /tmp/bytesong.wav
python3 bytesong.py d /tmp/bytesong.wav -o /tmp/recovered.py
cmp bytesong.py /tmp/recovered.py && echo "identical"
python3 /tmp/recovered.py --help
```

![A locked postcard: encode, wrong key, right key](assets/terminal_preview.svg)

## Commands

| Command | Short | What it does |
|---|---|---|
| `encode <file>` or `encode -t "text"` or `encode -` | `e` | Makes a song. Text defaults to `--slow` and `postcard.wav`. Files default to `--musical` and `<name>.wav`. A `.wav` input becomes `<name>.bytesong.wav`, so the input is never overwritten. |
| `decode <wav>` | `d` | Rebuilds the bytes. Without `-o`, text goes to the terminal. |
| `verify <file> <wav>` | `v` | Checks that a song holds exactly the bytes of a file. |
| `inspect <wav>` | `i` | Reads the header and the first 64 notes without decoding the data: tempo, mood, lock, length, Musical DNA, signal margin, pitch roll. |
| `play <wav>` | `p` | Plays the song with a live screen: spectrum, melody line, drum pads, progress and karaoke text. |
| `demo [number or name]` | | Jukebox over the songs in `examples/`. |

| Option | Meaning |
|---|---|
| `--mood bright\|lofi\|8bit\|synth` | Sound style. Each mood has its own scale, tone and drum kit. |
| `--slow`, `--fast` | 150 ms per note with drums, or 22 ms per note. The default `--musical` is 50 ms. |
| `--key <pass>` or `--key -` | Locks the song with a passphrase. `-` asks for it without echo, so it stays out of shell history. |
| `--play` | Plays the song right after encoding. |
| `--no-audio` | Shows the `play` screen without sound. |

Colour appears only on an interactive UTF-8 terminal. Pipes, redirects and `NO_COLOR=1` get plain text that fits in 80 columns.

## How it works

![bytesong encode and decode pipeline](assets/pipeline.svg)

1. **Pack.** The data is compressed with `zlib`, but only when that makes it smaller. With `--key`, it is XORed with a keystream from PBKDF2-HMAC-SHA256 and a random 8-byte salt.
2. **Header.** A 16-byte header stores the length, the CRC32, the mood, the tempo and the lock flag, plus its own 8-bit check. The header always plays at the fast tempo on one fixed scale, so the decoder can read it before it knows anything else about the song.
3. **Notes.** Each byte is split into two 4-bit values (0 to 15). Each value picks one of 16 notes in the mood's scale.
4. **Music on top.** Chords, drums, accents and a fade-out are added. The decoder never reads them, so they can't change the data.
5. **Decode.** For each note, the decoder measures the energy at the 16 possible pitches with the Goertzel algorithm and picks the strongest. Then it checks the header, unlocks, decompresses with a size cap, and checks the CRC32.

Here is a real song drawn note by note. Each pair of notes is one character of the hidden text:

![Map of every note in examples/chill_lofi_rain.wav](assets/song_map.svg)

### Main decisions

| Decision | Why |
|---|---|
| **16 tones at whole multiples of 25 Hz** | The decoder reads a 640-sample window (40 ms). A 25 Hz multiple fits a whole number of cycles in that window, so every tone measures as zero at every other tone's pitch. That is why the decoder can tell the notes apart cleanly. |
| **Goertzel instead of an FFT** | We only need 16 known pitches, not a full spectrum. Goertzel measures one pitch with a two-line loop. It also stops early when one pitch already holds more than 30% of the window's energy, which by Parseval's theorem can only be the winner. |
| **Chords below 500 Hz, drums only in the first 25 ms** | The music has to stay out of the decoder's way. Chord tones sit below the lowest melody note. Drums play only in samples 0 to 399 of a `--slow` note, and the decoder reads 400 to 1,039. Tests show 0 sample difference in that window with and without drums. |
| **Musical DNA from the CRC32** | The CRC32 is already in the header, so it costs no extra bytes. Two of its bits pick one of 4 chord progressions, and two more pick one of 4 drum grooves. A changed file sounds different. |
| **Fixed-tempo header** | The tempo is stored in the header, so the header itself can't depend on the tempo. It always uses the fast tempo, which solves that chicken-and-egg problem. |
| **Old files keep working** | The version number in the header encodes mood and tempo, and the decoder ignores all accompaniment. Songs recorded with v1.3 and v1.5 in `examples/` still decode exactly. |

![One --slow note: drum window, decoder window and release tail](assets/slow_note_anatomy.svg)

![Frequency plan of the four moods](assets/moods.svg)

More detail, including the exact wire format, is in [`SPEC.md`](SPEC.md).

## Bad input

Every failure is a one-line typed error on stderr with exit code 1. There are no tracebacks, and no half-written output files.

| Input | Result |
|---|---|
| A file over 64 KB, or stdin over 64 KB | `error: limit`, before the file is read in full |
| Not a WAV, a wrong WAV format, or a WAV chunk size that points past the end of the file | `error: format` |
| A cut-off song | `error: truncated` |
| Flipped bits, noise bursts, a forged header, or a wrong key | `error: corrupt` or `error: format` (header check, CRC32) |
| A zlib bomb in a forged payload | `error: corrupt`. Output is capped at the declared length + 1 byte. |
| A locked song with no key | `error: locked`, before any audio is decoded |
| Bytes that differ from the file in `verify` | `error: mismatch` |
| Decoding binary data without `-o` | `error: format` with a hint to use `-o` |
| Ctrl+C | exit 130, no traceback |
| `bytesong d song.wav \| head` | exits quietly when the reader closes the pipe |
| Binary payloads in `play` | control bytes show as spaces, so a payload can't send escape codes to your terminal |

A seeded fuzz test throws 500 hostile WAVs at the decoder (bit flips, noise bursts, truncation, garbage, wrong formats and forged headers). Every case must end with exit 0 and the exact bytes, or exit 1 and a typed error. This fuzz test found one real bug: stdlib `wave` raised a bare `RuntimeError` on a bad chunk size, which is now caught.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The 42 tests cover:

- **Framing:** every header version, zlib versus raw, the passphrase lock, zip-bomb limits.
- **Acoustics:** random noise of up to ±512 on every sample (the lowest 10 bits) across all moods and tempos, with 0 bit errors. Every chord and drum combination checked against the Parseval bounds. Drums cause 0 crosstalk. Gain changes don't affect decoding.
- **CLI:** aliases, exit codes in a real subprocess, stdin, the silent key prompt, colour and `NO_COLOR`, `play` and `demo` on a fake terminal, karaoke, locked and binary songs, the Musical DNA names, the melody row, the Windows player (mocked), the overwrite guard, Ctrl+C and a closed pipe.
- **Fuzz:** the 500-case hostile WAV test.
- **Sprint rules:** standard-library imports only, 300 lines or fewer, 0 lines over 120 characters, valid Python 3.10 syntax.
- **Examples:** all 9 songs in `examples/` decode to their expected content.

## Where the 300 lines go

Counted with the official rules: blank lines, comments and docstrings are free, and tests are not counted.

| Part | Functions | Lines |
|---|---|---|
| Constants, scales, moods, Musical DNA tables, small helpers | module level | 36 |
| Header, compression and passphrase lock | `CodecError`, `_check`, `nibbles_to_bytes`, `_xor_stream`, `pack_frame`, `unpack_header`, `unpack_payload` | 44 |
| Synthesizer and WAV writer | `_drum_buf`, `_note_table`, `encode_pcm`, `write_wav_pcm` | 36 |
| WAV reader and Goertzel decoder | `read_wav_pcm`, `goertzel_powers`, `_decode_nibbles`, `decode_pcm` | 39 |
| Result cards, live player and jukebox | `_box`, `_show`, `_play_wav`, `_demo` | 68 |
| Command line: input, arguments, error handling | `_resolve_key`, `_read_in`, `build_parser`, `main` | 76 |
| **Total** | | **299** |

## Limits

- **64 KB at most.** Bigger input fails at once with `error: limit`.
- **Lossless copies only.** Songs survive copying, re-saving as a plain WAV, and heavy sample noise. They do not survive MP3, AAC or Opus, or being played through a speaker and recorded with a microphone.
- **The lock is light.** PBKDF2-HMAC-SHA256 with a SHA-256 keystream and a plaintext CRC32 is fine for a playful postcard. It is not audited encryption.
- **Pure Python speed.** Compressible source code (30 KB) decodes in about 3 s. 50 KB of random data takes about 11 s.
- **Sound needs a player.** `play` uses `afplay`, `pw-play`, `aplay` or `ffplay`, or stdlib `winsound` on Windows. With none of them, it shows the screen silently. The Windows path has only been tested with mocks.
- **Long songs.** `play` decodes an open song once before it starts, which takes a few seconds for big files.

## Repository layout

```text
bytesong.py              the whole program (299 counted lines)
tests/                   42 unittest cases (not counted)
examples/                9 example songs made by bytesong.py, plus a guide
assets/                  diagrams and screenshots made from real program output and real song data
SPEC.md                  wire format, scales, Musical DNA, decoder maths, exit codes
CHANGELOG.md             version history
LICENSE                  MIT
```

The images in `assets/` were drawn from bytesong's own output: the terminal screens are captured sessions, and the song map, note anatomy and mood chart use the real samples and tables from `bytesong.py`.

## How I used AI

I built this solo during the 72-hour window with AI assistance: Antigravity (Gemini 4 and Claude models) and Kiro (Claude Opus 5.5).

- **Day 1, planning and design:** I picked the Sprint lane and the idea. With AI help I designed the header, the 25 Hz note grid and the list of tests.
- **Day 2, building:** AI drafted code and tests in small commits. I set the scope, kept the line count under the limit, ran the CLI and listened to the songs. Listening is what led to the chords, moods and drums.
- **Day 3, upgrades and review:** more features, fixes found by testing (the fuzz test found a real bug), a line-by-line review of `bytesong.py`, fresh-clone checks and the demo video.

All code was written inside the window. I have run and checked every part of `bytesong.py` and its tests, and I can explain each part of the code.

## License

MIT. See [`LICENSE`](LICENSE).
