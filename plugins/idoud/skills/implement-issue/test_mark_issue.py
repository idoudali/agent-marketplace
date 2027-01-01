"""Runs `mark_issue.sh` in scratch repositories."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "testing"))
from scratch_repos import ScratchRepoTest  # noqa: E402

BRANCH = "claude/7-x"


class MarkTest(ScratchRepoTest):
    script = "implement-issue/mark_issue.sh"

    def setUp(self):
        super().setUp()
        self.args = ["--issue", "7", "--branch", BRANCH,
                     "--agent", "claude@box", "--from", "origin/main"]

    def test_marks_the_issue(self):
        """The branch is on the remote with one commit that changes no file
        and names the issue and the agent."""
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.git("fetch", "-q", "origin")
        [subject] = self.log(f"origin/main..origin/{BRANCH}")
        self.assertIn("chore: start #7 (claude@box, ", subject)
        self.git("diff", "--exit-code", "origin/main", f"origin/{BRANCH}")

    def test_leaves_a_branch_that_is_there(self):
        """The mark is refused on a branch someone else has just made, also
        when it has no commit of its own yet."""
        theirs = self.pushed("main")
        self.git("update-ref", f"refs/heads/{BRANCH}", theirs, cwd=self.origin)
        done = self.run_script()
        self.assertEqual(self.pushed(BRANCH), theirs, "work lost: the branch")
        self.assertNotEqual(done.returncode, 0)

    def test_two_marks_in_one_second_differ(self):
        """Of two runs by one agent ID in the same second, the second fails:
        the same commit again would pass as "up to date"."""
        for date in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
            self.env[date] = "2026-01-01T00:00:00Z"
        self.assertEqual(self.run_script().returncode, 0)
        self.assertNotEqual(self.run_script().returncode, 0,
                            "work lost: both runs hold the mark")

    def test_needs_the_time(self):
        """Without it in the message, both runs hold the mark."""
        self.assert_guards(self.test_two_marks_in_one_second_differ,
                           "$(date -u +%Y-%m-%dT%H:%M:%S.%NZ)", "now")

    def test_needs_the_lease(self):
        """Without it, the push takes over the other agent's branch."""
        self.assert_guards(self.test_leaves_a_branch_that_is_there,
                           ' \\\n    --force-with-lease="refs/heads/$branch:"')

    def test_a_heartbeat_adds_to_the_branch(self):
        """A heartbeat puts one empty commit on top of what is pushed, and
        fails on a branch that is not there."""
        beat = [*self.args[:-2], "--heartbeat"]
        self.args, start = beat, self.args
        self.assertNotEqual(self.run_script().returncode, 0)
        self.args = start
        self.run_script()
        mark, self.args = self.pushed(BRANCH), beat
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.pushed(f"{BRANCH}^"), mark)
        self.git("fetch", "-q", "origin")
        self.assertIn("chore: continue #7 (claude@box, ",
                      self.log(f"{mark}..origin/{BRANCH}")[0])
        self.git("diff", "--exit-code", "origin/main", f"origin/{BRANCH}")

    def test_takes_a_start_or_a_heartbeat(self):
        """Both, or neither, exit 2 and push nothing."""
        for args in ([*self.args, "--heartbeat"], self.args[:-2]):
            with self.subTest(args):
                self.args = args
                self.assertEqual(self.run_script().returncode, 2)
        self.assertEqual(self.git("for-each-ref", "refs/heads/claude",
                                  cwd=self.origin), "")

    def test_a_heartbeat_leaves_a_deleted_branch(self):
        """The issue was freed, though this clone still knows the branch."""
        self.run_script()
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "-d", f"refs/heads/{BRANCH}", cwd=self.origin)
        self.args = [*self.args[:-2], "--heartbeat"]
        self.assertNotEqual(self.run_script().returncode, 0)


if __name__ == "__main__":
    unittest.main()
