#!/usr/bin/env python3
"""Tests for record_event.py against a local bare repo: real `git`, a fake
GitHub, no network."""
import contextlib
import datetime
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "testing"))
import record_event  # noqa: E402
from fake_github import FakeGitHub  # noqa: E402
from idoud import git as shared_git, records  # noqa: E402

THREAD = "https://claude.ai/code/session_" + "01abcDEF" * 3
REMOTE = "https://github.com/o/records.git"
ARGS = ["pr-opened", "--records", "o/records", "--repo", "o/r", "--pr", "7"]


class RecordTest(unittest.TestCase):
    """`self.origin` stands for the record repo on GitHub."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = pathlib.Path(tmp.name)
        self.origin = self.top / "records.git"
        # Nothing of this session's but PATH, and GitHub's URL leads to the
        # local repo.
        env = {"PATH": os.environ["PATH"], "HOME": tmp.name,
               "TMPDIR": tmp.name, "GIT_ALLOW_PROTOCOL": "file",
               "GIT_CONFIG_GLOBAL": str(self.top / "config"),
               "GIT_CONFIG_SYSTEM": os.devnull,
               "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_" + "01abcDEF" * 3}
        (self.top / "config").write_text(
            f'[url "{self.origin}"]\n insteadOf = {REMOTE}\n')
        for patch in (mock.patch.dict(os.environ, env, clear=True),
                      mock.patch("time.sleep")):
            patch.start()
            self.addCleanup(patch.stop)
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin),
                 cwd=self.top)
        self.add_commit("start")
        self.github = FakeGitHub({"repos/o/records": {"private": True}})

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.origin,
                              check=True, capture_output=True,
                              text=True).stdout.strip()

    def add_commit(self, message):
        """A commit on the record repo's main, as another writer makes."""
        tree = self.git("write-tree") if message == "start" else "main^{tree}"
        parent = [] if message == "start" else ["-p", "main"]
        sha = self.git("-c", "user.name=a", "-c", "user.email=a@b",
                       "commit-tree", tree, *parent, "-m", message)
        self.git("update-ref", "refs/heads/main", sha)

    def refuse_pushes(self, script):
        hook = self.origin / "hooks/pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\n" + script)
        hook.chmod(0o755)

    def run_record(self, *args):
        """(exit code, what it printed)."""
        out = io.StringIO()
        with self.github.served(), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            code = record_event.main(list(args or ARGS))
        return code, out.getvalue()

    def files(self):
        return self.git("ls-tree", "-r", "--name-only", "main").splitlines()

    def test_one_event_is_one_file(self):
        """The file has the fields of the schema, under the repo and month."""
        code, out = self.run_record(*ARGS, "--issue", "3", "--agent", "a@m1")
        self.assertEqual(code, 0, out)
        [path] = self.files()
        self.assertRegex(
            path, r"^events/o/r/\d{4}-\d\d/\d{8}T\d{6}Z-pr-opened-[0-9a-f]{8}"
            r"\.json$")
        self.assertEqual(self.git("log", "-1", "--format=%an", "main"),
                         "factory-records")
        event = json.loads(self.git("show", f"main:{path}"))
        datetime.datetime.strptime(event.pop("at"), "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(event, {
            "schema": 1, "kind": "pr-opened", "repo": "o/r", "pr": 7,
            "issue": 3, "agent": "a@m1", "thread": THREAD})

    def test_a_later_event_keeps_the_earlier_files(self):
        """A PR has an event for each thread that works on it."""
        self.run_record()
        before = self.files()
        self.assertEqual(self.run_record()[0], 0)
        self.assertEqual(len(self.files()), 2)
        self.assertLess(set(before), set(self.files()))

    def test_without_a_record_repo_nothing_happens(self):
        for name in ("", "none"):
            with self.subTest(name):
                args = [name if a == "o/records" else a for a in ARGS]
                code, out = self.run_record(*args)
                self.assertEqual((code, self.github.calls, self.files()),
                                 (0, [], []))
                self.assertIn("no record", out)

    def test_another_writer_first_is_tried_again(self):
        """The other's commit lands between the fetch and the push; both
        stay."""
        real = shared_git.run
        moved: list[int] = []

        def run(cwd, *args, **kwargs):
            if args[0] == "push" and len(moved) < 2:
                moved.append(1)
                self.add_commit("theirs")
            return real(cwd, *args, **kwargs)

        with mock.patch.object(shared_git, "run", run):
            code, out = self.run_record()
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(
            self.git("log", "--format=%s", "main").splitlines()[1:],
            ["theirs", "theirs", "start"])

    def test_a_push_that_is_always_refused_fails(self):
        self.refuse_pushes("exit 1\n")
        code, out = self.run_record()
        self.assertEqual((code, self.files()), (1, []))
        self.assertIn(f"after {records.TRIES} tries", out)

    def test_a_push_with_no_answer_is_written_once(self):
        """The push landed but timed out here: the next try finds the file."""
        real, pushes = shared_git.run, []

        def run(cwd, *args, **kwargs):
            done = real(cwd, *args, **kwargs)
            if args[0] == "push":
                pushes.append(1)
                raise shared_git.GitTimeout("timed out after 120 s")
            return done

        with mock.patch.object(shared_git, "run", run):
            code, out = self.run_record()
        self.assertEqual((code, len(pushes)), (0, 1), out)
        self.assertEqual(len(self.files()), 1)

    def break_network(self, command, before=False):
        """Every `git <command>` breaks off, `before` or after it reached the
        server, with no answer about the branch."""
        real = shared_git.run

        def run(cwd, *args, **kwargs):
            if args[0] != command:
                return real(cwd, *args, **kwargs)
            if not before:
                real(cwd, *args, **kwargs)
            self.broken += 1
            if kwargs.get("check", True):
                raise shared_git.GitError("the remote end hung up")
            return subprocess.CompletedProcess(
                args, 128, "", "fatal: the remote end hung up")

        self.broken = 0
        return mock.patch.object(shared_git, "run", run)

    def test_a_push_that_broke_off_after_it_landed_is_written_once(self):
        with self.break_network("push"):
            code, out = self.run_record()
        self.assertEqual((code, self.broken, len(self.files())), (0, 1, 1), out)

    def test_a_push_that_never_arrives_is_tried_again(self):
        with self.break_network("push", before=True):
            code, out = self.run_record()
        self.assertEqual((code, self.broken), (1, records.TRIES))
        self.assertIn("may have been written", out)

    def test_an_end_that_cannot_be_checked_says_so(self):
        """The push landed without an answer, and the fetches after it fail,
        also when they fail for good."""
        real = shared_git.run
        for count, reason in enumerate(("hung up", "error: 403"), 1):
            pushed: list[int] = []

            def run(cwd, *args, pushed=pushed, reason=reason, **kwargs):
                if pushed and args[0] == "fetch":
                    raise shared_git.GitError(reason)
                done = real(cwd, *args, **kwargs)
                if args[0] == "push":
                    pushed.append(1)
                    raise shared_git.GitTimeout("timed out")
                return done

            with self.subTest(reason), \
                    mock.patch.object(shared_git, "run", run):
                code, out = self.run_record()
                self.assertEqual((code, len(self.files())), (1, count))
                self.assertIn("may have been written", out)

    def test_no_access_stops_at_once(self):
        calls = []

        def run(cwd, *args, **kwargs):
            calls.append(args[0])
            raise shared_git.GitError("The requested URL returned error: 403")

        real = shared_git.run
        with mock.patch.object(
                shared_git, "run", lambda cwd, *args, **kw: (
                    run if args[0] in shared_git.NETWORKED else real)(
                        cwd, *args, **kw)):
            code, out = self.run_record()
        self.assertEqual((code, calls), (1, ["ls-remote"]))
        self.assertIn("403", out)

    def test_the_tries_end_at_the_time_limit(self):
        clock = iter(range(0, 10_000, 40))
        with self.break_network("push", before=True), \
                mock.patch("time.monotonic", lambda: next(clock)):
            code, _ = self.run_record()
        self.assertEqual(code, 1)
        self.assertLess(self.broken, records.TRIES)

    def test_a_record_repo_that_is_not_private_is_refused(self):
        """The record holds thread links."""
        self.github.replies["repos/o/records"] = {"private": False}
        code, out = self.run_record()
        self.assertEqual((code, self.files()), (1, []))
        self.assertIn("not private", out)

    def test_an_unread_record_repo_is_no_record(self):
        self.github.failing = {"o/records": 403}
        code, out = self.run_record()
        self.assertEqual((code, self.files()), (1, []))
        self.assertIn("403", out)

    def test_outside_a_cloud_session_the_thread_is_left_out(self):
        del os.environ["CLAUDE_CODE_REMOTE_SESSION_ID"]
        code, out = self.run_record()
        self.assertEqual(code, 0)
        self.assertIn("no thread", out)
        self.assertNotIn("thread", json.loads(
            self.git("show", f"main:{self.files()[0]}")))

    def test_the_thread_link_is_not_printed(self):
        """The output can be pasted into a PR, where the link is banned."""
        self.assertNotIn("claude.ai", self.run_record()[1])


class SchemaTest(unittest.TestCase):
    def test_a_field_that_does_not_fit_is_refused(self):
        """Links, numbers and codes only: no field takes free text."""
        good = {"kind": "pr-opened", "repo": "o/r", "pr": 7, "agent": "a@m"}
        records.check(good)
        records.check({**good, "repo": "o/.github"})
        for change in ({"kind": "note"}, {"repo": "../r"}, {"repo": "o/.."},
                       {"pr": 0}, {"pr": True}, {"agent": "a fix for\nx"},
                       {"thread": "see the chat"}, {"title": "a title"}):
            with self.subTest(change), self.assertRaises(records.BadEvent):
                records.check({**good, **change})
        with self.assertRaises(records.BadEvent):
            records.check({"kind": "pr-opened", "repo": "o/r"})


if __name__ == "__main__":
    unittest.main()
