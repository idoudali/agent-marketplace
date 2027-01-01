#!/usr/bin/env python3
"""The test hooks must leave the commit's index alone.

Under `git commit`, pre-commit runs the hooks with `GIT_INDEX_FILE` set to
the index of the commit being made. A test that starts `git` in a scratch
repo without clearing it writes into that index, and the commit fails with
"Error building trees". This test runs every test hook's command with
`GIT_INDEX_FILE` pointing at a copy of a scratch repo's index and fails when
a hook changes it.
"""
import os
import pathlib
import re
import shlex
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
CONFIG = REPO / ".pre-commit-config.yaml"
SELF = "hook-tests-isolated"


def test_hooks(text):
    """`(id, entry)` for each local hook that always runs a test suite: its
    entry runs `unittest` or a `test_*.py`. Leaves out this test's own hook.
    Reads the config line by line, so the check needs no YAML library."""
    hooks, current = [], None
    for line in text.splitlines():
        found = re.match(r"\s*- id:\s*(\S+)", line)
        if found:
            current = {"id": found.group(1)}
            hooks.append(current)
            continue
        found = re.match(r"\s+(entry|always_run):\s*(.+?)\s*$", line)
        if found and current is not None:
            current[found.group(1)] = found.group(2)
    return [(hook["id"], hook["entry"]) for hook in hooks
            if hook.get("always_run") == "true" and hook["id"] != SELF
            and re.search(r"unittest|(^|/)test_\w*\.py", hook.get("entry", ""))]


class TestHooksPicked(unittest.TestCase):
    def test_picks_test_hooks_only(self):
        """Only always-run hooks whose entry runs tests are picked, and this
        test's own hook is not. A hook with no entry, as from a mirror repo,
        is left out."""
        text = "\n".join([
            "  - repo: https://example.com/mirror",
            "    hooks:",
            "      - id: mirrored",
            "        always_run: true",
            "  - repo: local",
            "    hooks:",
            "      - id: a-check",
            "        entry: python3 scripts/check_a.py",
            "        always_run: true",
            "      - id: a-tests",
            "        entry: python3 scripts/test_a.py",
            "        always_run: true",
            "      - id: b-tests",
            '        entry: python3 -m unittest discover -s b -p "test_*.py"',
            "        always_run: true",
            "      - id: c-tests",
            "        entry: python3 scripts/test_c.py",
            f"      - id: {SELF}",
            "        entry: python3 scripts/test_hook_isolation.py",
            "        always_run: true",
        ])
        self.assertEqual(
            [hook for hook, _ in test_hooks(text)], ["a-tests", "b-tests"])

    def test_repo_config_has_test_hooks(self):
        """The repo's own config yields the review-map and portability test
        hooks, so a parsing slip cannot pass the isolation test by picking
        nothing."""
        hooks = [hook for hook, _ in test_hooks(CONFIG.read_text())]
        self.assertIn("review-map-tests", hooks)
        self.assertIn("portability-tests", hooks)


class HooksLeaveIndexAlone(unittest.TestCase):
    def test_each_test_hook_leaves_the_index_unchanged(self):
        """Each test hook, run as under `git commit`, leaves the bytes of the
        index named by `GIT_INDEX_FILE` unchanged."""
        with tempfile.TemporaryDirectory() as tmp:
            scratch = pathlib.Path(tmp) / "scratch"
            scratch.mkdir()
            (scratch / "staged.txt").write_text("staged\n")
            clean = {k: v for k, v in os.environ.items()
                     if not k.startswith("GIT_")}
            subprocess.run(["git", "init", "-q", str(scratch)], check=True,
                           env=clean)
            subprocess.run(["git", "-C", str(scratch), "add", "staged.txt"],
                           check=True, env=clean)
            original = (scratch / ".git" / "index").read_bytes()
            # All hooks at once, each with its own copy of the index, so the
            # check costs about as long as the slowest suite.
            runs = []
            for hook, entry in test_hooks(CONFIG.read_text()):
                index = pathlib.Path(tmp) / f"{hook}.index"
                index.write_bytes(original)
                runs.append((hook, index, subprocess.Popen(
                    shlex.split(entry), cwd=REPO,
                    env={**clean, "GIT_INDEX_FILE": str(index)},
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
            for hook, index, run in runs:
                run.wait()
                with self.subTest(hook=hook):
                    self.assertTrue(
                        index.read_bytes() == original,
                        f"{hook} wrote into the index in GIT_INDEX_FILE")

if __name__ == "__main__":
    unittest.main()
