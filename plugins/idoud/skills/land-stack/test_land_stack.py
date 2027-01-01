"""Tests for land_stack.py with `gh` and `git` stubbed at `subprocess.run`: no
repo and no network. The last test walks a two-layer stack end to end."""
import contextlib
import io
import json
import pathlib
import subprocess
import sys
import unittest
from unittest import mock
from urllib import parse

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import land_stack as ls  # noqa: E402

REPO = "o/r"
MERGED_SHA = "m1"
MERGED_AT = "2026-01-02T10:00:00Z"


def pr(number, head, base, merged=False, state="open", body="", mergeable="clean"):
    return {"number": number, "title": f"feat: layer {number}", "state": state,
            "merged": merged, "head": {"ref": head, "sha": f"s{number}"},
            "base": {"ref": base}, "body": body, "mergeable_state": mergeable}


class Stub:
    """Answers the calls `land_stack` makes from a small model of GitHub."""

    def __init__(self, prs, trees=("T1", "T1"), differing=(), commits=None,
                 missing_ref=False, gh_fails=False, retargets=None,
                 states=None):
        self.prs, self.trees, self.differing = prs, trees, differing
        self.commits = commits or {}
        self.states = states or []  # successive mergeable_state reads of PR 2
        self.retargets = retargets or {}  # PR number -> base_ref_changed times
        self.missing_ref, self.gh_fails = missing_ref, gh_fails
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        try:
            return subprocess.CompletedProcess(cmd, 0, self.answer(cmd), "")
        except subprocess.CalledProcessError as error:
            return subprocess.CompletedProcess(
                cmd, error.returncode, "", error.stderr)

    def answer(self, cmd):
        if cmd[:2] == ["gh", "api"]:
            if self.gh_fails:
                raise subprocess.CalledProcessError(1, cmd, stderr="HTTP 404")
            path, _, query = cmd[-1].partition("?")
            asked = dict(parse.parse_qsl(query))

            def page(items):
                size = int(asked["per_page"])
                start = (int(asked["page"]) - 1) * size
                return json.dumps(items[start:start + size])

            if path.endswith("/pulls"):
                assert asked["state"] == "open", cmd
                return page([p for p in self.prs if p["state"] == "open"])
            if path.endswith("/commits"):
                number = int(path.split("/")[-2])
                return page([{"sha": s} for s in self.commits.get(number, [])])
            if path.endswith("/timeline"):
                number = int(path.split("/")[-2])
                return page([{"event": "base_ref_changed", "created_at": t}
                             for t in self.retargets.get(number, [])])
            assert not query, cmd
            number = int(path.rsplit("/", 1)[1])
            if number == 2 and self.states:
                state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
                self.prs[1]["mergeable_state"] = state
            return json.dumps(next(p for p in self.prs if p["number"] == number))
        if cmd[:2] == ["git", "fetch"]:
            return ""
        if cmd[:2] == ["git", "rev-parse"]:
            fetched = cmd[-1].startswith("FETCH_HEAD")
            if self.missing_ref and not fetched:
                raise subprocess.CalledProcessError(128, cmd, stderr="unknown revision")
            return self.trees[1 if fetched else 0] + "\n"
        if cmd[:2] == ["git", "diff"]:
            return "".join(f + "\n" for f in self.differing)
        raise AssertionError(cmd)


def main(stub, *argv):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch("subprocess.run", stub), \
            mock.patch.object(ls.github, "PER_PAGE", 1), \
            mock.patch.object(ls.time, "sleep"), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ls.main(["--repo", REPO, "--pr", "1", "--checkout", ".", *argv])
    return code, out.getvalue(), err.getvalue()


def bottom():
    p = pr(1, "claude/1-a", "main", merged=True, state="closed")
    p["head"]["sha"] = MERGED_SHA
    p["merged_at"] = MERGED_AT
    return p


def stack(next_base="main", body="Closes #2\n\nStacked on #1", **kw):
    return Stub([bottom(), pr(2, "claude/2-b", next_base, body=body,
                              mergeable=kw.pop("mergeable", "clean"))], **kw)


class LandStackTest(unittest.TestCase):
    def test_merged_pr_is_reported_merged(self):
        code, out, _ = main(stack())
        self.assertEqual(code, ls.OK)
        self.assertIn("PR #1: merged", out)

    def test_not_yet_merged_exits_non_zero_with_a_message(self):
        code, out, err = main(Stub([pr(1, "claude/1-a", "main")]))
        self.assertEqual(code, ls.NOT_MERGED)
        self.assertIn("PR #1 is not merged yet", err)
        self.assertNotIn("Next PR", out)

    def test_next_layer_retargeted_prints_pr_and_base(self):
        code, out, _ = main(stack())
        self.assertEqual(code, ls.OK)
        self.assertIn("Next PR: #2 feat: layer 2", out)
        self.assertIn("Base: main (retargeted)", out)

    def test_next_layer_still_on_merged_branch_is_not_ready(self):
        code, _, err = main(stack(next_base="claude/1-a"))
        self.assertEqual(code, ls.NOT_RETARGETED)
        self.assertIn("not retargeted", err)

    def test_base_that_is_neither_merged_branch_nor_default_is_not_retargeted(self):
        code, out, err = main(stack(next_base="claude/other"))
        self.assertEqual(code, ls.NOT_RETARGETED)
        self.assertNotIn("(retargeted)", out)
        self.assertIn("main", err)

    def test_retargeted_layer_without_the_marker_is_found_by_its_commits(self):
        stub = stack(body="Closes #2", commits={2: ["x", MERGED_SHA, "s2"]})
        code, out, _ = main(stub)
        self.assertEqual(code, ls.OK)
        self.assertIn("Next PR: #2", out)

    def test_squash_rebased_layer_without_marker_is_found_by_its_retarget(self):
        """The squash merge's rebase removed the merged head sha from the next
        layer; GitHub's base_ref_changed event, at or after the merge, finds it."""
        stub = stack(body="Closes #2", commits={2: ["s2"]},
                     retargets={2: ["2026-01-02T10:00:01Z"]})
        code, out, _ = main(stub)
        self.assertEqual(code, ls.OK)
        self.assertIn("Next PR: #2", out)

    def test_retarget_before_the_merge_does_not_match(self):
        stub = stack(body="Closes #2", commits={2: ["s2"]},
                     retargets={2: ["2026-01-01T10:00:00Z"]})
        code, _, _ = main(stub)
        self.assertEqual(code, ls.NEXT_PR)

    def test_open_prs_but_none_match_is_not_a_finished_stack(self):
        code, out, err = main(stack(body="Closes #2", commits={2: ["s2"]}))
        self.assertEqual(code, ls.NEXT_PR)
        self.assertNotIn("stack is done", out + err)
        self.assertIn("no open PR", err)

    def test_marker_for_a_longer_number_does_not_match(self):
        code, _, _ = main(stack(body="Stacked on #12", commits={2: ["s2"]}))
        self.assertEqual(code, ls.NEXT_PR)

    def test_no_open_pr_means_the_stack_is_done(self):
        code, out, _ = main(Stub([bottom()]))
        self.assertEqual(code, ls.OK)
        self.assertIn("No next PR", out)

    def test_open_prs_are_read_past_the_first_page(self):
        """The stub serves the matching PR on page two."""
        stub = Stub([bottom(), pr(5, "unrelated", "main"),
                     pr(2, "claude/2-b", "main", body="Stacked on #1")])
        code, out, _ = main(stub)
        self.assertEqual(code, ls.OK)
        self.assertIn("Next PR: #2", out)

    def test_two_matches_are_listed_not_chosen(self):
        stub = Stub([bottom(), pr(2, "claude/2-b", "main", body="Stacked on #1"),
                     pr(3, "claude/3-c", "main", body="Stacked on #1")])
        code, out, err = main(stub)
        self.assertEqual(code, ls.NEXT_PR)
        self.assertIn("#2", out + err)
        self.assertIn("#3", out + err)
        self.assertNotIn("Tree:", out)

    def test_conflicting_next_pr_is_reported(self):
        code, out, err = main(stack(mergeable="dirty"))
        self.assertEqual(code, ls.CONFLICT)
        self.assertIn("conflict", err)
        self.assertNotIn("Tree:", out)

    def test_unknown_mergeable_state_is_retried_until_computed(self):
        code, out, _ = main(stack(states=["unknown", "unknown", "clean"]))
        self.assertEqual(code, ls.OK)
        self.assertIn("Mergeable: clean", out)

    def test_state_that_stays_unknown_is_reported_not_treated_as_clean(self):
        code, out, err = main(stack(states=["unknown"]))
        self.assertEqual(code, ls.UNKNOWN_STATE)
        self.assertIn("run it again", err)
        self.assertNotIn("Tree:", out)

    def test_tree_match_prints_the_move_command_without_running_it(self):
        stub = stack(trees=("T1", "T1"))
        code, out, _ = main(stub)
        self.assertEqual(code, ls.OK)
        self.assertIn("tree matches", out)
        self.assertIn("git reset --hard origin/claude/2-b", out)
        self.assertFalse([c for c in stub.calls if "reset" in c])

    def test_tree_mismatch_lists_files_and_exits_non_zero(self):
        stub = stack(trees=("T1", "T2"), differing=("a.py", "b/c.py"))
        code, out, err = main(stub)
        self.assertEqual(code, ls.TREE_DIFFERS)
        self.assertIn("tree differs", out)
        self.assertIn("a.py", out)
        self.assertIn("b/c.py", out)
        self.assertNotIn("git reset", out)

    def test_missing_local_ref_is_a_message_not_a_traceback(self):
        code, _, err = main(stack(missing_ref=True))
        self.assertEqual(code, ls.CALL_FAILED)
        self.assertIn("--local-ref", err)
        self.assertNotIn("Traceback", err)

    def test_failing_gh_call_is_a_message_not_a_traceback(self):
        code, _, err = main(stack(gh_fails=True))
        self.assertEqual(code, ls.CALL_FAILED)
        self.assertIn("gh api", err)
        self.assertIn("HTTP 404", err)

    def test_two_layer_stack_end_to_end(self):
        """Bottom PR merged, GitHub retargeted the top one to main, trees equal:
        the report names the next PR, its base and the tree result, and
        nothing is merged or pushed."""
        stub = stack()
        code, out, _ = main(stub)
        self.assertEqual(code, ls.OK)
        for line in ("PR #1: merged", "Next PR: #2", "Base: main",
                     "tree matches"):
            self.assertIn(line, out)
        for cmd in stub.calls:
            self.assertNotIn("merge", cmd[:3])
            self.assertNotIn("push", cmd[:2])
            self.assertNotIn("--force", cmd)


class TimeoutTest(unittest.TestCase):
    def land(self, hung):
        """(exit code, stderr, limit of each call) when the command that
        starts with `hung` runs over its limit; other calls answer."""
        stub, limits = stack(), {}

        def fake(cmd, **kwargs):
            limits[" ".join(cmd[:2])] = kwargs.get("timeout")
            if cmd[:2] == hung:
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            return stub(cmd)

        err = io.StringIO()
        with mock.patch("subprocess.run", fake), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            code = ls.main(["--repo", REPO, "--pr", "1"])
        return code, err.getvalue(), limits

    def test_hung_gh_call_fails_the_run(self):
        """A `gh` call over its 30 s limit exits 1 and names the command."""
        code, err, limits = self.land(["gh", "api"])
        self.assertEqual((code, limits["gh api"]), (ls.CALL_FAILED, 30))
        self.assertIn("gh api repos/o/r/pulls/1", err)

    def test_hung_fetch_fails_the_run(self):
        """A `git fetch` over its 120 s limit exits 1 and names the
        command; local git calls have no limit."""
        code, err, limits = self.land(["git", "fetch"])
        self.assertEqual((code, limits["git fetch"]), (ls.CALL_FAILED, 120))
        self.assertIn("git fetch origin pull/2/head", err)
        code, _, limits = self.land([])
        self.assertEqual((code, limits["git rev-parse"]), (ls.OK, None))


if __name__ == "__main__":
    unittest.main()
