"""Unit tests for bytesong binary framing, safety guards, and Sprint budget."""

from array import array
import ast
import io
import math
from pathlib import Path
import random
import struct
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


class TestSprintBudget(unittest.TestCase):
    """CHK-02: stdlib-only imports, <= 285 internal line cap, 0 width penalties."""

    def test_stdlib_only_imports(self) -> None:
        tree = ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        non_stdlib = imported - sys.stdlib_module_names
        self.assertEqual(non_stdlib, set(), f"non-stdlib imports found: {non_stdlib}")

    def test_line_budget_and_width(self) -> None:
        total, extra = _counted_python_lines(SOURCE_PATH.read_text(encoding="utf-8"))
        self.assertLessEqual(total, 285, f"counted lines {total} exceed internal cap 285")
        self.assertEqual(extra, 0, f"found {extra} width-penalty lines (>120 chars)")


class TestBinaryFraming(unittest.TestCase):
    """AC-02, AC-03, AC-07: binary frame contract, auto-zlib, and safety guards."""

    def test_roundtrip_boundary_payloads(self) -> None:
        rng = random.Random(20261219)
        cases = [
            b"",
            b"\x00",
            b"\xff",
            bytes(range(256)),
            rng.randbytes(4096),
            b"bytesong-cap" * 5461 + b"x" * 4,  # exact 65,536 B cap
        ]
        self.assertEqual(len(cases[-1]), bytesong.MAX_INPUT_BYTES)
        for fast in (False, True):
            for data in cases:
                with self.subTest(size=len(data), fast=fast):
                    hdr, hdr_bytes, payload = bytesong.pack_frame(data, fast=fast)
                    self.assertEqual(len(hdr_bytes), bytesong.HEADER_SIZE)
                    decoded_hdr = bytesong.unpack_header(hdr_bytes)
                    self.assertEqual(decoded_hdr, hdr)
                    self.assertEqual(decoded_hdr.fast, fast)
                    restored = bytesong.unpack_payload(decoded_hdr, payload)
                    self.assertEqual(restored, data)

    def test_auto_zlib_vs_raw_selection(self) -> None:
        repetitive = b"bytesong pentatonic melody! " * 80  # > 2 KB
        hdr_z, _, payload_z = bytesong.pack_frame(repetitive)
        self.assertTrue(hdr_z.compressed)
        self.assertLess(hdr_z.payload_len, len(repetitive))
        self.assertEqual(len(payload_z), hdr_z.payload_len)

        incompressible = random.Random(42).randbytes(2048)
        hdr_r, _, payload_r = bytesong.pack_frame(incompressible)
        self.assertFalse(hdr_r.compressed)
        self.assertEqual(hdr_r.payload_len, len(incompressible))
        self.assertEqual(payload_r, incompressible)

    def test_nibble_order_and_roundtrip(self) -> None:
        # 'B' = 0x42 -> [4, 2], 'S' = 0x53 -> [5, 3]
        self.assertEqual(bytesong.bytes_to_nibbles(b"BS"), [4, 2, 5, 3])
        self.assertEqual(bytesong.nibbles_to_bytes([4, 2, 5, 3]), b"BS")
        all_bytes = bytes(range(256))
        self.assertEqual(bytesong.nibbles_to_bytes(bytesong.bytes_to_nibbles(all_bytes)), all_bytes)
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.nibbles_to_bytes([1, 2, 3])
        self.assertEqual(ctx.exception.category, "corrupt")

    def test_oversized_input_rejected(self) -> None:
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.pack_frame(b"A" * (bytesong.MAX_INPUT_BYTES + 1))
        self.assertEqual(ctx.exception.category, "limit")

    def test_header_validation_rejects_bad_headers(self) -> None:
        _, valid_hdr, _ = bytesong.pack_frame(b"hello bytesong")
        bad_magic = b"XX" + valid_hdr[2:]
        bad_version = valid_hdr[:2] + bytes([0x20]) + valid_hdr[3:]
        bad_reserved = valid_hdr[:2] + bytes([0x14]) + valid_hdr[3:]
        bad_crc8 = valid_hdr[:3] + bytes([valid_hdr[3] ^ 0xFF]) + valid_hdr[4:]

        for label, raw_hdr in [
            ("magic", bad_magic),
            ("version", bad_version),
            ("reserved", bad_reserved),
            ("crc8", bad_crc8),
        ]:
            with self.subTest(case=label):
                with self.assertRaises(bytesong.CodecError) as ctx:
                    bytesong.unpack_header(raw_hdr)
                self.assertEqual(ctx.exception.category, "format")

        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_header(valid_hdr[:-1])
        self.assertEqual(ctx.exception.category, "truncated")

        # Valid crc8 but orig_len > MAX_INPUT_BYTES, payload_len > orig_len, or raw len mismatch
        bad_length_cases = [
            (bytesong.FLAG_ZLIB, bytesong.MAX_INPUT_BYTES + 1, 10),
            (bytesong.FLAG_ZLIB, 100, 101),
            (0, 100, 50),
        ]
        for flags, orig_len, pay_len in bad_length_cases:
            with self.subTest(flags=flags, orig_len=orig_len, pay_len=pay_len):
                vflags = (bytesong.VERSION << 4) | flags
                crc8 = (
                    zlib.crc32(b"BS" + bytes([vflags]) + struct.pack(">III", orig_len, pay_len, 0))
                    & 0xFF
                )
                bad_hdr = struct.pack(bytesong.HEADER_FMT, b"BS", vflags, crc8, orig_len, pay_len, 0)
                with self.assertRaises(bytesong.CodecError) as ctx:
                    bytesong.unpack_header(bad_hdr)
                self.assertEqual(ctx.exception.category, "format")

    def test_payload_corruption_truncation_and_zlib_bomb(self) -> None:
        hdr, _, payload = bytesong.pack_frame(b"check payload integrity!" * 10)
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(hdr, payload[:-1])
        self.assertEqual(ctx.exception.category, "truncated")

        flipped = bytearray(payload)
        flipped[len(flipped) // 2] ^= 0x01
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(hdr, bytes(flipped))
        self.assertEqual(ctx.exception.category, "corrupt")

        # Raw payload single-bit flip triggers CRC32 mismatch
        raw_hdr, _, raw_payload = bytesong.pack_frame(random.Random(7).randbytes(64))
        self.assertFalse(raw_hdr.compressed)
        raw_flipped = bytearray(raw_payload)
        raw_flipped[0] ^= 0x01
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(raw_hdr, bytes(raw_flipped))
        self.assertEqual(ctx.exception.category, "corrupt")

        # Crafted 2 MB zero-byte zlib bomb claiming orig_len == 4096 (bounded at orig_len + 1)
        small_bomb = zlib.compress(b"\x00" * (2 * 1024 * 1024), level=9)
        fake_orig = max(len(small_bomb), 4096)
        fake_crc = zlib.crc32(b"\x00" * fake_orig) & 0xFFFFFFFF
        vflags = (bytesong.VERSION << 4) | bytesong.FLAG_ZLIB
        crc8 = (
            zlib.crc32(
                b"BS" + bytes([vflags]) + struct.pack(">III", fake_orig, len(small_bomb), fake_crc)
            )
            & 0xFF
        )
        bomb_hdr = bytesong.unpack_header(
            struct.pack(
                bytesong.HEADER_FMT, b"BS", vflags, crc8, fake_orig, len(small_bomb), fake_crc
            )
        )
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(bomb_hdr, small_bomb)
        self.assertEqual(ctx.exception.category, "corrupt")


class TestCodec(unittest.TestCase):
    """AC-01, AC-06, AC-08, AC-09, EP-01, CHK-05: WAV synth and Goertzel decoder."""

    def test_wav_roundtrip_and_dual_tempo_auto_decode(self) -> None:
        rng = random.Random(20261220)
        cases = [b"", b"\x00", b"\xff", bytes(range(256)), rng.randbytes(512)]
        with tempfile.TemporaryDirectory() as tmp:
            for idx, data in enumerate(cases):
                wav_mus = Path(tmp) / f"case_{idx}_mus.wav"
                wav_fast = Path(tmp) / f"case_{idx}_fast.wav"
                hdr_m, _, pcm_m = bytesong.encode_pcm(data, fast=False)
                hdr_f, _, pcm_f = bytesong.encode_pcm(data, fast=True)
                bytesong.write_wav_pcm(wav_mus, pcm_m)
                bytesong.write_wav_pcm(wav_fast, pcm_f)

                with wave.open(str(wav_mus), "rb") as wf:
                    self.assertEqual(
                        (wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getcomptype()),
                        (1, 2, bytesong.SAMPLE_RATE, "NONE"),
                    )

                samples_m = bytesong.read_wav_pcm(wav_mus)
                samples_f = bytesong.read_wav_pcm(wav_fast)
                dec_m_hdr, _, rec_m = bytesong.decode_pcm(samples_m)
                dec_f_hdr, _, rec_f = bytesong.decode_pcm(samples_f)
                self.assertEqual(dec_m_hdr, hdr_m)
                self.assertEqual(dec_f_hdr, hdr_f)
                self.assertEqual(rec_m, data)
                self.assertEqual(rec_f, data)

            # AC-06: 4 KB --fast frame count must be < 50% (~44%) of --musical
            blob_4k = rng.randbytes(4096)
            _, _, pcm_4k_m = bytesong.encode_pcm(blob_4k, fast=False)
            _, _, pcm_4k_f = bytesong.encode_pcm(blob_4k, fast=True)
            frames_m, frames_f = len(pcm_4k_m) // 2, len(pcm_4k_f) // 2
            self.assertLess(frames_f / frames_m, 0.50)

    def test_acoustic_only_dither_and_energy_margin(self) -> None:
        """AC-08 & EP-01: strip WAV metadata + +-2 LSB dither, verify >= 6.0 bin energy ratio."""
        rng = random.Random(1337)
        payload = bytes(range(256)) + rng.randbytes(256)
        with tempfile.TemporaryDirectory() as tmp:
            for fast in (False, True):
                with self.subTest(fast=fast):
                    _, _, pcm = bytesong.encode_pcm(payload, fast=fast)
                    samples = array("h")
                    samples.frombytes(pcm)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    # Check min Goertzel winner/runner-up ratio >= 6.0 on clean audio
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
                        ratio = ranked[0] / ranked[1] if ranked[1] > 0 else float("inf")
                        min_ratio = min(min_ratio, ratio)
                    self.assertGreaterEqual(min_ratio, 6.0)

                    # Strip metadata into fresh WAV and add +-2 LSB random integer dither
                    dithered = array(
                        "h", (max(-32768, min(32767, s + rng.randint(-2, 2))) for s in samples)
                    )
                    if sys.byteorder != "little":
                        dithered.byteswap()
                    fresh_wav = Path(tmp) / f"dither_{int(fast)}.wav"
                    bytesong.write_wav_pcm(fresh_wav, dithered.tobytes())
                    _, _, recovered = bytesong.decode_pcm(bytesong.read_wav_pcm(fresh_wav))
                    self.assertEqual(recovered, payload)

    def test_wav_validation_truncation_and_note_corruption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_file = Path(tmp) / "not_a_wav.bin"
            bad_file.write_bytes(b"definitely not a RIFF wave file")
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.read_wav_pcm(bad_file)
            self.assertEqual(ctx.exception.category, "format")

            wrong_fmt = Path(tmp) / "stereo_44k.wav"
            with wave.open(str(wrong_fmt), "wb") as wf:
                wf.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
                wf.writeframes(b"\x00" * 1600)
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.read_wav_pcm(wrong_fmt)
            self.assertEqual(ctx.exception.category, "format")

            # Silence 16 kHz mono WAV fails header checksum rapidly
            silence = array("h", [0] * (bytesong.HEADER_FRAMES + 800))
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.decode_pcm(silence)
            self.assertEqual(ctx.exception.category, "format")

            # 20%-truncated bytesong WAV fails as truncated
            _, _, pcm = bytesong.encode_pcm(b"truncate me!" * 20, fast=False)
            samples = array("h")
            samples.frombytes(pcm)
            if sys.byteorder != "little":
                samples.byteswap()
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.decode_pcm(samples[: int(len(samples) * 0.8)])
            self.assertEqual(ctx.exception.category, "truncated")

            # Zeroing one mid-payload note triggers CRC32/zlib corruption error
            corrupted = array("h", samples)
            mid = bytesong.HEADER_FRAMES + bytesong.N_MUSICAL * 2
            for i in range(mid, mid + bytesong.N_MUSICAL):
                corrupted[i] = 0
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.decode_pcm(corrupted)
            self.assertEqual(ctx.exception.category, "corrupt")

    def test_performance_and_envelope(self) -> None:
        """CHK-05 / AC-09: click-free note edges |sample| <= 64 and self round-trip <= 5.0s."""
        # Verify every note in both tables starts and ends within |sample| <= 64
        for total, edge in ((bytesong.N_MUSICAL, bytesong.E_MUSICAL), (bytesong.N_FAST, bytesong.E_FAST)):
            for note_bytes in bytesong._note_table(total, edge):
                arr = array("h")
                arr.frombytes(note_bytes)
                if sys.byteorder != "little":
                    arr.byteswap()
                self.assertLessEqual(abs(arr[0]), 64)
                self.assertLessEqual(abs(arr[-1]), 64)

        # Self-encode + self-decode bytesong.py within 5.0s
        src = SOURCE_PATH.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "bytesong.wav"
            t0 = time.perf_counter()
            hdr, _, pcm = bytesong.encode_pcm(src, fast=False)
            bytesong.write_wav_pcm(wav_path, pcm)
            dec_hdr, _, recovered = bytesong.decode_pcm(bytesong.read_wav_pcm(wav_path))
            elapsed = time.perf_counter() - t0
            self.assertEqual(recovered, src)
            self.assertEqual(dec_hdr, hdr)
            self.assertLessEqual(elapsed, 5.0, f"self round-trip took {elapsed:.3f}s > 5.0s")


if __name__ == "__main__":
    unittest.main()
