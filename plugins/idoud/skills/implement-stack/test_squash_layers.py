"""Runs `squash_layers.sh` in scratch repositories."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "testing"))
from scratch_repos import ScratchRepoTest  # noqa: E402

READY = {"claude/1-a": "11", "claude/2-b": "12", "claude/3-c": "13"}
ABOVE = ["claude/4-d", "claude/5-e"]  # the layers that are not squashed
LAYERS = [*READY, *ABOVE]


class SquashLayersTest(ScratchRepoTest):
    """Five layers of two commits each, with the lower three ready."""

    script = "implement-stack/squash_layers.sh"

    def setUp(self):
        super().setUp()
        messages = self.top / "messages"
        messages.mkdir()
        for layer in LAYERS:
            self.git("switch", "-qc", layer)
            self.commit(f"{layer[-1]}1")
            self.commit(f"{layer[-1]}2")
            name = layer.replace("/", "-")
            (messages / f"{name}.txt").write_text(f"feat: all of {layer}\n")
        self.git("push", "-q", "origin", *LAYERS)
        (self.top / "stack").write_text(" ".join(LAYERS))
        self.old = {layer: self.tip(layer) for layer in LAYERS}
        self.review(dict.fromkeys(READY.values(), "verified"))
        self.args = ["--repo", "o/r", "--base", "main",
                     "--messages", str(messages)]
        for layer in ABOVE:
            self.args += ["--above", layer]
        self.args += [f"{layer}:{pr}" for layer, pr in READY.items()]

    def assert_untouched(self):
        self.assertEqual({x: self.tip(x) for x in LAYERS}, self.old)
        self.assertEqual(self.comments(), [])

    def test_squashes_each_layer_and_moves_the_ones_above(self):
        """Each ready layer is one commit on the one below, the layers above
        keep their commits, no file changes, and each PR's comment names the
        commits that were its own."""
        below = ["main", *LAYERS]
        notes = [[pr, " ".join(self.log(f"{below[n]}..{layer}", "%h"))]
                 for n, (layer, pr) in enumerate(READY.items())]
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout)
        for n, layer in enumerate(LAYERS):
            self.assertEqual(
                self.log(f"{below[n]}..{layer}"),
                [f"feat: all of {layer}"] if layer in READY
                else [f"feat: {layer[-1]}2", f"feat: {layer[-1]}1"])
            self.assert_kept(below[n], layer)
            self.git("diff", "--exit-code", self.old[layer], layer)
            self.assertEqual(self.pushed(layer), self.tip(layer))
        self.assertEqual([[pr, note.partition("Replaced: ")[2]]
                          for pr, note in self.comments()], notes)

    def test_keeps_a_commit_pushed_before_it(self):
        """A commit this clone lacks stops the script before it rewrites."""
        theirs = self.others_push("claude/2-b")
        done = self.run_script()
        self.assert_kept(theirs, "claude/2-b", self.origin)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("has commits claude/2-b lacks", done.stdout)
        self.assert_untouched()

    def test_keeps_a_commit_pushed_during_it(self):
        """A commit that arrives while the layers move stops the push."""
        theirs = self.others_commit("claude/2-b")
        hook = self.work / ".git/hooks/post-rewrite"
        hook.write_text(f"#!/bin/sh\ngit --git-dir={self.origin} update-ref "
                        f"refs/heads/claude/2-b {theirs}\n")
        hook.chmod(0o755)
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assert_kept(theirs, "claude/2-b", self.origin)

    def test_runs_from_a_squashed_layer_too(self):
        """It does not matter which layer is checked out at the start."""
        self.git("switch", "-q", "claude/2-b")
        self.test_squashes_each_layer_and_moves_the_ones_above()

    def test_checks_a_layer_above_too(self):
        """The push moves that layer, so a commit on it alone stops it."""
        theirs = self.others_push(ABOVE[0])
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assert_kept(theirs, ABOVE[0], self.origin)
        self.assert_untouched()

    def test_keeps_a_backup_of_each_squashed_layer(self):
        """Each squashed layer's commits stay on its backup branch."""
        self.run_script()
        for layer in READY:
            self.assert_kept(self.old[layer], f"{layer}-before-squash")

    def test_stops_at_the_backup_of_an_earlier_run(self):
        """A backup that is left stops the script before it rewrites."""
        backup = "claude/3-c-before-squash"
        self.git("branch", backup, "main")
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.tip(backup), self.tip("main"))
        self.assert_untouched()

    def test_stops_at_an_open_finding_of_any_layer(self):
        """One PR that is not ready stops the script for all of them, unless
        the owner said to go on with that PR."""
        self.review({"11": "verified", "12": "verified",
                     "13": "waiting on owner (Q1)"})
        for more in ([], ["--owner-skips-record", "12"]):
            with self.subTest(more):
                self.args = [*more, *self.args]
                self.assertNotEqual(self.run_script().returncode, 0)
                self.assert_untouched()
        self.args = ["--owner-skips-record", "13", *self.args]
        self.assertEqual(self.run_script().returncode, 0)

    def test_squashes_a_whole_stack(self):
        """With no layer above, the highest squashed one is the top."""
        (self.top / "stack").write_text(" ".join(READY))
        for _ in ABOVE:
            at = self.args.index("--above")
            del self.args[at:at + 2]
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.log("main..claude/3-c"), [
            f"feat: all of {layer}" for layer in reversed(READY)])
        self.assertEqual(len(self.comments()), 3)

    def test_stops_without_a_message_or_a_pr(self):
        """A layer with no message file, or given without its PR, stops the
        script before it rewrites."""
        for args in (self.args + [f"{ABOVE[0]}x:14"], self.args + [ABOVE[0]],
                     self.args + ["claude/3-c:abc1"]):
            with self.subTest(args[-1]):
                self.args = args
                self.assertNotEqual(self.run_script().returncode, 0)
                self.assert_untouched()

    def test_needs_the_ancestor_check(self):
        """Without it, the push drops the commits pushed before the script."""
        self.assert_guards(
            self.test_keeps_a_commit_pushed_before_it,
            'git merge-base --is-ancestor "origin/$layer" "$layer"', "true")

    def test_needs_the_backup(self):
        """Without it, a layer's own commits are on no branch."""
        self.assert_guards(self.test_keeps_a_backup_of_each_squashed_layer,
                           'git branch "$layer-before-squash" "$layer"\n')


if __name__ == "__main__":
    unittest.main()
