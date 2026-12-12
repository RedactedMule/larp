"""Fixture tests for .github/scripts/locale_check.py.

Each case runs the real script in a temp directory containing a
locales/ folder, so the fixtures exercise the exact code the Hygiene
workflow runs. Run: python3 .github/tests/test_locale_check.py
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "locale_check.py"
EN = {"messages": {"hello": "Hello"}}


def run_check(files):
    with tempfile.TemporaryDirectory() as tmp:
        locales = Path(tmp) / "locales"
        locales.mkdir()
        for name, content in files.items():
            text = content if isinstance(content, str) else json.dumps(content)
            (locales / name).write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=tmp, capture_output=True, text=True
        )


class LocaleCheckTests(unittest.TestCase):
    def test_valid_catalogs_pass(self):
        result = run_check({"en.json": EN, "de.json": {"messages": {"hello": "Hallo"}}})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_null_root_fails(self):
        # Regression: a syntactically valid JSON `null` root used to be
        # skipped as if it were a parse failure and never validated.
        result = run_check({"en.json": EN, "zz_null.json": "null"})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Missing or invalid messages object", result.stdout)

    def test_empty_object_root_fails(self):
        result = run_check({"en.json": EN, "zz_empty.json": {}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_duplicate_message_keys_fail(self):
        result = run_check(
            {"en.json": EN, "zz_dupes.json": '{"messages": {"hello": "Hallo", "hello": "Welt"}}'}
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Duplicate key", result.stdout)

    def test_duplicate_root_keys_fail(self):
        # Regression: a duplicated root "messages" key was invisible to
        # the messages-level dupe check (the second object replaces the
        # first when selected), so the root dupes must be reported first.
        result = run_check(
            {
                "en.json": EN,
                "zz_rootdupes.json": '{"messages": {"hello": "Hallo"}, "messages": {"hello": "Welt"}}',
            }
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Duplicate key at root: messages", result.stdout)

    def test_parse_failure_fails(self):
        result = run_check({"en.json": EN, "zz_broken.json": "{not json"})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
