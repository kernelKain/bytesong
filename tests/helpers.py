"""Shared helpers for the bytesong unittest suite."""

import ast
import contextlib
import io
import math
from pathlib import Path
import tokenize
import unittest

import bytesong

ROOT = Path(__file__).resolve().parent.parent
SOURCE_PATH = ROOT / "bytesong.py"


def counted_python_lines(src: str) -> tuple[int, int]:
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


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Invoke bytesong.main in-process and capture (exit_code, stdout, stderr)."""
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        code = bytesong.main(list(argv))
    return code, out_buf.getvalue(), err_buf.getvalue()


def assert_80_cols(tc: unittest.TestCase, text: str) -> None:
    """Assert every output line stays within 80 display columns."""
    for line in text.splitlines():
        tc.assertLessEqual(len(line), 80, f"line exceeds 80 cols ({len(line)}): {line!r}")


def goertzel_bin_power(segment, freq: int) -> float:
    """Compute single-bin Goertzel power at an arbitrary frequency in Hz."""
    coeff = 2.0 * math.cos(2.0 * math.pi * freq / bytesong.SAMPLE_RATE)
    s1 = s2 = 0.0
    for x in segment:
        s1, s2 = x + coeff * s1 - s2, s1
    return s1 * s1 + s2 * s2 - coeff * s1 * s2


def min_margin(samples, start, count, stride, edge, coeffs=None, core=0) -> float:
    """Minimum Goertzel winner/runner-up ratio over `count` notes (the inspect MARGIN metric)."""
    margins: list[float] = []
    coeffs = bytesong.MOOD_COEFFS["bright"] if coeffs is None else coeffs
    bytesong._decode_nibbles(samples, start, count, stride, edge, coeffs, core, margins)
    return min(margins, default=float("inf"))


def expected_gain(i: int, count: int, chord_len: int) -> float:
    """Spec for note loudness: bar downbeats 1.0x, other notes 0.85x, final bar fading linearly to 0.5x."""
    gain = 1.0 if i % chord_len == 0 else 0.85
    into_last_bar = i - (count - chord_len) + 1
    if into_last_bar > 0:
        gain *= 1 - 0.5 * into_last_bar / chord_len
    return round(gain, 3)


def chord_dyads() -> list[tuple[int, int]]:
    """Every distinct two-note chord pad (Hz) used by the Musical DNA progressions."""
    return sorted({(b1 * 50, b2 * 50) for prog in bytesong.PROGS for b1, b2, _ in prog})
