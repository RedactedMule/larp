#!/usr/bin/env python3
"""Reject mutable external action refs in .github/workflows.

A tag or branch ref (``actions/checkout@v4``) can be moved by its owner after
review. Pin third-party actions to a full 40-character commit SHA; keep the
human-readable version in a trailing comment so update PRs stay reviewable.
Local actions (``./...``) and Docker actions (``docker://...``) are exempt.
"""

import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / "workflows"
USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)\s*(?:#.*)?$")
FULL_SHA = re.compile(r"[0-9a-f]{40}")


def find_unpinned(name: str, text: str) -> list[str]:
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), 1):
        match = USES.match(line)
        if not match:
            continue
        ref = match.group(1).strip("'\"")
        if ref.startswith("./") or ref.startswith("docker://"):
            continue
        if "@" not in ref:
            problems.append(f"{name}:{number}: {ref} has no ref")
            continue
        _, revision = ref.rsplit("@", 1)
        if not FULL_SHA.fullmatch(revision):
            problems.append(f"{name}:{number}: {ref} is not a full commit SHA")
    return problems


class WorkflowPinTest(unittest.TestCase):
    def test_external_actions_use_full_commit_shas(self) -> None:
        problems: list[str] = []
        for path in sorted(WORKFLOWS.glob("*.yml")):
            problems.extend(find_unpinned(path.name, path.read_text(encoding="utf-8")))
        self.assertEqual(problems, [], "\n".join(problems))

    def test_detector(self) -> None:
        pinned = "a" * 40
        self.assertTrue(find_unpinned("x.yml", "      - uses: actions/checkout@v4\n"))
        self.assertTrue(find_unpinned("x.yml", "      - uses: actions/checkout\n"))
        self.assertFalse(
            find_unpinned("x.yml", f"      - uses: actions/checkout@{pinned} # v4\n")
        )
        self.assertFalse(find_unpinned("x.yml", "      - uses: ./local-action\n"))
        self.assertFalse(
            find_unpinned("x.yml", "      - uses: docker://alpine:3.20\n")
        )


if __name__ == "__main__":
    unittest.main()
