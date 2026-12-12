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

    def test_corruption_in_a_metadata_key_fails(self):
        # A damaged field name is corruption even with a clean value: a
        # reader looking for "tag" would miss the field entirely. The
        # intact spelling is the control and passes.
        damaged = {"ta\ufffd": "en", "messages": {"hello": "Hallo"}}
        result = run_check({"en.json": EN, "de.json": damaged})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("U+FFFD", result.stdout)
        intact = {"tag": "en", "messages": {"hello": "Hallo"}}
        result = run_check({"en.json": EN, "de.json": intact})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # The walk is recursive: a damaged key nested inside a metadata
        # object fails too, not only at the root.
        nested = {"meta": {"ta\ufffd": "en"}, "messages": {"hello": "Hallo"}}
        result = run_check({"en.json": EN, "de.json": nested})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("U+FFFD", result.stdout)

    def test_word_internal_question_mark_in_english_fails(self):
        # en.json must not exempt itself: a corrupted English value is
        # still corruption (previously `?` in en skipped the check).
        result = run_check({"en.json": {"messages": {"hello": "The driver?s memory"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("word-internal", result.stdout)

    def test_consecutive_question_marks_fail(self):
        result = run_check({"en.json": EN, "de.json": {"messages": {"hello": "????"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        result = run_check({"en.json": EN, "de.json": {"messages": {"hello": "op??es"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_trailing_question_mark_without_english_question_fails(self):
        result = run_check({"en.json": EN, "de.json": {"messages": {"hello": "Qualität?"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_name_corruption_fails(self):
        result = run_check(
            {"en.json": EN, "de.json": {"name": "Fran?ais", "messages": {"hello": "Hallo"}}}
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_replacement_character_and_c1_and_surrogate_fail(self):
        for bad in ["Hallo\ufffd", "Hallo\u0085", "Hallo\u009f"]:
            result = run_check({"en.json": EN, "de.json": {"messages": {"hello": bad}}})
            self.assertNotEqual(result.returncode, 0, repr(bad) + result.stdout + result.stderr)
        result = run_check({"en.json": EN, "de.json": '{"messages": {"hello": "\\ud800"}}'})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("surrogate", result.stdout)

    def test_empty_whitespace_and_nonstring_values_fail(self):
        for bad in ["", "   ", 5, None]:
            result = run_check({"en.json": EN, "de.json": {"messages": {"hello": bad}}})
            self.assertNotEqual(result.returncode, 0, repr(bad) + result.stdout + result.stderr)

    def test_consecutive_and_word_internal_question_marks_fail_even_on_english_question_keys(self):
        # Pin the two checks independently of the bare-'?' rule: the
        # English source has a '?', so only '??' / word-internal can fire.
        en = {"messages": {"q": "Reset?"}}
        result = run_check({"en.json": en, "de.json": {"messages": {"q": "??"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("consecutive", result.stdout)
        result = run_check({"en.json": en, "de.json": {"messages": {"q": "Zur?cksetzen?"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("word-internal", result.stdout)

    def test_valid_question_marks_pass(self):
        # Sentence-final '?' matching an English '?' (incl. inverted-¿
        # and spaced forms), and a fullwidth '？' with no English '?'.
        en = {"messages": {"q": "Reset?"}}
        for good in ["Zurücksetzen?", "¿Cómo?", "Really ?"]:
            result = run_check({"en.json": en, "de.json": {"messages": {"q": good}}})
            self.assertEqual(result.returncode, 0, good + result.stdout + result.stderr)
        result = run_check({"en.json": EN, "de.json": {"messages": {"hello": "Hallo？"}}})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_locales_or_english_or_empty_messages_fail(self):
        result = run_check({})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        result = run_check({"de.json": {"messages": {"hello": "Hallo"}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        result = run_check({"en.json": EN, "de.json": {"messages": {}}})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_newline_in_key_cannot_forge_workflow_commands(self):
        result = run_check(
            {"en.json": EN, "de.json": {"messages": {"a\n::warning::INJECTED": ""}}}
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("\n::warning::", result.stdout)

    def test_parse_failure_fails(self):
        result = run_check({"en.json": EN, "zz_broken.json": "{not json"})
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
