"""Runs the two commands for a single PR in scratch repositories."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "testing"))
from scratch_repos import SKILLS, ScratchRepoTest  # noqa: E402

BRANCH = "claude/7-x"
REBASE = "git rebase origin/<base>"
PUSH = "git push --force-with-lease --force-if-includes origin <head>"


class RebaseAndPushTest(ScratchRepoTest):
    def setUp(self):
        super().setUp()
        self.git("switch", "-qc", BRANCH)
        self.commit("one")
        self.commit("two")
        self.git("push", "-q", "origin", BRANCH)
        self.others_push("main")
        self.git("fetch", "-q", "origin")
        self.push = PUSH.replace("<head>", BRANCH).split()

    def rebase_and_push(self):
        self.run_command(*REBASE.replace("<base>", "main").split())
        return self.run_command(*self.push)

    def test_the_skill_gives_these_commands(self):
        """The commands run here are the ones in the skill's text."""
        text = (SKILLS / "rebase-prs/SKILL.md").read_text()
        self.assertIn(f"`{REBASE}`, then `{PUSH}`", text)

    def test_moves_the_commits_onto_the_base(self):
        """The PR sits on the new base with its commits as they were."""
        done = self.rebase_and_push()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.pushed(BRANCH), self.tip(BRANCH))
        self.assert_kept("origin/main", BRANCH)
        self.assertEqual(self.log(f"origin/main..{BRANCH}"),
                         ["feat: two", "feat: one"])

    def test_keeps_a_commit_it_never_fetched(self):
        """The lease refuses the push when the remote branch has moved."""
        theirs = self.others_push(BRANCH)
        done = self.rebase_and_push()
        self.assert_kept(theirs, BRANCH, self.origin)
        self.assertNotEqual(done.returncode, 0)

    def test_keeps_a_commit_it_fetched_and_did_not_take(self):
        """A fetch after the last look moves the lease too, and the push is
        refused since the branch never held that commit."""
        theirs = self.others_push(BRANCH)
        self.git("fetch", "-q", "origin")
        done = self.rebase_and_push()
        self.assert_kept(theirs, BRANCH, self.origin)
        self.assertNotEqual(done.returncode, 0)

    def test_needs_the_lease(self):
        """With a plain force, the push drops a commit never fetched."""
        self.push = [part for part in self.push if "--force" not in part]
        self.push.insert(2, "--force")
        with self.assertRaisesRegex(AssertionError, "work lost"):
            self.test_keeps_a_commit_it_never_fetched()

    def test_needs_force_if_includes(self):
        """Without it, the push drops a commit fetched and not taken."""
        self.push.remove("--force-if-includes")
        with self.assertRaisesRegex(AssertionError, "work lost"):
            self.test_keeps_a_commit_it_fetched_and_did_not_take()


if __name__ == "__main__":
    unittest.main()
