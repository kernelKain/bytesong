"""R4: 500-case seeded fuzz of decode/inspect/verify against mutated, truncated, and hostile WAV inputs."""

from array import array
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest
import wave
import zlib

import bytesong

try:
    from tests import helpers
except ImportError:
    import helpers


def _wav_bytes(path: Path, pcm: bytes, channels: int = 1, width: int = 2, rate: int = 16_000) -> bytes:
    """Write raw PCM with the given parameters and return the whole .wav file."""
    with wave.open(str(path), "wb") as wav:
        wav.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return path.read_bytes()


class TestFuzz(unittest.TestCase):
    """Every hostile input must exit 0 (exact bytes) or 1 (typed error): never a traceback or partial file."""

    CASES = 500

    def _assert_clean(self, wav: Path, out: Path, expected: bytes, label: str) -> str:
        """Run decode, inspect, and verify; return the outcome category for the census."""
        try:
            code, _, err = helpers.run_cli("d", str(wav), "-o", str(out))
            i_code, _, i_err = helpers.run_cli("i", str(wav))
        except Exception as exc:  # noqa: BLE001 - any escape is the bug this test hunts
            self.fail(f"{label}: unhandled {type(exc).__name__}: {exc}")
        self.assertIn(code, (0, 1), label)
        self.assertIn(i_code, (0, 1), label)
        for e in (err, i_err):
            self.assertNotIn("Traceback", e, label)
            if e:
                self.assertRegex(e, r"^bytesong: error: (io|limit|format|truncated|corrupt|mismatch|locked): ", label)
        if code == 0:
            # A mutation that leaves every Goertzel winner unchanged must still give the exact original bytes.
            self.assertEqual(out.read_bytes(), expected, label)
            out.unlink()
            return "ok"
        self.assertFalse(out.exists(), f"{label}: partial output left on disk")
        return err.split(": ")[2] if err.count(": ") >= 2 else "?"

    def test_500_case_hostile_wav_fuzz(self) -> None:
        """R4 (AC-25): 500 seeded cases across 5 mutation families exit 0/1 with typed errors only."""
        rng = random.Random(2026122128)
        payload = b"fuzz me: " + bytes(range(48))
        census: dict[str, int] = {}
        checked = 0
        with tempfile.TemporaryDirectory() as tmp:
            tmpd = Path(tmp)
            out = tmpd / "out.bin"
            bases = {}
            for name, kw in (("mus", {}), ("fast", {"fast": True}), ("slow", {"slow": True, "mood": "lofi"})):
                _, _, pcm = bytesong.encode_pcm(payload, **kw)
                bases[name] = (pcm, _wav_bytes(tmpd / f"{name}.wav", pcm))

            def run(raw: bytes, label: str) -> None:
                nonlocal checked
                wav = tmpd / "case.wav"
                wav.write_bytes(raw)
                kind = self._assert_clean(wav, out, payload, label)
                census[kind] = census.get(kind, 0) + 1
                checked += 1

            for case in range(self.CASES):
                family, name = case % 5, ("mus", "fast", "slow")[case % 3]
                pcm, wav_raw = bases[name]
                label = f"case {case} family {family} base {name}"
                if family == 0:
                    # Flip 1..8 random bits anywhere in the file (RIFF header, fmt chunk, or PCM).
                    raw = bytearray(wav_raw)
                    for _ in range(rng.randint(1, 8)):
                        raw[rng.randrange(len(raw))] ^= 1 << rng.randrange(8)
                    run(bytes(raw), label)
                elif family == 1:
                    # Overwrite a random run of samples (inside the 32-note header half the time) with noise.
                    samples = array("h", pcm)
                    lo = rng.randrange(bytesong.HEADER_FRAMES if case % 2 else len(samples) - 64)
                    for j in range(lo, min(len(samples), lo + rng.randint(1, 2000))):
                        samples[j] = rng.randint(-32768, 32767)
                    run(_wav_bytes(tmpd / "m.wav", samples.tobytes()), label)
                elif family == 2:
                    # Truncate or extend the PCM by a random amount (including odd byte counts).
                    cut = rng.randint(-len(pcm), 4000)
                    body = pcm[:cut] if cut < 0 else pcm + bytes(rng.randrange(256) for _ in range(cut))
                    run(_wav_bytes(tmpd / "t.wav", body[: len(body) - len(body) % 2]) if cut % 3 else
                        wav_raw[: max(0, len(wav_raw) + cut)], label)
                elif family == 3:
                    # Garbage files and well-formed WAVs with the wrong channel count, width, or rate.
                    pick = rng.randrange(4)
                    if pick == 0:
                        run(bytes(rng.randrange(256) for _ in range(rng.randint(0, 3000))), label)
                    elif pick == 1:
                        run(b"RIFF" + struct.pack("<I", rng.randrange(2**32)) + b"WAVE" + rng.randbytes(64), label)
                    else:
                        params = rng.choice(((2, 2, 16_000), (1, 1, 16_000), (1, 2, 44_100), (1, 4, 16_000)))
                        run(_wav_bytes(tmpd / "p.wav", pcm[: 4 * 2000], *params), label)
                else:
                    # Forged headers with a valid hdr_crc8 but random version, flags, and lengths.
                    vf = rng.randrange(256)
                    olen, plen = (rng.choice((0, 1, 64, 65_536, 65_537, 2**32 - 1)) for _ in range(2))
                    crc = rng.randrange(2**32)
                    crc8 = zlib.crc32(b"BS" + bytes([vf]) + struct.pack(">III", olen, plen, crc)) & 0xFF
                    hdr = struct.pack(bytesong.HEADER_FMT, b"BS", vf, crc8, olen, plen, crc)
                    table = bytesong._note_table(bytesong.N_FAST, bytesong.E_FAST)
                    head = b"".join(table[n] for n in bytesong.bytes_to_nibbles(hdr))
                    tail = rng.randbytes(2 * rng.randint(0, 6000))
                    run(_wav_bytes(tmpd / "h.wav", head + tail), label)

        self.assertEqual(checked, self.CASES)
        # The fuzz must actually reach the deep checks, not just bounce off the RIFF parser.
        for category in ("format", "truncated"):
            self.assertGreater(census.get(category, 0), 0, census)
        self.assertGreater(census.get("corrupt", 0) + census.get("ok", 0), 0, census)
        if "-v" in sys.argv:
            print(f"\nfuzz census: {dict(sorted(census.items()))}")


if __name__ == "__main__":
    unittest.main()
