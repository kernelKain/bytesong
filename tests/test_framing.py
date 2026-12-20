"""Binary framing, auto raw-vs-zlib selection, passphrase lock, and zip-bomb tests."""

from pathlib import Path
import random
import struct
import tempfile
import unittest
import zlib

import bytesong

try:
    from tests import helpers
except ImportError:
    import helpers


class TestFraming(unittest.TestCase):
    """Cases 1–5, header mutations, zip-bomb bounds, and AC-15 lock/flag framing."""

    def test_01_empty_file_roundtrip(self) -> None:
        """Case 1: 0 B empty file round-trip (32 header notes -> 0 B)."""
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "empty.bin", Path(tmp) / "empty.wav", Path(tmp) / "rec.bin"
            inp.write_bytes(b"")
            code, stdout, stderr = helpers.run_cli("encode", str(inp), "-o", str(wav))
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("32 notes", stdout)
            self.assertIn("(empty)", stdout)
            helpers.assert_80_cols(self, stdout)
            code, _, stderr = helpers.run_cli("decode", str(wav), "-o", str(out))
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
                    self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav))[0], 0)
                    self.assertEqual(helpers.run_cli("decode", str(wav), "-o", str(out))[0], 0)
                    self.assertEqual(out.read_bytes(), payload)

    def test_03_full_256_byte_ramp(self) -> None:
        """Case 3: Full 256-byte ramp (bytes(range(256)))."""
        data = bytes(range(256))
        self.assertEqual(bytesong.bytes_to_nibbles(b"BS"), [4, 2, 5, 3])
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "ramp.bin", Path(tmp) / "ramp.wav", Path(tmp) / "ramp.out"
            inp.write_bytes(data)
            self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav))[0], 0)
            self.assertEqual(helpers.run_cli("decode", str(wav), "-o", str(out))[0], 0)
            self.assertEqual(out.read_bytes(), data)

    def test_04_compressible_2kb_text_uses_zlib(self) -> None:
        """Case 4: 2 KB compressible UTF-8 text (zlib selected, payload_len < 2048)."""
        text = ("bytesong pentatonic melody — UTF-8 text!\n" * 60).encode("utf-8")[:2048]
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "t.txt", Path(tmp) / "t.wav", Path(tmp) / "t.out"
            inp.write_bytes(text)
            self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav))[0], 0)
            code, ins_out, _ = helpers.run_cli("inspect", str(wav))
            self.assertEqual(code, 0)
            self.assertIn("zlib (orig 2048 B", ins_out)
            hdr, _, _ = bytesong.decode_pcm(bytesong.read_wav_pcm(wav), inspect_only=True)
            self.assertTrue(hdr.compressed)
            self.assertLess(hdr.payload_len, 2048)
            self.assertEqual(helpers.run_cli("decode", str(wav), "-o", str(out))[0], 0)
            self.assertEqual(out.read_bytes(), text)

    def test_05_incompressible_4kb_binary_stays_raw(self) -> None:
        """Case 5: 4 KB seeded incompressible binary (raw selected, payload_len == 4096)."""
        data = random.Random(42).randbytes(4096)
        with tempfile.TemporaryDirectory() as tmp:
            inp, wav, out = Path(tmp) / "r.bin", Path(tmp) / "r.wav", Path(tmp) / "r.out"
            inp.write_bytes(data)
            self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav))[0], 0)
            code, ins_out, _ = helpers.run_cli("inspect", str(wav))
            self.assertEqual(code, 0)
            self.assertIn("raw (orig 4096 B, payload 4096 B)", ins_out)
            self.assertEqual(helpers.run_cli("decode", str(wav), "-o", str(out))[0], 0)
            self.assertEqual(out.read_bytes(), data)

    def test_header_mutations_and_zlib_bomb_rejected(self) -> None:
        """Case 14/16 (AC-07): bad magic, bad version, bad crc8, invalid lengths, 2 MB zlib bomb."""
        _, valid_hdr, _ = bytesong.pack_frame(b"header check")
        for mutated in (
            b"XX" + valid_hdr[2:],
            valid_hdr[:2] + bytes([0x20]) + valid_hdr[3:],
            valid_hdr[:3] + bytes([valid_hdr[3] ^ 0xFF]) + valid_hdr[4:],
        ):
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.unpack_header(mutated)
            self.assertEqual(ctx.exception.category, "format")

        # Locked header with payload_len < SALT_SIZE (8) must be rejected
        vflags = (bytesong.VERSION << 4) | bytesong.FLAG_LOCKED
        crc8 = zlib.crc32(b"BS" + bytes([vflags]) + struct.pack(">III", 10, 4, 0)) & 0xFF
        bad_locked = struct.pack(bytesong.HEADER_FMT, b"BS", vflags, crc8, 10, 4, 0)
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_header(bad_locked)
        self.assertEqual(ctx.exception.category, "format")

        # Crafted 2 MB zero-byte zlib bomb claiming orig_len == 4096 (bounded at orig_len + 1)
        bomb = zlib.compress(b"\x00" * (2 * 1024 * 1024), level=9)
        fake_orig = max(len(bomb), 4096)
        fake_crc = zlib.crc32(b"\x00" * fake_orig) & 0xFFFFFFFF
        vflags_z = (bytesong.VERSION << 4) | bytesong.FLAG_ZLIB
        crc8_z = zlib.crc32(b"BS" + bytes([vflags_z]) + struct.pack(">III", fake_orig, len(bomb), fake_crc)) & 0xFF
        bomb_hdr = bytesong.unpack_header(
            struct.pack(bytesong.HEADER_FMT, b"BS", vflags_z, crc8_z, fake_orig, len(bomb), fake_crc)
        )
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(bomb_hdr, bomb)
        self.assertEqual(ctx.exception.category, "corrupt")

    def test_passphrase_lock_and_lofi_header_flags(self) -> None:
        """AC-15 framing: FLAG_LOFI/FLAG_LOCKED bits, 8-B random salt, missing/wrong/right key."""
        msg = b"Meet at the rooftop at 9pm!"
        hdr1, hdr_bytes1, pay1 = bytesong.pack_frame(msg, fast=True, lofi=True, key="rooftop")
        _, _, pay2 = bytesong.pack_frame(msg, fast=True, lofi=True, key="rooftop")

        # Random 8-byte salt makes identical messages + keys produce distinct payloads
        self.assertNotEqual(pay1[:8], pay2[:8])
        self.assertNotEqual(pay1, pay2)

        unpacked = bytesong.unpack_header(hdr_bytes1)
        self.assertEqual(unpacked, hdr1)
        self.assertTrue((unpacked.fast, unpacked.lofi, unpacked.locked) == (True, True, True))
        self.assertEqual(unpacked.payload_len, len(msg) + bytesong.SALT_SIZE)

        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(unpacked, pay1, key=None)
        self.assertEqual(ctx.exception.category, "locked")

        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_payload(unpacked, pay1, key="wrong")
        self.assertEqual(ctx.exception.category, "corrupt")

        self.assertEqual(bytesong.unpack_payload(unpacked, pay1, key="rooftop"), msg)

    def test_v2_mood_header_encoding_and_v1_compat(self) -> None:
        """AC-19 framing: v1 encodes bright/lofi, v2 encodes 8bit/synth, ver 3 rejected."""
        for mood, exp_ver, exp_mbit in (
            ("bright", 1, 0),
            ("lofi", 1, 1),
            ("8bit", 2, 0),
            ("synth", 2, 1),
        ):
            with self.subTest(mood=mood):
                hdr, hdr_bytes, pay = bytesong.pack_frame(b"mood framing test", mood=mood)
                self.assertEqual(hdr_bytes[2] >> 4, exp_ver)
                self.assertEqual(bool(hdr_bytes[2] & bytesong.FLAG_LOFI), bool(exp_mbit))
                unpacked = bytesong.unpack_header(hdr_bytes)
                self.assertEqual(unpacked, hdr)
                self.assertEqual(unpacked.mood, mood)
                self.assertEqual(unpacked.lofi, mood == "lofi")
                self.assertEqual(bytesong.unpack_payload(unpacked, pay), b"mood framing test")

        # Unsupported version 5 with valid recomputed hdr_crc8 must still fail with error: format
        vflags_v5 = 5 << 4
        crc8_v5 = zlib.crc32(b"BS" + bytes([vflags_v5]) + struct.pack(">III", 0, 0, 0)) & 0xFF
        bad_v5 = struct.pack(bytesong.HEADER_FMT, b"BS", vflags_v5, crc8_v5, 0, 0, 0)
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_header(bad_v5)
        self.assertEqual(ctx.exception.category, "format")

        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.pack_frame(b"bad mood", mood="unknown")
        self.assertEqual(ctx.exception.category, "format")

    def test_v3_v4_slow_header_and_mutual_exclusion(self) -> None:
        """AC-22 framing: v3/v4 encode --slow across all 4 moods; slow+fast is rejected."""
        for mood, exp_ver, exp_mbit in (
            ("bright", 3, 0),
            ("lofi", 3, 1),
            ("8bit", 4, 0),
            ("synth", 4, 1),
        ):
            with self.subTest(mood=mood):
                hdr, hdr_bytes, pay = bytesong.pack_frame(b"slow groove framing", mood=mood, slow=True, key="groove")
                self.assertEqual(hdr_bytes[2] >> 4, exp_ver)
                self.assertEqual(bool(hdr_bytes[2] & bytesong.FLAG_LOFI), bool(exp_mbit))
                unpacked = bytesong.unpack_header(hdr_bytes)
                self.assertEqual(unpacked, hdr)
                self.assertTrue(unpacked.slow)
                self.assertFalse(unpacked.fast)
                self.assertEqual(unpacked.mood, mood)
                self.assertEqual(bytesong.unpack_payload(unpacked, pay, key="groove"), b"slow groove framing")

        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.pack_frame(b"conflict", fast=True, slow=True)
        self.assertEqual(ctx.exception.category, "format")

        # Crafted v3 header with FLAG_FAST set must be rejected by unpack_header
        vf_bad = (3 << 4) | bytesong.FLAG_FAST
        crc8 = zlib.crc32(b"BS" + bytes([vf_bad]) + struct.pack(">III", 0, 0, 0)) & 0xFF
        raw_bad = struct.pack(bytesong.HEADER_FMT, b"BS", vf_bad, crc8, 0, 0, 0)
        with self.assertRaises(bytesong.CodecError) as ctx:
            bytesong.unpack_header(raw_bad)
        self.assertEqual(ctx.exception.category, "format")
