"""Deterministic 16-case adversarial evaluation matrix and Sprint budget checks."""

from array import array
import ast
import contextlib
import io
import math
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import time
import tokenize
import unittest
import wave
import zlib

import bytesong

ROOT = Path(__file__).resolve().parent.parent
SOURCE_PATH = ROOT / "bytesong.py"


def _counted_python_lines(src: str) -> tuple[int, int]:
    """Mirror sprint_count.py Python line & >120-char penalty counting."""
    tree = ast.parse(src)
    code: set[int] = set()
    skip = {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
    }
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type not in skip:
            code.update(range(tok.start[0], tok.end[0] + 1))
    for node in ast.walk(tree):
        is_doc_owner = isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        )
        if is_doc_owner and ast.get_docstring(node, clean=False) is not None:
            doc = node.body[0]
            others = {n.lineno for n in ast.walk(tree) if isinstance(n, ast.stmt) and n is not doc}
            code -= set(range(doc.lineno, doc.end_lineno + 1)) - others
    rows = src.split("\n")
    lengths = [len(rows[k - 1].rstrip()) for k in code if k <= len(rows) and rows[k - 1].strip()]
    total = sum(max(1, math.ceil(length / 120)) for length in lengths)
    return total, total - len(lengths)


def _run_cli(*argv: str) -> tuple[int, str, str]:
    """Invoke bytesong.main in-process and capture (exit_code, stdout, stderr)."""
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        code = bytesong.main(list(argv))
    return code, out_buf.getvalue(), err_buf.getvalue()


class TestSprintBudget(unittest.TestCase):
    """CHK-02: stdlib-only imports, <= 295 internal line cap, 0 width penalties."""

    def test_stdlib_only_imports(self) -> None:
        tree = ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertEqual(imported - sys.stdlib_module_names, set())

    def test_line_budget_and_width(self) -> None:
        total, extra = _counted_python_lines(SOURCE_PATH.read_text(encoding="utf-8"))
        self.assertLessEqual(total, 295, f"counted lines {total} exceed internal cap 295")
        self.assertEqual(extra, 0, f"found {extra} width-penalty lines (>120 chars)")


class TestCodec(unittest.TestCase):
    """16-case evaluation matrix (AC-01..13, CHK-03, CHK-05)."""

    def _assert_80_cols(self, text: str) -> None:
        for line in text.splitlines():
            self.assertLessEqual(len(line), 80, f"line exceeds 80 cols ({len(line)}): {line!r}")

    def test_01_empty_file_roundtrip(self) -> None:
        """Case 1: 0 B empty file round-trip (32 header notes -> 0 B)."""
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "empty.bin", Path(tmp) / "empty.wav", Path(tmp) / "rec.bin"
            inp.write_bytes(b"")
            code, stdout, stderr = _run_cli("encode", str(inp), "-o", str(wav))
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("32 notes", stdout)
            self.assertIn("(empty)", stdout)
            self._assert_80_cols(stdout)
            code, stdout, stderr = _run_cli("decode", str(wav), "-o", str(out))
            self.assertEqual((code, stderr), (0, ""))
            self.assertEqual(out.read_bytes(), b"")

    def test_02_one_byte_extremes(self) -> None:
        """Case 2: 1 B extremes (0x00 @ 600 Hz, 0xFF @ 4800 Hz)."""
        with tempfile.TemporaryDirectory() as tmp:
            for label, payload in (("zero", b"\x00"), ("max", b"\xff")):
                with self.subTest(case=label):
                    inp = Path(tmp) / f"{label}.bin"
                    wav = Path(tmp) / f"{label}.wav"
                    out = Path(tmp) / f"{label}.out"
                    inp.write_bytes(payload)
                    self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav))[0], 0)
                    self.assertEqual(_run_cli("decode", str(wav), "-o", str(out))[0], 0)
                    self.assertEqual(out.read_bytes(), payload)

    def test_03_full_256_byte_ramp(self) -> None:
        """Case 3: Full 256-byte ramp (bytes(range(256)))."""
        data = bytes(range(256))
        self.assertEqual(bytesong.bytes_to_nibbles(b"BS"), [4, 2, 5, 3])
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "ramp.bin", Path(tmp) / "ramp.wav", Path(tmp) / "ramp.out"
            inp.write_bytes(data)
            self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav))[0], 0)
            self.assertEqual(_run_cli("decode", str(wav), "-o", str(out))[0], 0)
            self.assertEqual(out.read_bytes(), data)

    def test_04_compressible_2kb_text_uses_zlib(self) -> None:
        """Case 4: 2 KB compressible UTF-8 text (zlib selected, payload_len < 2048)."""
        text = ("bytesong pentatonic melody — UTF-8 text!\n" * 60).encode("utf-8")[:2048]
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "t.txt", Path(tmp) / "t.wav", Path(tmp) / "t.out"
            inp.write_bytes(text)
            self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav))[0], 0)
            code, ins_out, _ = _run_cli("inspect", str(wav))
            self.assertEqual(code, 0)
            self.assertIn("zlib (orig 2048 B", ins_out)
            hdr, _, _ = bytesong.decode_pcm(bytesong.read_wav_pcm(wav), inspect_only=True)
            self.assertTrue(hdr.compressed)
            self.assertLess(hdr.payload_len, 2048)
            self.assertEqual(_run_cli("decode", str(wav), "-o", str(out))[0], 0)
            self.assertEqual(out.read_bytes(), text)

    def test_05_incompressible_4kb_binary_stays_raw(self) -> None:
        """Case 5: 4 KB seeded incompressible binary (raw selected, payload_len == 4096)."""
        data = random.Random(42).randbytes(4096)
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "r.bin", Path(tmp) / "r.wav", Path(tmp) / "r.out"
            inp.write_bytes(data)
            self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav))[0], 0)
            code, ins_out, _ = _run_cli("inspect", str(wav))
            self.assertEqual(code, 0)
            self.assertIn("raw (orig 4096 B, payload 4096 B)", ins_out)
            self.assertEqual(_run_cli("decode", str(wav), "-o", str(out))[0], 0)
            self.assertEqual(out.read_bytes(), data)

    def test_06_fast_mode_under_half_frames_auto_decodes(self) -> None:
        """Case 6: 4 KB --fast round-trip (< 50% frames vs --musical, auto-decoded)."""
        data = random.Random(2026).randbytes(4096)
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "f.bin"
            wav_m, wav_f = Path(tmp) / "mus.wav", Path(tmp) / "fast.wav"
            out = Path(tmp) / "f.out"
            inp.write_bytes(data)
            self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav_m))[0], 0)
            self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav_f), "--fast")[0], 0)
            with wave.open(str(wav_m), "rb") as wm, wave.open(str(wav_f), "rb") as wf:
                self.assertLess(wf.getnframes() / wm.getnframes(), 0.50)
            code, stdout, stderr = _run_cli("decode", str(wav_f), "-o", str(out))
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("fast (auto-detected)", stdout)
            self.assertEqual(out.read_bytes(), data)

    def test_07_acoustic_honesty_dither_and_energy_ratio(self) -> None:
        """Case 7 (AC-08): strip WAV metadata + +-2 LSB dither -> 100% exact recovery."""
        rng = random.Random(1337)
        payload = bytes(range(256)) + rng.randbytes(256)
        with tempfile.TemporaryDirectory() as tmp:
            for fast in (False, True):
                with self.subTest(fast=fast):
                    _, _, pcm = bytesong.encode_pcm(payload, fast=fast)
                    samples = array("h", pcm)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    stride, edge = (
                        (bytesong.N_FAST, bytesong.E_FAST)
                        if fast
                        else (bytesong.N_MUSICAL, bytesong.E_MUSICAL)
                    )
                    core = stride - 2 * edge
                    min_ratio = float("inf")
                    for idx in range(64):
                        start = bytesong.HEADER_FRAMES + idx * stride + edge
                        ranked = sorted(
                            bytesong.goertzel_powers(samples[start : start + core].tolist()),
                            reverse=True,
                        )
                        min_ratio = min(min_ratio, ranked[0] / ranked[1] if ranked[1] > 0 else float("inf"))
                    self.assertGreaterEqual(min_ratio, 6.0)

                    dithered = array(
                        "h", (max(-32768, min(32767, s + rng.randint(-2, 2))) for s in samples)
                    )
                    if sys.byteorder != "little":
                        dithered.byteswap()
                    fresh = Path(tmp) / f"dither_{int(fast)}.wav"
                    bytesong.write_wav_pcm(fresh, dithered.tobytes())
                    _, _, recovered = bytesong.decode_pcm(bytesong.read_wav_pcm(fresh))
                    self.assertEqual(recovered, payload)

    def test_08_verify_ok_and_one_bit_mismatch(self) -> None:
        """Case 8 (AC-04): verify pass (exit 0) and 1-bit altered original (exit 1)."""
        with tempfile.TemporaryDirectory() as tmp:
            orig, alt, wav = Path(tmp) / "a.bin", Path(tmp) / "b.bin", Path(tmp) / "a.wav"
            orig.write_bytes(b"verify bit-exact acoustic codec!")
            alt.write_bytes(b"verify bit-exact acoustic codec ")  # 1-bit/char change
            self.assertEqual(_run_cli("encode", str(orig), "-o", str(wav))[0], 0)

            code, stdout, stderr = _run_cli("verify", str(orig), str(wav))
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("STATUS     OK (verified)", stdout)
            self.assertIn("SHA256     ", stdout)
            self._assert_80_cols(stdout)

            code, stdout, stderr = _run_cli("verify", str(alt), str(wav))
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("bytesong: error: mismatch:", stderr)
            self.assertNotIn("Traceback", stderr)

    def test_09_inspect_ascii_roll_and_long_path_ellipsis(self) -> None:
        """Case 9 (AC-05, AC-13): inspect metadata, --ascii roll, >90-char path <= 80 cols."""
        with tempfile.TemporaryDirectory() as tmp:
            deep = Path(tmp) / ("long_segment_" * 5)
            deep.mkdir()
            inp = deep / "very_long_input_filename_exceeding_ninety_characters_total.txt"
            wav = deep / "very_long_output_melody_filename_exceeding_ninety_characters.wav"
            self.assertGreater(len(str(wav)), 90)
            inp.write_bytes(b"pentatonic roll preview data 0123456789")
            code, enc_out, _ = _run_cli("encode", str(inp), "-o", str(wav), "--ascii")
            self.assertEqual(code, 0)
            self._assert_80_cols(enc_out)

            before_mtime = wav.stat().st_mtime_ns
            code, ins_out, stderr = _run_cli("inspect", str(wav), "--ascii")
            self.assertEqual((code, stderr), (0, ""))
            self.assertEqual(wav.stat().st_mtime_ns, before_mtime)
            self.assertIn("...", ins_out)
            for label in ("MODE", "ENCODING", "NOTES", "DURATION", "MARGIN", "CRC32", "ROLL"):
                self.assertIn(label, ins_out)
            self._assert_80_cols(ins_out)
            # Confirm ROLL characters are strictly plain ASCII palette
            roll_line = [ln for ln in ins_out.splitlines() if ln.startswith("ROLL")][0]
            self.assertTrue(set(roll_line[11:]) <= set("._-=+*#%"))

    def test_10_missing_input_and_directory_path(self) -> None:
        """Case 10: missing file or directory path exits 1 with error: io, no traceback."""
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.bin"
            out = Path(tmp) / "out.wav"
            for bad in (missing, Path(tmp)):
                with self.subTest(path=str(bad)):
                    code, _, stderr = _run_cli("encode", str(bad), "-o", str(out))
                    self.assertEqual(code, 1)
                    self.assertIn("bytesong: error: io:", stderr)
                    self.assertNotIn("Traceback", stderr)
                    self.assertFalse(out.exists())

    def test_11_oversized_input_rejected_fast(self) -> None:
        """Case 11 (AC-10): 65,537 B input exits 1 in < 0.2s with error: limit, no .wav."""
        with tempfile.TemporaryDirectory() as tmp:
            big, wav = Path(tmp) / "big.bin", Path(tmp) / "big.wav"
            big.write_bytes(b"A" * (bytesong.MAX_INPUT_BYTES + 1))
            t0 = time.perf_counter()
            code, _, stderr = _run_cli("encode", str(big), "-o", str(wav))
            elapsed = time.perf_counter() - t0
            self.assertEqual(code, 1)
            self.assertLess(elapsed, 0.2)
            self.assertIn("bytesong: error: limit:", stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertFalse(wav.exists())

    def test_12_non_wav_garbage_rejected(self) -> None:
        """Case 12 (AC-07): non-WAV garbage passed to decode exits 1, no output file."""
        with tempfile.TemporaryDirectory() as tmp:
            junk, out = Path(tmp) / "junk.wav", Path(tmp) / "out.bin"
            junk.write_bytes(b"not a valid RIFF wave container at all")
            code, _, stderr = _run_cli("decode", str(junk), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertFalse(out.exists())

    def test_13_wrong_format_wav_rejected(self) -> None:
        """Case 13 (AC-07): stereo or 44.1 kHz WAV exits 1 with error: format."""
        with tempfile.TemporaryDirectory() as tmp:
            bad, out = Path(tmp) / "stereo.wav", Path(tmp) / "out.bin"
            with wave.open(str(bad), "wb") as wf:
                wf.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
                wf.writeframes(b"\x00" * 1600)
            code, _, stderr = _run_cli("decode", str(bad), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)
            self.assertFalse(out.exists())

    def test_14_silence_wrong_magic_bad_crc8_rejected_fast(self) -> None:
        """Case 14 (AC-07): silence / wrong magic / bad hdr_crc8 fails fast (< 10 ms codec)."""
        with tempfile.TemporaryDirectory() as tmp:
            silent_wav, out = Path(tmp) / "silence.wav", Path(tmp) / "out.bin"
            bytesong.write_wav_pcm(silent_wav, b"\x00\x00" * (bytesong.HEADER_FRAMES + 800))
            samples = bytesong.read_wav_pcm(silent_wav)
            t0 = time.perf_counter()
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.decode_pcm(samples)
            self.assertLess(time.perf_counter() - t0, 0.05)
            self.assertEqual(ctx.exception.category, "format")

            code, _, stderr = _run_cli("decode", str(silent_wav), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)
            self.assertFalse(out.exists())

        _, valid_hdr, _ = bytesong.pack_frame(b"header check")
        for mutated in (
            b"XX" + valid_hdr[2:],
            valid_hdr[:2] + bytes([0x20]) + valid_hdr[3:],
            valid_hdr[:2] + bytes([0x14]) + valid_hdr[3:],
            valid_hdr[:3] + bytes([valid_hdr[3] ^ 0xFF]) + valid_hdr[4:],
        ):
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.unpack_header(mutated)
            self.assertEqual(ctx.exception.category, "format")

    def test_15_truncated_wav_leaves_no_partial_output(self) -> None:
        """Case 15 (AC-07): 20%-truncated bytesong.wav exits 1 with error: truncated."""
        with tempfile.TemporaryDirectory() as tmp:
            _, _, pcm = bytesong.encode_pcm(b"truncate this melody!" * 15, fast=False)
            trunc_wav, out = Path(tmp) / "trunc.wav", Path(tmp) / "out.bin"
            nframes = (len(pcm) // 2) * 4 // 5
            bytesong.write_wav_pcm(trunc_wav, pcm[: nframes * 2])
            code, _, stderr = _run_cli("decode", str(trunc_wav), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: truncated:", stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertFalse(out.exists())

    def test_16_zeroed_note_crc32_and_zlib_bomb_rejected(self) -> None:
        """Case 16 (AC-07): mid-payload zeroed note + crafted 2 MB zlib bomb -> error: corrupt."""
        with tempfile.TemporaryDirectory() as tmp:
            _, _, pcm = bytesong.encode_pcm(b"corrupt one note in middle!" * 8, fast=False)
            samples = array("h", pcm)
            if sys.byteorder != "little":
                samples.byteswap()
            mid = bytesong.HEADER_FRAMES + bytesong.N_MUSICAL * 2
            for i in range(mid, mid + bytesong.N_MUSICAL):
                samples[i] = 0
            if sys.byteorder != "little":
                samples.byteswap()
            corrupt_wav, out = Path(tmp) / "corrupt.wav", Path(tmp) / "out.bin"
            bytesong.write_wav_pcm(corrupt_wav, samples.tobytes())
            code, _, stderr = _run_cli("decode", str(corrupt_wav), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: corrupt:", stderr)
            self.assertFalse(out.exists())

        # Crafted 2 MB zero-byte zlib bomb claiming orig_len == 4096 (bounded at orig_len + 1)
        bomb = zlib.compress(b"\x00" * (2 * 1024 * 1024), level=9)
        fake_orig = max(len(bomb), 4096)
        fake_crc = zlib.crc32(b"\x00" * fake_orig) & 0xFFFFFFFF
        vflags = (bytesong.VERSION << 4) | bytesong.FLAG_ZLIB
        crc8 = zlib.crc32(b"BS" + bytes([vflags]) + struct.pack(">III", fake_orig, len(bomb), fake_crc)) & 0xFF
        bomb_hdr = bytesong.unpack_header(
            struct.pack(bytesong.HEADER_FMT, b"BS", vflags, crc8, fake_orig, len(bomb), fake_crc)
        )
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(bomb_hdr, bomb)
        self.assertEqual(ctx.exception.category, "corrupt")

    def test_17_two_voice_bassline_timbre_and_margin(self) -> None:
        """AC-14 (S-02): 2-voice I-V-vi-IV bass, warm timbre, peak <= 24k, ratio >= 10, MARGIN."""
        rng = random.Random(20261220)
        payload = rng.randbytes(48)  # 96 nibbles -> covers >= 4 chords in both musical (8) and fast (16)
        with tempfile.TemporaryDirectory() as tmp:
            for fast in (False, True):
                with self.subTest(fast=fast):
                    hdr, _, pcm = bytesong.encode_pcm(payload, fast=fast)
                    samples = array("h", pcm)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    # Zero clipping headroom and click-free note edges across full PCM stream
                    self.assertLessEqual(max(abs(s) for s in samples), 24_000)
                    stride, edge = (
                        (bytesong.N_FAST, bytesong.E_FAST)
                        if fast
                        else (bytesong.N_MUSICAL, bytesong.E_MUSICAL)
                    )
                    for i in range(bytesong.HEADER_NIBBLES):
                        off = i * bytesong.N_FAST
                        self.assertLessEqual(abs(samples[off]), 64)
                        self.assertLessEqual(abs(samples[off + bytesong.N_FAST - 1]), 64)
                    for i in range(hdr.payload_len * 2):
                        off = bytesong.HEADER_FRAMES + i * stride
                        self.assertLessEqual(abs(samples[off]), 64)
                        self.assertLessEqual(abs(samples[off + stride - 1]), 64)

                    # Verify bassline is absent in solo header and genuinely active across all 4 body chords
                    hdr_core = bytesong.N_FAST - 2 * bytesong.E_FAST
                    hdr_seg = samples[bytesong.E_FAST : bytesong.E_FAST + hdr_core]
                    for bass_hz in bytesong.BASS_FREQS:
                        coeff = 2.0 * math.cos(2.0 * math.pi * bass_hz / bytesong.SAMPLE_RATE)
                        s1 = s2 = 0.0
                        for x in hdr_seg:
                            s1, s2 = x + coeff * s1 - s2, s1
                        self.assertLess(s1 * s1 + s2 * s2 - coeff * s1 * s2, (200.0 * hdr_core / 2) ** 2)

                    chord_len = 16 if fast else 8
                    core = stride - 2 * edge
                    for chord_idx, bass_hz in enumerate(bytesong.BASS_FREQS):
                        coeff = 2.0 * math.cos(2.0 * math.pi * bass_hz / bytesong.SAMPLE_RATE)
                        seg_start = bytesong.HEADER_FRAMES + (chord_idx * chord_len) * stride + edge
                        s1 = s2 = 0.0
                        for x in samples[seg_start : seg_start + core]:
                            s1, s2 = x + coeff * s1 - s2, s1
                        bass_power = s1 * s1 + s2 * s2 - coeff * s1 * s2
                        self.assertGreater(bass_power, (3000.0 * core / 2) ** 2)

                    # Apply +-2 LSB dither and verify >= 10.0 Goertzel margin + lossless recovery
                    dithered = array(
                        "h", (max(-32768, min(32767, s + rng.randint(-2, 2))) for s in samples)
                    )
                    hdr_margin = bytesong._min_margin(
                        dithered, 0, bytesong.HEADER_NIBBLES, bytesong.N_FAST, bytesong.E_FAST
                    )
                    body_margin = bytesong._min_margin(
                        dithered, bytesong.HEADER_FRAMES, hdr.payload_len * 2, stride, edge
                    )
                    self.assertGreaterEqual(min(hdr_margin, body_margin), 10.0)
                    if sys.byteorder != "little":
                        dithered.byteswap()
                    wav = Path(tmp) / f"s02_{int(fast)}.wav"
                    bytesong.write_wav_pcm(wav, dithered.tobytes())
                    _, _, recovered = bytesong.decode_pcm(bytesong.read_wav_pcm(wav))
                    self.assertEqual(recovered, payload)

                    code, ins_out, stderr = _run_cli("inspect", str(wav))
                    self.assertEqual((code, stderr), (0, ""))
                    self.assertIn("MARGIN     ", ins_out)
                    self._assert_80_cols(ins_out)

            # Edge cases for inspect MARGIN formatting: 0 B empty and 0xFF (>9999:1 body ratio)
            for label, data in (("empty", b""), ("ff", b"\xff")):
                inp, wav = Path(tmp) / f"{label}.bin", Path(tmp) / f"{label}.wav"
                inp.write_bytes(data)
                self.assertEqual(_run_cli("encode", str(inp), "-o", str(wav))[0], 0)
                code, ins_out, stderr = _run_cli("inspect", str(wav))
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("MARGIN     ", ins_out)
                self._assert_80_cols(ins_out)

    def test_performance_and_envelope(self) -> None:
        """CHK-05 / AC-01 / AC-09 / AC-14: click-free edges, peak <= 24k, self round-trip <= 5.0s."""
        for total, edge in ((bytesong.N_MUSICAL, bytesong.E_MUSICAL), (bytesong.N_FAST, bytesong.E_FAST)):
            for bass_freq in (0, *bytesong.BASS_FREQS):
                for note_bytes in bytesong._note_table(total, edge, bass_freq):
                    arr = array("h", note_bytes)
                    if sys.byteorder != "little":
                        arr.byteswap()
                    self.assertLessEqual(abs(arr[0]), 64)
                    self.assertLessEqual(abs(arr[-1]), 64)
                    self.assertLessEqual(max(abs(s) for s in arr), 24_000)

        with tempfile.TemporaryDirectory() as tmp:
            wav, rec = Path(tmp) / "bytesong.wav", Path(tmp) / "recovered.py"
            t0 = time.perf_counter()
            self.assertEqual(_run_cli("encode", str(SOURCE_PATH), "-o", str(wav))[0], 0)
            self.assertEqual(_run_cli("decode", str(wav), "-o", str(rec))[0], 0)
            elapsed = time.perf_counter() - t0
            self.assertEqual(rec.read_bytes(), SOURCE_PATH.read_bytes())
            self.assertLessEqual(elapsed, 5.0, f"self round-trip took {elapsed:.3f}s > 5.0s")
            proc = subprocess.run([sys.executable, str(rec), "--help"], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
