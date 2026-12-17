"""Tests for land_stack.py with `gh` and `git` stubbed through `run`: no
repo and no network. The last test walks a two-layer stack end to end."""
import contextlib
import io
import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import land_stack as ls  # noqa: E402

REPO = "o/r"


def pr(number, head, base, merged=False, state="open", body=""):
    return {"number": number, "title": f"feat: layer {number}", "state": state,
            "merged": merged, "head": {"ref": head}, "base": {"ref": base},
            "body": body}


class Stub:
    """Answers the calls `land_stack` makes from a small model of GitHub."""

    def __init__(self, prs, trees=("T1", "T1"), differing=()):
        self.prs, self.trees, self.differing = prs, trees, differing
        self.calls = []

    def __call__(self, cmd, cwd=None):
        self.calls.append(cmd)
        if cmd[:2] == ["gh", "api"]:
            path = cmd[2]
            if path.endswith("/pulls?state=open&per_page=100"):
                return json.dumps([p for p in self.prs if p["state"] == "open"])
            number = int(path.rsplit("/", 1)[1])
            return json.dumps(next(p for p in self.prs if p["number"] == number))
        if cmd[:2] == ["git", "fetch"]:
            return ""
        if cmd[:2] == ["git", "rev-parse"]:
            return self.trees[1 if cmd[2].startswith("FETCH_HEAD") else 0] + "\n"
        if cmd[:2] == ["git", "diff"]:
            return "".join(f + "\n" for f in self.differing)
        raise AssertionError(cmd)


def main(stub, *argv):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(ls, "run", stub), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ls.main(["--repo", REPO, "--pr", "1", "--checkout", ".", *argv])
    return code, out.getvalue(), err.getvalue()


def stack(next_base="main", **kw):
    return Stub([pr(1, "claude/1-a", "main", merged=True, state="closed"),
                 pr(2, "claude/2-b", next_base,
                    body="Closes #2\n\nStacked on #1")], **kw)


class LandStackTest(unittest.TestCase):
    def test_merged_pr_is_reported_merged(self):
        code, out, _ = main(stack())
        self.assertEqual(code, 0)
        self.assertIn("PR #1: merged", out)

    def test_not_yet_merged_exits_non_zero_with_a_message(self):
        stub = Stub([pr(1, "claude/1-a", "main")])
        code, out, err = main(stub)
        self.assertEqual(code, 1)
        self.assertIn("PR #1 is not merged yet", err)
        self.assertNotIn("Next PR", out)

    def test_next_layer_retargeted_prints_pr_and_base(self):
        code, out, _ = main(stack())
        self.assertEqual(code, 0)
        self.assertIn("Next PR: #2 feat: layer 2", out)
        self.assertIn("Base: main (retargeted)", out)

    def test_next_layer_still_on_merged_branch_is_not_ready(self):
        code, out, err = main(stack(next_base="claude/1-a"))
        self.assertEqual(code, 1)
        self.assertIn("not retargeted", err)

    def test_tree_match(self):
        code, out, _ = main(stack(trees=("T1", "T1")))
        self.assertEqual(code, 0)
        self.assertIn("tree matches", out)

    def test_tree_mismatch_lists_files_and_exits_non_zero(self):
        stub = stack(trees=("T1", "T2"), differing=("a.py", "b/c.py"))
        code, out, err = main(stub)
        self.assertEqual(code, 1)
        self.assertIn("tree differs", out + err)
        self.assertIn("a.py", out + err)
        self.assertIn("b/c.py", out + err)

    def test_last_layer_has_no_next_pr(self):
        stub = Stub([pr(1, "claude/1-a", "main", merged=True, state="closed")])
        code, out, _ = main(stub)
        self.assertEqual(code, 0)
        self.assertIn("No next PR", out)

    def test_two_layer_stack_end_to_end(self):
        """Bottom PR merged, GitHub retargeted the top one to main, trees equal:
        the report names the next PR, its base and the tree result, and
        nothing is merged or pushed."""
        stub = stack()
        code, out, _ = main(stub)
        self.assertEqual(code, 0)
        for line in ("PR #1: merged", "Next PR: #2", "Base: main",
                     "tree matches"):
            self.assertIn(line, out)
        for cmd in stub.calls:
            self.assertNotIn("merge", cmd[:3])
            self.assertNotIn("push", cmd[:2])
            self.assertNotIn("--force", cmd)


if __name__ == "__main__":
    unittest.main()
