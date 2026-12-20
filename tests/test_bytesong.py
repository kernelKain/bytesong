"""Unit tests for bytesong binary framing, safety guards, and Sprint budget."""

import ast
import io
import math
from pathlib import Path
import random
import struct
import sys
import tokenize
import unittest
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


if __name__ == "__main__":
    unittest.main()
