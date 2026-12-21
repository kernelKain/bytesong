"""CLI ergonomics, musical secret postcards, and adversarial input tests."""

from array import array
import contextlib
import io
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import wave

import bytesong

try:
    from tests import helpers
except ImportError:
    import helpers


class TestCLIAdversarial(unittest.TestCase):
    """Cases 8–16 (verify, inspect, IO/limit/format/truncated/corrupt) + AC-15 CLI."""

    def test_08_verify_ok_and_one_bit_mismatch(self) -> None:
        """Case 8 (AC-04): verify pass (exit 0) and 1-bit altered original (exit 1)."""
        with tempfile.TemporaryDirectory() as tmp:
            orig, alt, wav = Path(tmp) / "a.bin", Path(tmp) / "b.bin", Path(tmp) / "a.wav"
            orig.write_bytes(b"verify bit-exact acoustic codec!")
            alt.write_bytes(b"verify bit-exact acoustic codec ")
            self.assertEqual(helpers.run_cli("encode", str(orig), "-o", str(wav))[0], 0)

            code, stdout, stderr = helpers.run_cli("verify", str(orig), str(wav))
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("STATUS     OK (verified)", stdout)
            self.assertIn("SHA256     ", stdout)
            helpers.assert_80_cols(self, stdout)

            code, stdout, stderr = helpers.run_cli("verify", str(alt), str(wav))
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("bytesong: error: mismatch:", stderr)
            self.assertNotIn("Traceback", stderr)

            # Verify --key works on locked WAVs
            locked_wav = Path(tmp) / "locked.wav"
            self.assertEqual(
                helpers.run_cli("encode", str(orig), "-o", str(locked_wav), "--key", "pw")[0], 0
            )
            self.assertEqual(helpers.run_cli("verify", str(orig), str(locked_wav))[0], 1)
            self.assertEqual(
                helpers.run_cli("verify", str(orig), str(locked_wav), "--key", "pw")[0], 0
            )

    def test_09_inspect_piped_ascii_roll_and_long_path_ellipsis(self) -> None:
        """Case 9 (AC-05, AC-13): inspect metadata, ASCII roll when piped, >90-char path <= 80 cols."""
        with tempfile.TemporaryDirectory() as tmp:
            deep = Path(tmp) / ("long_segment_" * 5)
            deep.mkdir()
            inp = deep / "very_long_input_filename_exceeding_ninety_characters_total.txt"
            wav = deep / "very_long_output_melody_filename_exceeding_ninety_characters.wav"
            self.assertGreater(len(str(wav)), 90)
            inp.write_bytes(b"pentatonic roll preview data 0123456789")
            code, enc_out, _ = helpers.run_cli("encode", str(inp), "-o", str(wav))
            self.assertEqual(code, 0)
            helpers.assert_80_cols(self, enc_out)

            before_mtime = wav.stat().st_mtime_ns
            code, ins_out, stderr = helpers.run_cli("inspect", str(wav))
            self.assertEqual((code, stderr), (0, ""))
            self.assertEqual(wav.stat().st_mtime_ns, before_mtime)
            self.assertIn("...", ins_out)
            for label in ("MODE", "ENCODING", "NOTES", "DURATION", "MARGIN", "CRC32", "DNA", "ROLL"):
                self.assertIn(label, ins_out)
            helpers.assert_80_cols(self, ins_out)
            roll_line = [ln for ln in ins_out.splitlines() if ln.startswith("ROLL")][0]
            self.assertTrue(set(roll_line[11:]) <= set("._-=+*#%"))

    def test_10_missing_input_and_directory_path(self) -> None:
        """Case 10: missing file or directory path exits 1 with error: io, no traceback."""
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.bin"
            out = Path(tmp) / "out.wav"
            for bad in (missing, Path(tmp)):
                with self.subTest(path=str(bad)):
                    code, _, stderr = helpers.run_cli("encode", str(bad), "-o", str(out))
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
            code, _, stderr = helpers.run_cli("encode", str(big), "-o", str(wav))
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
            code, _, stderr = helpers.run_cli("decode", str(junk), "-o", str(out))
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
            code, _, stderr = helpers.run_cli("decode", str(bad), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)
            self.assertFalse(out.exists())

    def test_14_silence_wav_rejected_fast(self) -> None:
        """Case 14 (AC-07): silent 16 kHz mono WAV fails fast (< 50 ms) with error: format."""
        with tempfile.TemporaryDirectory() as tmp:
            silent_wav, out = Path(tmp) / "silence.wav", Path(tmp) / "out.bin"
            bytesong.write_wav_pcm(silent_wav, b"\x00\x00" * (bytesong.HEADER_FRAMES + 800))
            samples = bytesong.read_wav_pcm(silent_wav)
            t0 = time.perf_counter()
            with self.assertRaises(bytesong.CodecError) as ctx:
                bytesong.decode_pcm(samples)
            self.assertLess(time.perf_counter() - t0, 0.05)
            self.assertEqual(ctx.exception.category, "format")

            code, _, stderr = helpers.run_cli("decode", str(silent_wav), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)
            self.assertFalse(out.exists())

    def test_15_truncated_wav_leaves_no_partial_output(self) -> None:
        """Case 15 (AC-07): 20%-truncated bytesong.wav exits 1 with error: truncated."""
        with tempfile.TemporaryDirectory() as tmp:
            _, _, pcm = bytesong.encode_pcm(b"truncate this melody!" * 15, fast=False)
            trunc_wav, out = Path(tmp) / "trunc.wav", Path(tmp) / "out.bin"
            nframes = (len(pcm) // 2) * 4 // 5
            bytesong.write_wav_pcm(trunc_wav, pcm[: nframes * 2])
            code, _, stderr = helpers.run_cli("decode", str(trunc_wav), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: truncated:", stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertFalse(out.exists())

    def test_16_zeroed_note_crc32_rejected(self) -> None:
        """Case 16 (AC-07): mid-payload zeroed note fails CRC32 with error: corrupt."""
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
            code, _, stderr = helpers.run_cli("decode", str(corrupt_wav), "-o", str(out))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: corrupt:", stderr)
            self.assertFalse(out.exists())

    def test_19_musical_secret_postcards_cli(self) -> None:
        """AC-15 CLI: -t inline encode, --mood lofi, --key lock, stdout decode, error paths."""
        msg = "Meet at the rooftop at 9pm!"
        with tempfile.TemporaryDirectory() as tmp:
            card = Path(tmp) / "secret.wav"
            code, enc_out, stderr = helpers.run_cli(
                "encode", "-t", msg, "--mood", "lofi", "--key", "rooftop", "-o", str(card)
            )
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("<text> (27 B)", enc_out)
            self.assertIn("lofi, locked", enc_out)
            helpers.assert_80_cols(self, enc_out)

            code, ins_out, stderr = helpers.run_cli("inspect", str(card))
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("lofi, locked", ins_out)
            self.assertIn("MARGIN     ", ins_out)
            helpers.assert_80_cols(self, ins_out)

            # Missing key -> error: locked
            code, stdout, stderr = helpers.run_cli("decode", str(card))
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("bytesong: error: locked:", stderr)

            # Wrong key -> error: corrupt
            code, stdout, stderr = helpers.run_cli("decode", str(card), "--key", "wrong")
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("bytesong: error: corrupt:", stderr)

            # Right key without -o -> exact message on stdout
            code, stdout, stderr = helpers.run_cli("decode", str(card), "--key", "rooftop")
            self.assertEqual((code, stderr), (0, ""))
            self.assertEqual(stdout, f"{msg}\n")

            # Binary non-UTF-8 WAV decoded without -o -> actionable format error
            bin_in, bin_wav = Path(tmp) / "raw.bin", Path(tmp) / "raw.wav"
            bin_in.write_bytes(b"\xff\xfe\xfd\x80")
            self.assertEqual(helpers.run_cli("encode", str(bin_in), "-o", str(bin_wav))[0], 0)
            code, stdout, stderr = helpers.run_cli("decode", str(bin_wav))
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("bytesong: error: format:", stderr)
            self.assertIn("-o", stderr)

            # Mutual exclusion: neither input nor -t, or both input and -t
            code, _, stderr = helpers.run_cli("encode", "-o", str(card))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)
            code, _, stderr = helpers.run_cli("encode", str(bin_in), "-t", "hi", "-o", str(card))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)

    def test_22_stdin_pipe_encode_and_oversized_limit(self) -> None:
        """AC-18 (S-06): `encode -` reads binary/empty stdin, shows <stdin>, rejects >64 KB."""
        payload = b"UNIX pipe into pentatonic notes!\n" + bytes(range(256))
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "pipe.wav"
            rec = Path(tmp) / "pipe.out"
            proc = subprocess.run(
                [sys.executable, str(helpers.SOURCE_PATH), "encode", "-", "-o", str(wav)],
                input=payload,
                capture_output=True,
            )
            self.assertEqual((proc.returncode, proc.stderr), (0, b""))
            stdout = proc.stdout.decode("utf-8")
            self.assertIn(f"<stdin> ({len(payload)} B)", stdout)
            helpers.assert_80_cols(self, stdout)

            code, _, stderr = helpers.run_cli("decode", str(wav), "-o", str(rec))
            self.assertEqual((code, stderr), (0, ""))
            self.assertEqual(rec.read_bytes(), payload)

            # Empty 0 B stdin
            empty_wav, empty_out = Path(tmp) / "empty_in.wav", Path(tmp) / "empty_out.bin"
            proc_empty = subprocess.run(
                [sys.executable, str(helpers.SOURCE_PATH), "encode", "-", "-o", str(empty_wav)],
                input=b"",
                capture_output=True,
            )
            self.assertEqual((proc_empty.returncode, proc_empty.stderr), (0, b""))
            self.assertIn("<stdin> (0 B)", proc_empty.stdout.decode("utf-8"))
            self.assertEqual(helpers.run_cli("decode", str(empty_wav), "-o", str(empty_out))[0], 0)
            self.assertEqual(empty_out.read_bytes(), b"")

            # Oversized 65,537 B stdin -> error: limit, no .wav written
            big_wav = Path(tmp) / "big_stdin.wav"
            proc_big = subprocess.run(
                [sys.executable, str(helpers.SOURCE_PATH), "encode", "-", "-o", str(big_wav)],
                input=b"Z" * (bytesong.MAX_INPUT_BYTES + 1),
                capture_output=True,
            )
            self.assertEqual(proc_big.returncode, 1)
            self.assertIn(b"bytesong: error: limit:", proc_big.stderr)
            self.assertNotIn(b"Traceback", proc_big.stderr)
            self.assertFalse(big_wav.exists())

            # Mutual exclusion with -t
            code, _, stderr = helpers.run_cli("encode", "-", "-t", "both", "-o", str(big_wav))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", stderr)

    def test_23_silent_passphrase_prompt_getpass(self) -> None:
        """AC-18 (S-06): `--key -` uses getpass on encode/verify/decode and rejects empty key."""
        with tempfile.TemporaryDirectory() as tmp:
            src, wav = Path(tmp) / "msg.txt", Path(tmp) / "locked.wav"
            src.write_text("silent rooftop rendezvous", encoding="utf-8")

            with mock.patch("getpass.getpass", return_value="rooftop-pw") as m_getpass:
                code, enc_out, stderr = helpers.run_cli(
                    "encode", str(src), "--mood", "lofi", "--key", "-", "-o", str(wav)
                )
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("lofi, locked", enc_out)
                self.assertEqual(m_getpass.call_count, 1)

                code, ver_out, stderr = helpers.run_cli("verify", str(src), str(wav), "--key", "-")
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("STATUS     OK (verified)", ver_out)

                code, dec_out, stderr = helpers.run_cli("decode", str(wav), "--key", "-")
                self.assertEqual((code, stderr), (0, ""))
                self.assertEqual(dec_out, "silent rooftop rendezvous\n")
                self.assertEqual(m_getpass.call_count, 3)

            # Empty passphrase via prompt or direct flag rejected with error: locked
            empty_wav = Path(tmp) / "empty_pw.wav"
            with mock.patch("getpass.getpass", return_value=""):
                code, _, stderr = helpers.run_cli("encode", "-t", "hi", "--key", "-", "-o", str(empty_wav))
                self.assertEqual(code, 1)
                self.assertIn("bytesong: error: locked:", stderr)
                self.assertFalse(empty_wav.exists())

            code, _, stderr = helpers.run_cli("encode", "-t", "hi", "--key", "", "-o", str(empty_wav))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: locked:", stderr)
            self.assertFalse(empty_wav.exists())

            # EOFError from non-interactive prompt -> clean error: io, zero traceback
            with mock.patch("getpass.getpass", side_effect=EOFError("no tty")):
                code, _, stderr = helpers.run_cli("encode", "-t", "hi", "--key", "-", "-o", str(empty_wav))
                self.assertEqual(code, 1)
                self.assertIn("bytesong: error: io:", stderr)
                self.assertNotIn("Traceback", stderr)
                self.assertFalse(empty_wav.exists())

    def test_24_real_subprocess_exit_codes_and_committed_examples(self) -> None:
        """AC-17 (S-05): real OS subprocess exit 0/1/2 and committed examples/*.wav verification."""
        # Exit 0 (--help), exit 2 (argparse usage error), exit 1 (CodecError io)
        p_help = subprocess.run(
            [sys.executable, str(helpers.SOURCE_PATH), "--help"], capture_output=True, text=True
        )
        self.assertEqual(p_help.returncode, 0)
        self.assertIn("encode", p_help.stdout)

        p_usage = subprocess.run(
            [sys.executable, str(helpers.SOURCE_PATH), "not-a-subcommand"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_usage.returncode, 2)

        p_err = subprocess.run(
            [sys.executable, str(helpers.SOURCE_PATH), "decode", "/nonexistent/bytesong_missing.wav"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_err.returncode, 1)
        self.assertIn("bytesong: error: io:", p_err.stderr)
        self.assertNotIn("Traceback", p_err.stderr)

        # Verify committed examples/*.wav
        ex_dir = helpers.ROOT / "examples"
        hello_txt = ex_dir / "hello.txt"
        for wav_name in ("hello_musical.wav", "hello_fast.wav"):
            with self.subTest(example=wav_name):
                code, stdout, stderr = helpers.run_cli("verify", str(hello_txt), str(ex_dir / wav_name))
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("STATUS     OK (verified)", stdout)
                helpers.assert_80_cols(self, stdout)

        secret_wav = ex_dir / "secret_lofi.wav"
        code, stdout, stderr = helpers.run_cli("inspect", str(secret_wav))
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("lofi, locked", stdout)
        self.assertIn("MARGIN     ", stdout)
        helpers.assert_80_cols(self, stdout)

        code, _, stderr = helpers.run_cli("decode", str(secret_wav))
        self.assertEqual(code, 1)
        self.assertIn("bytesong: error: locked:", stderr)

        code, stdout, stderr = helpers.run_cli("decode", str(secret_wav), "--key", "rooftop")
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(stdout, "Meet at the rooftop at 9pm!\n")

        # Verify v1.5 & v1.6 committed examples + AC-21 no-args exit 2
        for wav_name, mood, tempo, expected_msg in (
            ("arcade_8bit.wav", "8bit", "musical", "PLAYER 1 READY: insert coin at midnight!\n"),
            ("dream_synth.wav", "synth", "musical", "Midnight skyline, 50 Hz synth grid locked.\n"),
            ("musicbox_bright.wav", "bright", "slow", "Bright chimes sparkle in dawn light.\n"),
            ("chill_lofi_rain.wav", "lofi", "slow", "Rain on the rooftop glass, warm lo-fi tea [2026]\n"),
            ("arcade_boss_8bit.wav", "8bit", "slow", "PLAYER 1 READY! Defeat the 8-bit pixel boss!\n"),
            ("midnight_synthwave.wav", "synth", "slow", "Neon highway glows under violet skies!\n"),
        ):
            with self.subTest(example=wav_name):
                wav_path = ex_dir / wav_name
                code, ins_out, stderr = helpers.run_cli("inspect", str(wav_path))
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn(f"{tempo} (", ins_out)
                self.assertIn(f", {mood}, open", ins_out)
                self.assertIn("MARGIN     ", ins_out)
                helpers.assert_80_cols(self, ins_out)
                code, dec_out, stderr = helpers.run_cli("decode", str(wav_path))
                self.assertEqual((code, stderr), (0, ""))
                self.assertEqual(dec_out, expected_msg)

        p_noargs = subprocess.run(
            [sys.executable, str(helpers.SOURCE_PATH)], capture_output=True, text=True
        )
        self.assertEqual(p_noargs.returncode, 2)
        self.assertIn("usage: bytesong", p_noargs.stderr)

    def test_25_ansi_cards_and_no_color_suppression(self) -> None:
        """AC-20 (S-08): UTF-8 TTY renders <=80-col 24-bit ANSI mood cards; NO_COLOR/pipes strip ANSI."""
        ansi_re = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

        class FakeTTY(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return True

        with tempfile.TemporaryDirectory() as tmp:
            for mood, (_, _, rgb, _) in bytesong.MOODS.items():
                wav = Path(tmp) / f"{mood}.wav"
                tty_out = FakeTTY()
                with mock.patch.dict(os.environ, {}, clear=False), contextlib.redirect_stdout(tty_out):
                    os.environ.pop("NO_COLOR", None)
                    code = bytesong.main(["encode", "-t", f"card {mood}", "--mood", mood, "-o", str(wav)])
                self.assertEqual(code, 0)
                rendered = tty_out.getvalue()
                self.assertIn(f"\x1b[38;2;{rgb}m", rendered)
                self.assertIn(f"╭─ bytesong · encode · {mood}", rendered)
                for line in rendered.splitlines():
                    self.assertLessEqual(len(ansi_re.sub("", line)), 80)

            wav = Path(tmp) / "synth.wav"
            for flags, env_patch in (([], {"NO_COLOR": "1"}),):
                tty_plain = FakeTTY()
                with mock.patch.dict(os.environ, env_patch), contextlib.redirect_stdout(tty_plain):
                    code = bytesong.main(["inspect", str(wav), *flags])
                self.assertEqual(code, 0)
                self.assertIsNone(ansi_re.search(tty_plain.getvalue()))
                helpers.assert_80_cols(self, tty_plain.getvalue())

    def test_26_play_beat_visualizer_and_encode_play(self) -> None:
        """AC-20 (S-08): play & encode --play handle non-TTY, absent player, OS player + Ctrl+C, --no-audio."""
        ansi_re = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

        class FakeTTY(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return True

        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "beat.wav"
            # Non-TTY encode --play -> zero ANSI, <= 80 cols, ASCII beat deck snapshot
            code, out, err = helpers.run_cli(
                "encode", "-t", "Live Beat!", "--mood", "synth", "-o", str(wav), "--play"
            )
            self.assertEqual((code, err), (0, ""))
            self.assertIsNone(ansi_re.search(out))
            self.assertIn("bytesong play | synth (slow) |", out)
            self.assertIn("SPEC  ", out)
            self.assertIn("PROG  [", out)
            helpers.assert_80_cols(self, out)

            # Mocked TTY play with absent OS player -> graceful [silent] fallback + cursor hide/restore
            tty_silent = FakeTTY()
            ticks = iter([0.0, 0.0, 0.5, 1.0, 10.0])
            with mock.patch.dict(os.environ, {}, clear=False), \
                 mock.patch("shutil.which", return_value=None), \
                 mock.patch("time.monotonic", side_effect=lambda: next(ticks)), \
                 mock.patch("time.sleep", return_value=None), \
                 contextlib.redirect_stdout(tty_silent):
                os.environ.pop("NO_COLOR", None)
                code = bytesong.main(["play", str(wav)])
            self.assertEqual(code, 0)
            ptxt = tty_silent.getvalue()
            self.assertIn("\x1b[?25l", ptxt)
            self.assertIn("\x1b[?25h", ptxt)
            self.assertIn("\x1b[7A", ptxt)
            self.assertIn("[silent]", ptxt)
            for line in ptxt.splitlines():
                self.assertLessEqual(len(ansi_re.sub("", line)), 80)

            # Mocked TTY play with spawned player + KeyboardInterrupt -> terminates player & restores cursor
            fake_proc = mock.Mock()
            fake_proc.poll.return_value = None
            tty_audio = FakeTTY()
            with mock.patch.dict(os.environ, {}, clear=False), \
                 mock.patch("shutil.which", side_effect=lambda c: "/usr/bin/aplay" if c == "aplay" else None), \
                 mock.patch("subprocess.Popen", return_value=fake_proc) as m_popen, \
                 mock.patch("time.monotonic", return_value=0.0), \
                 mock.patch("time.sleep", side_effect=KeyboardInterrupt), \
                 contextlib.redirect_stdout(tty_audio):
                os.environ.pop("NO_COLOR", None)
                code = bytesong.main(["play", str(wav)])
            self.assertEqual(code, 0)
            self.assertEqual(m_popen.call_count, 1)
            self.assertIn("[audio]", tty_audio.getvalue())
            self.assertIn("\x1b[?25h", tty_audio.getvalue())
            fake_proc.terminate.assert_called_once()

            # --no-audio skips subprocess spawn even when OS player exists
            tty_na = FakeTTY()
            ticks2 = iter([0.0, 10.0])
            with mock.patch("shutil.which", return_value="/usr/bin/aplay"), \
                 mock.patch("subprocess.Popen") as m_popen2, \
                 mock.patch("time.monotonic", side_effect=lambda: next(ticks2)), \
                 contextlib.redirect_stdout(tty_na):
                code = bytesong.main(["play", str(wav), "--no-audio"])
            self.assertEqual(code, 0)
            m_popen2.assert_not_called()

            # Corrupt WAV passed to play exits 1 with typed error and zero traceback
            bad = Path(tmp) / "bad.wav"
            bad.write_bytes(b"not a wav")
            code, _, err = helpers.run_cli("play", str(bad))
            self.assertEqual(code, 1)
            self.assertIn("bytesong: error: format:", err)
            self.assertNotIn("Traceback", err)

    def test_29_short_aliases_optional_output_demo_jukebox_and_drum_pads(self) -> None:
        """AC-23 (S-11): e/d/v/i/p aliases, optional -o defaults, demo jukebox, gradient EQ & drum pads."""
        ansi_re = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

        class FakeTTY(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return True

        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                # `e -t` without -o -> postcard.wav (--slow default), then d / i / p aliases
                code, out, err = helpers.run_cli("e", "-t", "Short alias postcard!", "--mood", "lofi")
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(Path("postcard.wav").exists())
                self.assertIn("slow (150 ms/note), lofi", out)

                code, out, err = helpers.run_cli("d", "postcard.wav")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, "Short alias postcard!\n")

                code, out, err = helpers.run_cli("i", "postcard.wav")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("ACTION     inspect", out)

                code, out, err = helpers.run_cli("p", "postcard.wav", "--no-audio")
                self.assertEqual((code, err), (0, ""))
                self.assertIsNone(ansi_re.search(out))
                self.assertIn("BEAT  ", out)
                self.assertIn("GROOVE ", out)
                self.assertTrue(any(f"{name} + " in out for name in bytesong.DNA_NAMES[0]), out)
                self.assertIn("NOTE  ", out)
                helpers.assert_80_cols(self, out)

                # `e <file>` without -o -> <stem>.wav, plus `v` alias
                Path("note.txt").write_text("Stem default test!", encoding="utf-8")
                code, _, err = helpers.run_cli("e", "note.txt")
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(Path("note.wav").exists())
                code, out, err = helpers.run_cli("v", "note.txt", "note.wav")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("OK (verified)", out)

                # Mocked UTF-8 TTY visual deck: 24-bit gradient EQ + live [KICK]/[SNARE]/[HAT] pads
                tty_v = FakeTTY()
                ticks = iter([0.0, 0.72, 0.87, 1.02, 1.17, 1.32, 99.0])
                with mock.patch.dict(os.environ, {}, clear=False), \
                     mock.patch("shutil.which", return_value=None), \
                     mock.patch("time.monotonic", side_effect=lambda: next(ticks)), \
                     mock.patch("time.sleep", return_value=None), \
                     contextlib.redirect_stdout(tty_v):
                    os.environ.pop("NO_COLOR", None)
                    self.assertEqual(bytesong.main(["p", "postcard.wav"]), 0)
                vis = tty_v.getvalue()
                self.assertIn("\x1b[7A", vis)
                self.assertIn("\x1b[38;2;250;204;21m", vis)
                self.assertIn("\x1b[38;2;251;146;60m", vis)
                plain = ansi_re.sub("", vis)
                self.assertIn("[KICK]", plain)
                self.assertTrue("[SNARE]" in plain or "[HAT]" in plain)
                for line in plain.splitlines():
                    self.assertLessEqual(len(line), 80)
            finally:
                os.chdir(old_cwd)

        # `demo` jukebox: non-TTY menu, number pick, substring pick, missing error, mocked TTY prompt
        code, out, err = helpers.run_cli("demo")
        self.assertEqual((code, err), (0, ""))
        self.assertIsNone(ansi_re.search(out))
        self.assertIn("bytesong demo", out)
        self.assertIn("chill_lofi_rain.wav", out)
        self.assertIn("midnight_synthwave.wav", out)
        helpers.assert_80_cols(self, out)

        code, out, err = helpers.run_cli("demo", "1", "--no-audio")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("bytesong play", out)

        code, out, err = helpers.run_cli("demo", "chill", "--no-audio")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("lofi (slow)", out)

        code, _, err = helpers.run_cli("demo", "nonexistent_track")
        self.assertEqual(code, 1)
        self.assertIn("bytesong: error: io:", err)
        self.assertNotIn("Traceback", err)

        tty_in, tty_out = FakeTTY(), FakeTTY()
        with mock.patch("sys.stdin", tty_in), mock.patch("builtins.input", return_value=""), \
             contextlib.redirect_stdout(tty_out):
            self.assertEqual(bytesong.main(["demo", "--no-audio"]), 0)
        self.assertIn("bytesong demo", tty_out.getvalue())

    def test_30_overwrite_guard_ctrl_c_and_broken_pipe(self) -> None:
        """AC-25 (R1-R3): `e song.wav` never clobbers its input, Ctrl+C exits 130, `| head` exits quietly."""
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                # R1: encoding a .wav (any case) without -o writes <stem>.bytesong.wav and leaves the input intact
                for name in ("song.wav", "LOUD.WAV"):
                    original = b"RIFF-not-really-audio " + name.encode()
                    Path(name).write_bytes(original)
                    code, out, err = helpers.run_cli("e", name)
                    self.assertEqual((code, err), (0, ""))
                    self.assertEqual(Path(name).read_bytes(), original)
                    target = Path(name).with_suffix(".bytesong.wav")
                    self.assertTrue(target.exists(), target)
                    self.assertEqual(helpers.run_cli("v", name, str(target))[0], 0)
                # Non-.wav inputs keep the plain <stem>.wav default
                Path("memo.txt").write_bytes(b"memo")
                self.assertEqual(helpers.run_cli("e", "memo.txt")[0], 0)
                self.assertTrue(Path("memo.wav").exists())
            finally:
                os.chdir(old_cwd)

            # R3: Ctrl+C at the silent passphrase prompt exits 130 with no traceback and no output file
            wav = Path(tmp) / "ctrl_c.wav"
            with mock.patch("getpass.getpass", side_effect=KeyboardInterrupt):
                code, out, err = helpers.run_cli("e", "-t", "secret", "--key", "-", "-o", str(wav))
            self.assertEqual((code, out, err), (130, "", ""))
            self.assertFalse(wav.exists())

            # R2: a reader that closes the pipe before reading (`d song.wav | true`) gets no traceback on stderr
            txt, song = Path(tmp) / "lyrics.txt", Path(tmp) / "lyrics.wav"
            txt.write_bytes(b"la " * 700)
            self.assertEqual(helpers.run_cli("encode", str(txt), "-o", str(song), "--fast")[0], 0)
            proc = subprocess.Popen(
                [sys.executable, str(helpers.SOURCE_PATH), "d", str(song)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            proc.stdout.close()
            stderr = proc.stderr.read().decode()
            proc.stderr.close()
            self.assertEqual(proc.wait(timeout=60), 1)
            self.assertEqual(stderr, "")

    def test_32_karaoke_lyrics_locked_binary_and_windows_player(self) -> None:
        """AC-27 (V1, P1): play types out open text, hides locked text, defangs binary, and uses winsound on Windows."""
        ansi_re = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

        class FakeTTY(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return True

        def play_tty(wav: Path, ticks: list[float]) -> str:
            out, clock = FakeTTY(), iter(ticks)
            with mock.patch.dict(os.environ, {"NO_COLOR": "1"}), \
                 mock.patch("shutil.which", return_value=None), \
                 mock.patch("time.monotonic", side_effect=lambda: next(clock)), \
                 mock.patch("time.sleep", return_value=None), \
                 contextlib.redirect_stdout(out):
                self.assertEqual(bytesong.main(["play", str(wav)]), 0)
            return out.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            msg = "Meet me under the clock tower at nine."
            open_wav, locked_wav, bin_wav = (Path(tmp) / n for n in ("open.wav", "locked.wav", "bin.wav"))
            self.assertEqual(helpers.run_cli("e", "-t", msg, "-o", str(open_wav))[0], 0)
            self.assertEqual(helpers.run_cli("e", "-t", msg, "--key", "pw", "-o", str(locked_wav))[0], 0)

            # V1: text appears progressively (a strict prefix mid-song, the whole message at the end)
            text_rows = [ln for ln in play_tty(open_wav, [0.0, 2.0, 4.0, 99.0]).splitlines() if "TEXT  " in ln]
            shown = [ln.split("TEXT  ", 1)[1].rstrip(" |") for ln in text_rows]
            self.assertEqual(shown[-1], msg)
            self.assertTrue(any(0 < len(s) < len(msg) and msg.startswith(s) for s in shown), shown)
            for ln in text_rows:
                self.assertLessEqual(len(ln), 80)

            # Locked songs show [locked] and never the plaintext
            locked_out = play_tty(locked_wav, [0.0, 99.0])
            self.assertIn("[locked]", locked_out)
            self.assertNotIn("clock tower", locked_out)

            # Binary payloads with terminal control bytes cannot inject escapes into the visualizer
            evil = Path(tmp) / "evil.bin"
            evil.write_bytes(b"\x1b[2J\x1b]0;pwned\x07\x00\xff\xfe text")
            self.assertEqual(helpers.run_cli("e", str(evil), "-o", str(bin_wav))[0], 0)
            bin_out = play_tty(bin_wav, [0.0, 99.0])
            self.assertIsNone(ansi_re.search(bin_out))
            self.assertNotIn("\x07", bin_out)
            self.assertIn("text", bin_out)

            # P1: on Windows with no other player, a child Python plays the file via stdlib winsound
            fake_proc = mock.Mock()
            fake_proc.poll.return_value = None
            out, clock = FakeTTY(), iter([0.0, 99.0])
            with mock.patch.object(bytesong.os, "name", "nt"), \
                 mock.patch("shutil.which", side_effect=lambda c: c if c == sys.executable else None), \
                 mock.patch("subprocess.Popen", return_value=fake_proc) as m_popen, \
                 mock.patch("time.monotonic", side_effect=lambda: next(clock)), \
                 mock.patch("time.sleep", return_value=None), \
                 contextlib.redirect_stdout(out):
                # Call the player directly: argparse would build a WindowsPath while os.name is patched.
                bytesong._play_wav(open_wav)
            cmd = m_popen.call_args[0][0]
            self.assertEqual((cmd[0], cmd[1], cmd[-1]), (sys.executable, "-c", str(open_wav)))
            self.assertIn("winsound", cmd[2])
            compile(cmd[2], "<winsound-child>", "exec")
            self.assertIn("[audio]", out.getvalue())
            fake_proc.terminate.assert_called_once()

            # Off Windows the winsound child is never offered, even if the interpreter is on PATH
            with mock.patch.object(bytesong.os, "name", "posix"), \
                 mock.patch("shutil.which", side_effect=lambda c: c if c == sys.executable else None), \
                 mock.patch("subprocess.Popen") as m_popen2:
                play_tty(open_wav, [0.0, 99.0])
            m_popen2.assert_not_called()

    def test_33_readable_dna_names_and_note_history_row(self) -> None:
        """AC-27 (V2, V3): inspect/play name the Musical DNA; play draws a growing NOTE melody row."""
        ansi_re = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

        class FakeTTY(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return True

        # The 4 curated --slow tracks carry the DNA names the README and examples gallery promise
        expected = {
            "chill_lofi_rain.wav": "Lo-Fi Jazz + Boom-Bap",
            "midnight_synthwave.wav": "Dark Synth + 4-on-the-Floor",
            "arcade_boss_8bit.wav": "Emotional + Breakbeat",
            "musicbox_bright.wav": "Pop + Half-Time",
        }
        for name, dna in expected.items():
            code, out, err = helpers.run_cli("inspect", str(helpers.ROOT / "examples" / name))
            self.assertEqual((code, err), (0, ""))
            self.assertIn(f"DNA        {dna}\n", out)

        with tempfile.TemporaryDirectory() as tmp:
            slow, musical = Path(tmp) / "slow.wav", Path(tmp) / "musical.wav"
            note = Path(tmp) / "note.txt"
            note.write_text("a file-mode song has no drum groove", encoding="utf-8")
            self.assertEqual(helpers.run_cli("e", "-t", "Name that groove!", "-o", str(slow))[0], 0)
            self.assertEqual(helpers.run_cli("e", str(note), "-o", str(musical))[0], 0)
            h_slow = bytesong.decode_pcm(bytesong.read_wav_pcm(slow), inspect_only=True)[0]
            h_mus = bytesong.decode_pcm(bytesong.read_wav_pcm(musical), inspect_only=True)[0]
            prog, groove = bytesong.DNA_NAMES
            self.assertEqual(bytesong._dna(h_slow), f"{prog[h_slow.crc32 & 3]} + {groove[(h_slow.crc32 >> 2) & 3]}")
            # Without --slow there are no drums, so only the chord progression is named
            self.assertEqual(bytesong._dna(h_mus), prog[h_mus.crc32 & 3])
            code, out, _ = helpers.run_cli("inspect", str(musical))
            self.assertIn(f"DNA        {prog[h_mus.crc32 & 3]}\n", out)

            # Non-TTY play: one plain frame with the DNA name in the title and a NOTE row, <= 80 cols
            code, out, err = helpers.run_cli("p", str(slow), "--no-audio")
            self.assertEqual((code, err), (0, ""))
            self.assertIn(bytesong._dna(h_slow), out.splitlines()[0])
            self.assertIn("NOTE  ", out)
            helpers.assert_80_cols(self, out)

            # Mocked TTY play: the NOTE row only grows, every frame stays <= 80 cols, redraw climbs 7 rows
            tty = FakeTTY()
            ticks = iter([0.0, 0.2, 0.5, 0.9, 1.4, 2.0, 99.0])
            with mock.patch.dict(os.environ, {}, clear=False), \
                 mock.patch("shutil.which", return_value=None), \
                 mock.patch("time.monotonic", side_effect=lambda: next(ticks)), \
                 mock.patch("time.sleep", return_value=None), \
                 contextlib.redirect_stdout(tty):
                os.environ.pop("NO_COLOR", None)
                self.assertEqual(bytesong.main(["p", str(slow)]), 0)
            raw = tty.getvalue()
            self.assertIn("\x1b[7A", raw)
            plain = ansi_re.sub("", raw)
            lengths = [len(ln.split("NOTE  ", 1)[1].rstrip(" │")) for ln in plain.splitlines() if "NOTE  " in ln]
            self.assertEqual(len(lengths), 6)
            self.assertEqual(lengths, sorted(lengths))
            self.assertGreater(lengths[-1], lengths[0])
            for line in plain.splitlines():
                self.assertLessEqual(len(line), 80)
