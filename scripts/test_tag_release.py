#!/usr/bin/env python3
"""Tests for the release tag decision, with a scratch repo and a fake `gh`."""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent / "tag_release.py"
MANIFEST = "plugins/idoud/.claude-plugin/plugin.json"

# Records each call. `$TAGS` lists the tags the remote has. A POST fails when
# FAKE_POST is set, and FAKE_RACE adds that tag as another run would.
FAKE_GH = """#!/bin/sh
echo "$@" >>"$GH_CALLS"
case "$*" in
  *POST*)
    [ -z "${FAKE_RACE:-}" ] || echo "$FAKE_RACE" >>"$TAGS"
    [ -z "${FAKE_POST:-}" ] ;;
  *) grep -qx -- "${2##*/}" "$TAGS" ;;
esac
"""


class TagRelease(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)
        self.repo = self.work / "repo"
        self.repo.mkdir()
        (self.work / "gh").write_text(FAKE_GH)
        (self.work / "gh").chmod(0o755)
        self.calls = self.work / "gh-calls"
        self.tags = self.work / "tags"
        self.tags.write_text("")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("GIT_")}
        self.env.update(
            PATH=f"{self.work}{os.pathsep}{os.environ['PATH']}",
            GH_CALLS=str(self.calls), TAGS=str(self.tags), REPO="o/r",
            GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, check=True,
            capture_output=True, text=True).stdout.strip()

    def commit(self, version, note="x"):
        """Commit a manifest at `version`; `note` changes another line."""
        path = self.repo / MANIFEST
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{{\n "version": "{version}",\n "n": "{note}"\n}}\n')
        self.git("add", MANIFEST)
        self.git("commit", "-q", "--allow-empty", "-m", version)
        return self.git("rev-parse", "HEAD")

    def release(self, sha, repo=None, **env):
        """Run the script; return its exit code and the tags it created."""
        self.calls.write_text("")
        run = subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=repo or self.repo,
            capture_output=True, env=dict(self.env, SHA=sha, **env))
        created = [tuple(part.split("=", 1)[1] for part in call.split()
                         if part.startswith(("ref=", "sha=")))
                   for call in self.calls.read_text().splitlines()
                   if "POST" in call]
        return run.returncode, created

    def test_release_in_the_middle_of_a_push_is_tagged(self):
        """The tag goes on the commit that changed the version, not on later
        commits of the same push, even ones that edit the manifest."""
        self.commit("0.9.0")
        released = self.commit("0.10.0")
        head = self.commit("0.10.0", note="later")
        self.assertEqual(self.release(head),
                         (0, [("refs/tags/v0.10.0", released)]))

    def test_release_through_a_merge_commit_tags_the_merge(self):
        """Only main's first-parent history counts, so a merged branch's
        release is tagged on the merge."""
        self.commit("0.1.0")
        self.git("checkout", "-q", "-b", "side")
        self.commit("0.2.0")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        merge = self.git("rev-parse", "HEAD")
        self.assertEqual(self.release(merge),
                         (0, [("refs/tags/v0.2.0", merge)]))

    def test_earlier_failed_run_is_made_good(self):
        """A create that fails fails the run, and the next push still tags the
        release commit."""
        self.commit("0.1.0")
        released = self.commit("0.2.0")
        self.assertNotEqual(self.release(released, FAKE_POST="1")[0], 0)
        later = self.commit("0.2.0", note="later")
        self.assertEqual(self.release(later),
                         (0, [("refs/tags/v0.2.0", released)]))

    def test_reverted_release_tags_nothing(self):
        """A revert goes back to a version that has its tag."""
        self.commit("0.1.0")
        self.tags.write_text("v0.1.0\nv0.2.0\n")
        self.commit("0.2.0")
        self.assertEqual(self.release(self.commit("0.1.0")), (0, []))

    def test_unrelated_push_tags_an_untagged_version_on_its_release(self):
        """While a version has no tag, a push that does not touch the manifest
        tags the release commit."""
        self.commit("0.1.0")
        released = self.commit("0.2.0")
        (self.repo / "other").write_text("x")
        self.git("add", "other")
        self.git("commit", "-q", "-m", "other")
        self.assertEqual(self.release(self.git("rev-parse", "HEAD")),
                         (0, [("refs/tags/v0.2.0", released)]))

    def test_shallow_checkout_fails_without_tagging(self):
        """A shallow history would name its oldest commit as the release, so
        the run fails."""
        self.commit("0.1.0")
        head = self.commit("0.1.0", note="later")
        shallow = self.work / "shallow"
        self.git("clone", "-q", "--depth=1", self.repo.as_uri(), str(shallow))
        code, created = self.release(head, repo=shallow)
        self.assertNotEqual(code, 0)
        self.assertEqual(created, [])

    def test_tag_made_by_another_run_is_success(self):
        """A create refused because the tag appeared meanwhile succeeds."""
        head = self.commit("0.1.0")
        code, _ = self.release(head, FAKE_POST="1", FAKE_RACE="v0.1.0")
        self.assertEqual(code, 0)


class Workflow(unittest.TestCase):
    def test_checkout_fetches_the_whole_history(self):
        """The release commit can be any age, so the workflow asks for all
        history."""
        workflow = SCRIPT.parent.parent / ".github/workflows/tag-release.yml"
        self.assertIn("fetch-depth: 0", workflow.read_text())


if __name__ == "__main__":
    unittest.main()
