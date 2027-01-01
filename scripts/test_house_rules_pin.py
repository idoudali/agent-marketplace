#!/usr/bin/env python3
"""Tests for the house-rules session start's old-pin warning.

A fake `git` stands in for the remote, so no test uses the network."""
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins/house-rules"
ENTRIES = json.loads(
    (PLUGIN / "hooks/hooks.json").read_text())["hooks"]["SessionStart"]

FAKE_GIT = """#!/bin/sh
echo "$@" >>"$GIT_CALLS"
echo "askpass=${GIT_ASKPASS:-}" >>"$GIT_CALLS"
[ -z "${FAKE_HANG:-}" ] || sleep 30
printf '%s' "${FAKE_TAGS:-}"
exit "${FAKE_EXIT:-0}"
"""


def tags(*names):
    """`git ls-remote --tags` output for annotated tags."""
    return "".join(f"abc\trefs/tags/{n}\nabc\trefs/tags/{n}^{{}}\n"
                   for n in names)


class PinWarning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)
        self.bin = self.work / "bin"
        self.bin.mkdir()
        (self.bin / "git").write_text(FAKE_GIT)
        (self.bin / "git").chmod(0o755)
        self.calls = self.work / "git-calls"
        (self.work / ".claude").mkdir()

    def pin(self, ref, repo="o/r", source="github"):
        entry = {"source": source, "repo": repo}
        if ref is not None:
            entry["ref"] = ref
        self.settings(json.dumps(
            {"extraKnownMarketplaces": {"idoudali": {"source": entry}}}))

    def settings(self, text):
        (self.work / ".claude/settings.json").write_text(text)

    def entry(self):
        """The one `SessionStart` entry that runs the check, and its
        command."""
        (found,) = [(entry, hook["command"]) for entry in ENTRIES
                    for hook in entry["hooks"]
                    if "pin-check" in hook["command"]]
        return found

    def start(self, path=None, **env):
        """Run the hook's command; return what it prints."""
        path = path or f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        bash = shutil.which("bash")
        assert bash
        run = subprocess.run(
            [bash, "-c", self.entry()[1]],
            capture_output=True, text=True,
            env=dict(os.environ, CLAUDE_PROJECT_DIR=str(self.work), PATH=path,
                     CLAUDE_PLUGIN_ROOT=str(PLUGIN),
                     GIT_CALLS=str(self.calls), **env))
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return run.stdout

    def test_runs_only_when_a_session_starts_or_resumes(self):
        """The check has its own entry, so `clear` and `compact` ask no
        remote and a slow one does not hold up the rules."""
        entry = self.entry()[0]
        self.assertEqual(entry["matcher"], "startup|resume")
        self.assertEqual(len(entry["hooks"]), 1)

    def test_line_is_addressed_to_the_agent(self):
        """The agent reads the line, so it says to tell the user and to move
        the pin in its own PR."""
        self.pin("v0.1.0")
        out = self.start(FAKE_TAGS=tags("v0.2.0"))
        self.assertIn("Tell the user", out)
        self.assertIn("PR of its own", out)

    def test_git_cannot_ask_for_a_password(self):
        """Neither a credential helper nor an askpass program is left for git
        to call."""
        self.pin("v0.1.0")
        self.start(GIT_ASKPASS="/some/dialog")
        calls = self.calls.read_text().splitlines()
        self.assertTrue(calls[0].startswith("-c credential.helper= "), calls)
        self.assertEqual(calls[1], "askpass=true")

    def test_old_pin_names_both_versions(self):
        """An older pin prints one line with the pin, the newest tag and the
        file whose `ref` to change."""
        self.pin("v0.11.0")
        out = self.start(FAKE_TAGS=tags("v0.11.0", "v0.12.0", "v0.8.0"))
        self.assertEqual(out.count("\n"), 1)
        for part in ("v0.11.0", "v0.12.0", ".claude/settings.json", "`ref`"):
            self.assertIn(part, out)
        self.assertIn("https://github.com/o/r", self.calls.read_text())

    def test_versions_compare_as_numbers(self):
        """0.9.0 is older than 0.10.0."""
        self.pin("v0.9.0")
        self.assertIn("v0.10.0",
                      self.start(FAKE_TAGS=tags("v0.9.0", "v0.10.0")))

    def test_current_or_newer_pin_is_silent(self):
        """A pin at or past the newest version tag prints nothing."""
        for ref in ("v0.10.0", "v1.0.0"):
            self.pin(ref)
            self.assertEqual(
                self.start(FAKE_TAGS=tags("v0.9.0", "v0.10.0")), "", ref)

    def test_no_version_pin_asks_no_remote(self):
        """Without a `v<version>` ref on a GitHub source, nothing is printed
        and no remote is asked."""
        cases = {
            "no file": lambda: None,
            "bad json": lambda: self.settings("{"),
            "not an object": lambda: self.settings("[]"),
            "no marketplace": lambda: self.settings("{}"),
            "no ref": lambda: self.pin(None),
            "branch": lambda: self.pin("main"),
            "other source": lambda: self.pin("v0.1.0", source="directory"),
            "bad repo": lambda: self.pin("v0.1.0", repo="not a repo"),
        }
        for name, write in cases.items():
            with self.subTest(name):
                write()
                self.assertEqual(self.start(FAKE_TAGS=tags("v9.0.0")), "")
                self.assertFalse(self.calls.exists())

    def test_remote_errors_are_silent(self):
        """A failing git, or output with no version tag, prints nothing."""
        self.pin("v0.1.0")
        self.assertEqual(
            self.start(FAKE_TAGS=tags("v9.0.0"), FAKE_EXIT="128"), "")
        self.assertEqual(self.start(FAKE_TAGS="junk\n"), "")
        self.assertEqual(self.start(FAKE_TAGS=tags("v2.0.0-rc1")), "")

    def test_missing_tools_are_silent(self):
        """Without git, or without python3, nothing prints and the hook exits
        0."""
        self.pin("v0.1.0")
        only = self.work / "only"
        only.mkdir()
        self.assertEqual(self.start(path=str(only)), "")
        python = shutil.which("python3")
        assert python
        (only / "python3").symlink_to(python)
        self.assertEqual(self.start(path=str(only)), "")

    def test_hanging_remote_is_cut_off(self):
        """A remote that never answers costs a few seconds and prints
        nothing."""
        self.pin("v0.1.0")
        began = time.monotonic()
        self.assertEqual(self.start(FAKE_HANG="1"), "")
        self.assertTrue(self.calls.exists())
        self.assertLess(time.monotonic() - began, 5)


if __name__ == "__main__":
    unittest.main()
