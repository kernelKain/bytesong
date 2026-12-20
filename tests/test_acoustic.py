"""Acoustic DSP, dual-tempo, +-2 LSB dither, 2-voice bright/lofi, and performance tests."""

from array import array
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import unittest
import wave

import bytesong

try:
    from tests import helpers
except ImportError:
    import helpers


class TestAcoustic(unittest.TestCase):
    """Cases 6–7, AC-08, AC-09, AC-14 (bright 2-voice), AC-15 (lofi 2-voice), CHK-05."""

    def test_06_fast_mode_under_half_frames_auto_decodes(self) -> None:
        """Case 6: 4 KB --fast round-trip (< 50% frames vs --musical, auto-decoded)."""
        data = random.Random(2026).randbytes(4096)
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "f.bin"
            wav_m, wav_f = Path(tmp) / "mus.wav", Path(tmp) / "fast.wav"
            out = Path(tmp) / "f.out"
            inp.write_bytes(data)
            self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav_m))[0], 0)
            self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav_f), "--fast")[0], 0)
            with wave.open(str(wav_m), "rb") as wm, wave.open(str(wav_f), "rb") as wf:
                self.assertLess(wf.getnframes() / wm.getnframes(), 0.50)
            code, stdout, stderr = helpers.run_cli("decode", str(wav_f), "-o", str(out))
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

    def test_17_two_voice_bassline_timbre_and_margin(self) -> None:
        """AC-14 (S-02): 2-voice bright I-V-vi-IV bass, peak <= 24k, ratio >= 10, MARGIN."""
        rng = random.Random(20261220)
        payload = rng.randbytes(48)
        with tempfile.TemporaryDirectory() as tmp:
            for fast in (False, True):
                with self.subTest(fast=fast):
                    hdr, _, pcm = bytesong.encode_pcm(payload, fast=fast)
                    samples = array("h", pcm)
                    if sys.byteorder != "little":
                        samples.byteswap()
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

                    hdr_core = bytesong.N_FAST - 2 * bytesong.E_FAST
                    hdr_seg = samples[bytesong.E_FAST : bytesong.E_FAST + hdr_core]
                    for bass_hz in bytesong.BASS_FREQS:
                        self.assertLess(
                            helpers.goertzel_bin_power(hdr_seg, bass_hz),
                            (200.0 * hdr_core / 2) ** 2,
                        )

                    chord_len, core = (16 if fast else 8), stride - 2 * edge
                    for chord_idx, bass_hz in enumerate(bytesong.BASS_FREQS):
                        seg_start = bytesong.HEADER_FRAMES + (chord_idx * chord_len) * stride + edge
                        # Worst-case 320-sample sidelobe from 675 Hz melody on 450 Hz bass is ~2893.2.
                        self.assertGreater(
                            helpers.goertzel_bin_power(samples[seg_start : seg_start + core], bass_hz),
                            (2500.0 * core / 2) ** 2,
                        )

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

                    code, ins_out, stderr = helpers.run_cli("inspect", str(wav))
                    self.assertEqual((code, stderr), (0, ""))
                    self.assertIn("MARGIN     ", ins_out)
                    helpers.assert_80_cols(self, ins_out)

            for label, data in (("empty", b""), ("ff", b"\xff")):
                inp, wav = Path(tmp) / f"{label}.bin", Path(tmp) / f"{label}.wav"
                inp.write_bytes(data)
                self.assertEqual(helpers.run_cli("encode", str(inp), "-o", str(wav))[0], 0)
                code, ins_out, stderr = helpers.run_cli("inspect", str(wav))
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("MARGIN     ", ins_out)
                helpers.assert_80_cols(self, ins_out)

    def test_18_lofi_mood_exhaustive_acoustics_dither_and_parseval(self) -> None:
        """AC-15 (S-03): Lo-Fi 16x4 notes/chords, +-2 dither, ratio >= 10, Parseval exactness."""
        rng = random.Random(20261221)
        payload = bytes(range(256))
        for fast in (False, True):
            with self.subTest(fast=fast):
                hdr, body_nibbles, pcm = bytesong.encode_pcm(payload, fast=fast, lofi=True, key="lofi")
                samples = array("h", pcm)
                if sys.byteorder != "little":
                    samples.byteswap()
                self.assertLessEqual(max(abs(s) for s in samples), 24_000)

                stride, edge = (
                    (bytesong.N_FAST, bytesong.E_FAST)
                    if fast
                    else (bytesong.N_MUSICAL, bytesong.E_MUSICAL)
                )
                chord_len, core = (16 if fast else 8), stride - 2 * edge
                for chord_idx, bass_hz in enumerate(bytesong.LOFI_BASS):
                    seg_start = bytesong.HEADER_FRAMES + (chord_idx * chord_len) * stride + edge
                    # Worst-case 320-sample sidelobe from 675 Hz melody on 450 Hz bass is ~2893.2.
                    self.assertGreater(
                        helpers.goertzel_bin_power(samples[seg_start : seg_start + core], bass_hz),
                        (2500.0 * core / 2) ** 2,
                    )

                # Apply +-2 LSB dither and verify margin >= 10.0 + Parseval early-exit exactness
                dithered = array(
                    "h", (max(-32768, min(32767, s + rng.randint(-2, 2))) for s in samples)
                )
                body_margin = bytesong._min_margin(
                    dithered,
                    bytesong.HEADER_FRAMES,
                    hdr.payload_len * 2,
                    stride,
                    edge,
                    bytesong.LOFI_COEFFS,
                )
                self.assertGreaterEqual(body_margin, 10.0)
                decoded = bytesong._decode_nibbles(
                    dithered,
                    bytesong.HEADER_FRAMES,
                    hdr.payload_len * 2,
                    stride,
                    edge,
                    bytesong.LOFI_COEFFS,
                )
                self.assertEqual(decoded, body_nibbles)
                _, _, recovered = bytesong.decode_pcm(dithered, key="lofi")
                self.assertEqual(recovered, payload)

    def test_20_noise_tolerance_sweep_up_to_512_lsb(self) -> None:
        """AC-17/AC-19: +-2..+-512 LSB noise sweep across all 4 moods x 2 tempos stays bit-exact."""
        rng = random.Random(2026122101)
        # 20 B covering all 16 distinct nibbles (0x0..0xF) and all 4 bass chords/kick beats.
        payload = bytes(range(0x00, 0x100, 0x11)) + b"SONG"
        for mood in bytesong.MOOD_NAMES:
            for fast in (False, True):
                _, _, pcm = bytesong.encode_pcm(payload, fast=fast, mood=mood)
                base = array("h", pcm)
                if sys.byteorder != "little":
                    base.byteswap()
                for amp in (2, 16, 64, 256, 512):
                    with self.subTest(mood=mood, fast=fast, noise_lsb=amp):
                        noisy = array(
                            "h", (max(-32768, min(32767, s + rng.randint(-amp, amp))) for s in base)
                        )
                        dhdr, _, recovered = bytesong.decode_pcm(noisy)
                        self.assertEqual(dhdr.mood, mood)
                        self.assertEqual(recovered, payload)

    def test_21_exhaustive_784_config_parseval_proof(self) -> None:
        """AC-17/AC-19: prove all 784 4-mood/chord/kick configs clear Parseval & kick bounds."""
        configs = [
            ("header", bytesong.N_FAST, bytesong.E_FAST, 0, "bright", False, 20.0, 20.0),
        ]
        for mood, (_, basses, _, kicks, _) in bytesong.MOODS.items():
            probe_min = 99.0 if mood == "synth" else 20.0
            for label, total, edge, full_min in (
                ("mus", bytesong.N_MUSICAL, bytesong.E_MUSICAL, 69.0),
                ("fast", bytesong.N_FAST, bytesong.E_FAST, probe_min),
            ):
                for bf in basses:
                    for kick in ((False, True) if kicks else (False,)):
                        configs.append((f"{mood}_{label}", total, edge, bf, mood, kick, probe_min, full_min))

        probe_len = bytesong.N_FAST - 2 * bytesong.E_FAST
        checked = 0
        for label, total, edge, bass_freq, mood, kick, probe_min, full_min in configs:
            coeffs = bytesong.MOOD_COEFFS[mood]
            table = bytesong._note_table(total, edge, bass_freq, mood, kick)
            core = total - 2 * edge
            for nibble, note_bytes in enumerate(table):
                arr = array("h", note_bytes)
                if sys.byteorder != "little":
                    arr.byteswap()
                self.assertLessEqual(abs(arr[0]), 64)
                self.assertLessEqual(abs(arr[-1]), 64)
                self.assertLessEqual(max(abs(s) for s in arr), 24_000)

                # Verify 100 Hz rhythmic kick energy presence on kick notes and absence on non-kick notes
                # (in 320-sample --fast windows, half-integer 675 Hz sidelobe at 100 Hz is ~425 vs 2400 kick).
                seg_core = arr[edge : edge + core].tolist()
                kick_power = helpers.goertzel_bin_power(seg_core, 100)
                if kick:
                    self.assertGreater(kick_power, (1800.0 * core / 2) ** 2)
                else:
                    ceil_amp = 10.0 if core == 640 else 500.0
                    self.assertLess(kick_power, (ceil_amp * core / 2) ** 2)

                for win_len, min_ratio in ((probe_len, probe_min), (core, full_min)):
                    seg = arr[edge : edge + win_len].tolist()
                    powers = bytesong.goertzel_powers(seg, 0.0, coeffs)
                    thresh = 0.30 * win_len * sum(x * x for x in seg)
                    winner = max(range(16), key=powers.__getitem__)
                    self.assertEqual(
                        winner, nibble, f"{label} bass={bass_freq} kick={kick} nibble={nibble} win={win_len}"
                    )
                    self.assertGreaterEqual(powers[nibble] / thresh, 1.35)
                    worst_wrong = max(p for i, p in enumerate(powers) if i != nibble)
                    self.assertLessEqual(worst_wrong / thresh, 0.08)
                    self.assertGreaterEqual(powers[nibble] / worst_wrong, min_ratio)
                checked += 1
        self.assertEqual(checked, 784)

    def test_performance_and_envelope(self) -> None:
        """CHK-05 / AC-01 / AC-09 / AC-14 / AC-15: edges <= 64, peak <= 24k, self round-trip <= 5s."""
        for total, edge in ((bytesong.N_MUSICAL, bytesong.E_MUSICAL), (bytesong.N_FAST, bytesong.E_FAST)):
            for lofi, basses in ((False, (0, *bytesong.BASS_FREQS)), (True, bytesong.LOFI_BASS)):
                for bass_freq in basses:
                    for note_bytes in bytesong._note_table(total, edge, bass_freq, lofi):
                        arr = array("h", note_bytes)
                        if sys.byteorder != "little":
                            arr.byteswap()
                        self.assertLessEqual(abs(arr[0]), 64)
                        self.assertLessEqual(abs(arr[-1]), 64)
                        self.assertLessEqual(max(abs(s) for s in arr), 24_000)

        with tempfile.TemporaryDirectory() as tmp:
            wav, rec = Path(tmp) / "bytesong.wav", Path(tmp) / "recovered.py"
            t0 = time.perf_counter()
            self.assertEqual(helpers.run_cli("encode", str(helpers.SOURCE_PATH), "-o", str(wav))[0], 0)
            self.assertEqual(helpers.run_cli("decode", str(wav), "-o", str(rec))[0], 0)
            elapsed = time.perf_counter() - t0
            self.assertEqual(rec.read_bytes(), helpers.SOURCE_PATH.read_bytes())
            self.assertLessEqual(elapsed, 5.0, f"self round-trip took {elapsed:.3f}s > 5.0s")
            proc = subprocess.run([sys.executable, str(rec), "--help"], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_27_slow_mode_noise_sweep_and_musical_dna(self) -> None:
        """AC-22: 4-mood --slow +-512 LSB noise sweep, distinct CRC32 DNA, chord transposition."""
        rng = random.Random(2026122109)
        payload = b"The quick brown fox jumps over 13 lazy dogs! 0123456789"
        for mood in bytesong.MOOD_NAMES:
            hdr, orig_nibs, pcm = bytesong.encode_pcm(payload, mood=mood, slow=True)
            self.assertTrue(hdr.slow)
            base = array("h", pcm)
            if sys.byteorder != "little":
                base.byteswap()
            # Raw decoded body nibbles must reflect chord-following shift (differing from raw nibbles)
            raw_nibs = bytesong._decode_nibbles(
                base, bytesong.HEADER_FRAMES, len(orig_nibs), bytesong.N_SLOW, bytesong.A_SLOW,
                bytesong.MOOD_COEFFS[mood], bytesong.C_SLOW,
            )
            self.assertNotEqual(raw_nibs, orig_nibs)
            for amp in (2, 64, 512):
                with self.subTest(mood=mood, noise_lsb=amp):
                    noisy = array("h", (max(-32768, min(32767, s + rng.randint(-amp, amp))) for s in base))
                    dhdr, _, rec = bytesong.decode_pcm(noisy)
                    self.assertEqual(dhdr, hdr)
                    self.assertEqual(rec, payload)

        # Distinct messages select distinct (prog, groove) Musical DNAs from orig_crc32
        dnas = {
            (bytesong.pack_frame(m, slow=True)[0].crc32 & 3, (bytesong.pack_frame(m, slow=True)[0].crc32 >> 2) & 3)
            for m in (
                b"Bright chimes sparkle in dawn light.",
                b"Rain on the rooftop glass, warm lo-fi tea [2026]",
                b"PLAYER 1 READY! Defeat the 8-bit pixel boss!",
                b"Neon highway glows under violet skies!",
            )
        }
        self.assertEqual(len(dnas), 4)

    def test_28_slow_drums_zero_crosstalk_and_parseval_proof(self) -> None:
        """AC-22: attack-window K/S/H drums have 0 core diff and clear Parseval bounds across all moods."""
        dyads = sorted({(b[0] * 50, b[1] * 50) for prog in bytesong.PROGS for b in prog})
        for mood in bytesong.MOOD_NAMES:
            coeffs = bytesong.MOOD_COEFFS[mood]
            # Verify K/S/H drum energy in 0..399 and exact 0 sample diff in 400..2399
            base_s = array("h", bytesong._note_table(bytesong.N_SLOW, bytesong.A_SLOW, dyads[0], mood, ".")[0])
            if sys.byteorder != "little":
                base_s.byteswap()
            for kind, min_peak in (("K", 6500), ("S", 3800), ("H", 1500)):
                arr = array("h", bytesong._note_table(bytesong.N_SLOW, bytesong.A_SLOW, dyads[0], mood, kind)[0])
                if sys.byteorder != "little":
                    arr.byteswap()
                self.assertGreaterEqual(max(abs(arr[i] - base_s[i]) for i in range(bytesong.A_SLOW)), min_peak)
                self.assertEqual(max(abs(arr[i] - base_s[i]) for i in range(bytesong.A_SLOW, bytesong.N_SLOW)), 0)

            probe_min = 99.0 if mood == "synth" else 20.0
            for dyad in dyads:
                for kind in (".", "K", "S", "H"):
                    tbl = bytesong._note_table(bytesong.N_SLOW, bytesong.A_SLOW, dyad, mood, kind)
                    for nib, nb in enumerate(tbl):
                        arr = array("h", nb)
                        if sys.byteorder != "little":
                            arr.byteswap()
                        self.assertLessEqual(abs(arr[0]), 64)
                        self.assertLessEqual(abs(arr[-1]), 64)
                        self.assertLessEqual(max(abs(x) for x in arr), 24_000)
                        for wlen, min_ratio in ((320, probe_min), (bytesong.C_SLOW, 69.0)):
                            seg = arr[bytesong.A_SLOW : bytesong.A_SLOW + wlen].tolist()
                            pw = bytesong.goertzel_powers(seg, 0.0, coeffs)
                            th = 0.30 * wlen * sum(x * x for x in seg)
                            self.assertEqual(max(range(16), key=pw.__getitem__), nib)
                            self.assertGreaterEqual(pw[nib] / th, 1.35)
                            worst = max(p for j, p in enumerate(pw) if j != nib)
                            self.assertLessEqual(worst / th, 0.08)
                            self.assertGreaterEqual(pw[nib] / worst, min_ratio)
