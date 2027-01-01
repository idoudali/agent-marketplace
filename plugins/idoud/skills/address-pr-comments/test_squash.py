"""Runs `squash.sh` in scratch repositories."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "testing"))
from scratch_repos import ScratchRepoTest  # noqa: E402

BRANCH, BACKUP = "claude/7-x", "claude/7-x-before-squash"


class SquashTest(ScratchRepoTest):
    script = "address-pr-comments/squash.sh"

    def setUp(self):
        super().setUp()
        self.git("switch", "-qc", BRANCH)
        self.commit("one")
        self.commit("two")
        self.git("push", "-q", "origin", BRANCH)
        self.old = self.tip(BRANCH)
        self.review({"7": "fixed 1a2b3c4"})
        message = self.top / "message"
        message.write_text("feat: all\n")
        self.args = ["--repo", "o/r", "--pr", "7", "--head", BRANCH,
                     "--base", "main", "--message", str(message)]

    def push_during_the_squash(self):
        """Someone pushes after the script's checks and before its push."""
        sha = self.others_commit(BRANCH)
        self.hook("post-commit", f"git --git-dir='{self.origin}' "
                  f"update-ref refs/heads/{BRANCH} {sha}")
        return sha

    def hook(self, name, command):
        hook = self.work / ".git/hooks" / name
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\n{command}\n")
        hook.chmod(0o755)

    def assert_untouched(self):
        self.assertEqual(self.tip(BRANCH), self.old)
        self.assertEqual(self.comments(), [])

    def test_squashes_and_pushes(self):
        """The PR is one commit with the message and the same files, and a
        comment names the commits it replaced."""
        replaced = " ".join(self.log(f"main..{BRANCH}", "%h"))
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.log(f"main..{BRANCH}"), ["feat: all"])
        self.assertEqual(self.pushed(BRANCH), self.tip(BRANCH))
        self.git("diff", "--exit-code", self.old, BRANCH)
        [[pr, note]] = self.comments()
        self.assertEqual(pr, "7")
        self.assertIn(f"Replaced: {replaced}", note)

    def test_keeps_a_commit_pushed_before_it(self):
        """A commit this clone lacks stops the script before it rewrites."""
        theirs = self.others_push(BRANCH)
        done = self.run_script()
        self.assert_kept(theirs, BRANCH, self.origin)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("has commits this branch lacks", done.stdout)
        self.assert_untouched()

    def test_keeps_a_commit_pushed_during_it(self):
        """The lease refuses the push when someone pushed after the check."""
        theirs = self.push_during_the_squash()
        done = self.run_script()
        self.assert_kept(theirs, BRANCH, self.origin)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.comments(), [])

    def test_a_refused_push_can_be_undone(self):
        """The backup brings the commits back, as the skill says to do."""
        self.push_during_the_squash()
        self.run_script()
        self.run_command("git", "reset", "--soft", BACKUP)
        self.assert_kept(self.old, BRANCH)
        self.assert_untouched()

    def test_stops_when_a_hook_changes_the_files(self):
        """Files that a commit hook changed, which nobody reviewed, are not
        pushed."""
        self.hook("pre-commit", "echo changed > one && git add one")
        done = self.run_script()
        self.assertEqual(self.pushed(BRANCH), self.old,
                         "work lost: other files were pushed")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.comments(), [])

    def test_stops_at_the_backup_of_an_earlier_run(self):
        """A second run keeps the first one's backup."""
        self.git("branch", BACKUP, "main")
        done = self.run_script()
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.tip(BACKUP), self.tip("main"))
        self.assert_untouched()

    def test_stops_at_an_open_finding(self):
        """An open row of the review record stops the script at once, unless
        the owner said to go on."""
        self.review({"7": "open"})
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assert_untouched()
        self.args.append("--owner-skips-record")
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.log(f"main..{BRANCH}"), ["feat: all"])

    def test_the_owner_does_not_skip_a_failed_call(self):
        """Without an answer from GitHub, nobody knows what is skipped."""
        self.program("gh", "false")
        self.args.append("--owner-skips-record")
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assert_untouched()

    def test_stops_without_a_value_or_a_message(self):
        """A missing argument, a message file that is not there and an unknown
        option exit 2 before anything runs."""
        for args in (self.args[2:], [*self.args[:-1], "gone"],
                     [*self.args, "--force"], self.args[:-1]):
            with self.subTest(args):
                self.args = args
                self.assertEqual(self.run_script().returncode, 2)
                self.assert_untouched()

    def test_needs_the_ancestor_check(self):
        """Without it, the push drops a commit pushed before the script."""
        self.assert_guards(self.test_keeps_a_commit_pushed_before_it,
                           'git merge-base --is-ancestor "$pushed" HEAD',
                           "true")

    def test_needs_the_lease(self):
        """With a plain force, the push drops a commit pushed during it."""
        self.assert_guards(self.test_keeps_a_commit_pushed_during_it,
                           '--force-with-lease="$head:$pushed"', "--force")

    def test_needs_the_check_of_the_files(self):
        """Without it, the files a hook changed are pushed."""
        self.assert_guards(self.test_stops_when_a_hook_changes_the_files,
                           'git diff --exit-code --stat "$backup" HEAD\n')

    def test_needs_the_backup(self):
        """Without it, a refused push leaves the branch without its commits."""
        self.assert_guards(self.test_a_refused_push_can_be_undone,
                           'git branch "$backup"\n')


if __name__ == "__main__":
    unittest.main()
