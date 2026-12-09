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


def permission_scopes(text: str) -> list[str]:
    """Return the scopes of the first workflow-level permissions block."""
    scopes: list[str] = []
    in_permissions = False
    for line in text.splitlines():
        if line.strip() == "permissions:":
            in_permissions = True
            continue
        if in_permissions:
            if line and not line[0].isspace():
                break
            stripped = line.strip()
            if stripped:
                scopes.append(stripped)
    return scopes


class WorkflowPinTest(unittest.TestCase):
    def test_external_actions_use_full_commit_shas(self) -> None:
        problems: list[str] = []
        for path in sorted(WORKFLOWS.glob("*.yml")):
            problems.extend(find_unpinned(path.name, path.read_text(encoding="utf-8")))
        self.assertEqual(problems, [], "\n".join(problems))

    def test_ci_pr_build_permissions_are_read_only(self) -> None:
        scopes = permission_scopes((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
        self.assertTrue(scopes, "ci.yml has no workflow-level permissions block")
        writable = [scope for scope in scopes if scope.endswith(": write")]
        self.assertEqual(writable, [], f"ci.yml grants write access: {writable}")

    def test_permission_parser(self) -> None:
        text = "permissions:\n  contents: read\n  issues: write\njobs:\n"
        self.assertEqual(
            permission_scopes(text), ["contents: read", "issues: write"]
        )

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
