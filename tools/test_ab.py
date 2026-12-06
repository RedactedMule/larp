"""Tests for tools/ab.py, runnable with:

    python -B -m unittest discover -s tools -p "test_ab.py" -v

The launcher logs are the important case: every Windows docs/launchers/*.bat
writes its copy through PowerShell 5.1 Tee-Object, which is UTF-16LE with a
BOM. ab.py used to open that with the locale codec and print "0 phases"
without an error.
"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.join(HERE, "ab.py")


def phase(number, bits, on, mean="16.7", draws="1200"):
    return (
        "2026-12-06T18:00:%02d.000000Z  INFO larp_gpu::ab: "
        "A/B test: phase %d bits %d on [%s]: 360 frames, mean %s ms, median 16.6, "
        "p90 17.2, %s draws a frame, cpu 5.1 ms a frame "
        "(2.50 cores of the process); the next begins after frame 0"
        % (number, number, bits, on, mean, draws)
    )


def four_phases():
    return "\r\n".join(
        [
            phase(0, 0, ""),
            phase(1, 1, "LARP_FAST_HEAP_TABLES", mean="16.5", draws="1201"),
            phase(2, 0, ""),
            phase(3, 1, "LARP_FAST_HEAP_TABLES", mean="16.4", draws="1200"),
        ]
    ) + "\r\n"


def ten_ties_and_ten_faster():
    lines = []
    for pair in range(20):
        off = pair * 2
        if pair < 10:
            on_mean = "16.7"  # a tie
        else:
            on_mean = "16.5"  # a real gain
        lines.append(phase(off, 0, ""))
        lines.append(phase(off + 1, 1, "LARP_FAST_HEAP_TABLES", mean=on_mean))
    return "\r\n".join(lines) + "\r\n"


def run_ab(path=None):
    args = [sys.executable, "-I", AB]
    if path is not None:
        args.append(path)
    return subprocess.run(args, capture_output=True, text=True)


class AbLogTest(unittest.TestCase):
    def write(self, text, encoding):
        fd, path = tempfile.mkstemp(suffix=".log")
        os.close(fd)
        with open(path, "w", encoding=encoding, newline="") as log:
            log.write(text)
        self.addCleanup(os.remove, path)
        return path

    def test_utf16_launcher_log_is_read(self):
        out = run_ab(self.write(four_phases(), "utf-16"))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("4 phases", out.stdout)
        self.assertIn("0=LARP_FAST_HEAP_TABLES", out.stdout)
        self.assertIn("2 pairs", out.stdout)

    def test_utf8_log_is_read(self):
        out = run_ab(self.write(four_phases(), "utf-8"))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("4 phases", out.stdout)

    def test_utf8_bom_log_is_read(self):
        out = run_ab(self.write(four_phases(), "utf-8-sig"))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("4 phases", out.stdout)

    def test_ties_are_not_counted_as_slower(self):
        out = run_ab(self.write(ten_ties_and_ten_faster(), "utf-8"))
        self.assertEqual(out.returncode, 0, out.stderr)
        # 10 ties + 10 faster pairs: the sign test must use the 10 decided
        # pairs, not the 20 including ties (which gives p = 1.0).
        self.assertIn("on faster in 10 of 10", out.stdout)
        self.assertNotIn("of 20", out.stdout)

    def test_no_args_prints_usage(self):
        out = run_ab()
        self.assertEqual(out.returncode, 2)
        self.assertIn("usage:", out.stderr)


if __name__ == "__main__":
    unittest.main()
