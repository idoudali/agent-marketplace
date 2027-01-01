#!/usr/bin/env python3
"""Tests for the dependency loop check, against fake API data."""
import contextlib
import io
import subprocess
import unittest
from unittest import mock

import check_links as links

ROOT = "https://api.github.com/repos/"


def ref(name):
    """`1` is issue 1 of o/r; `x/y#1` names another repo."""
    name = str(name)
    return name if "#" in name else f"o/r#{name}"


class Fake:
    """Issues served by REST path, two to a page."""

    def __init__(self, parents=None, blocked=None, closed=()):
        self.parents = {ref(k): ref(v) for k, v in (parents or {}).items()}
        self.blocked = {ref(k): [ref(b) for b in v]
                        for k, v in (blocked or {}).items()}
        self.closed = {ref(k) for k in closed}
        self.failing = None
        self.calls = []

    def issue(self, key):
        repo, number = key.split("#")
        # GitHub updates an issue object's counts and parent URL after its
        # lists, so the fake always gives the values from before the links.
        return {"number": int(number), "repository_url": ROOT + repo,
                "state": "closed" if key in self.closed else "open",
                "sub_issues_summary": {"total": 0},
                "issue_dependencies_summary": {"blocked_by": 0}}

    def __call__(self, path):
        self.calls.append(path)
        if self.failing and self.failing in path:
            raise links.github.ApiError("boom", 500)
        route, _, query = path.partition("?")
        _, owner, name, _, number, *rest = route.split("/")
        key = f"{owner}/{name}#{number}"
        if not rest:
            return self.issue(key)
        if rest == ["parent"]:
            if key not in self.parents:
                raise links.github.ApiError("Not Found", 404)
            return self.issue(self.parents[key])
        if rest == ["sub_issues"]:
            found = [c for c, p in self.parents.items() if p == key]
        else:
            found = self.blocked.get(key, [])
        page = int(query.rpartition("=")[2])
        return [self.issue(k) for k in found[(page - 1) * 2:page * 2]]


def run(fake, number=1):
    out = io.StringIO()
    with mock.patch.object(links.github, "get", fake), \
            mock.patch.object(links.github, "PER_PAGE", 2), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = links.main([str(number), "--repo", "o/r"])
    return code, out.getvalue()


# Each case: the checked issue, the links, and for each loop found the links
# the line says to remove, as (blocked, blocker).
LOOPS: dict[str, tuple[int, dict, list]] = {
    "blocked by own sub-issue": (
        1, {"parents": {2: 1}, "blocked": {1: [2]}}, [[(1, 2)]]),
    "blocked by two of its own sub-issues": (
        1, {"parents": {2: 1, 3: 1}, "blocked": {1: [2, 3]}},
        [[(1, 2)], [(1, 3)]]),
    "blocked by a sub-issue of a sub-issue": (
        1, {"parents": {2: 1, 3: 2}, "blocked": {1: [3]}}, [[(1, 3)]]),
    "one link, reached by two ways": (
        1, {"parents": {2: 1, 3: 2}, "blocked": {1: [2]}}, [[(1, 2)]]),
    "blocked by own parent, on a longer loop": (
        1, {"parents": {2: 1}, "blocked": {1: [3], 3: [2], 2: [1]}},
        [[(2, 1)], [(3, 2), (1, 3)]]),
    "blocked by own parent": (
        2, {"parents": {2: 1}, "blocked": {2: [1]}}, [[(2, 1)]]),
    "across two epics, from the early one": (
        1, {"parents": {2: 1, 4: 3}, "blocked": {2: [4], 3: [1]}},
        [[(2, 4), (3, 1)]]),
    "across two epics, from the sub-issue": (
        2, {"parents": {2: 1, 4: 3}, "blocked": {2: [4], 3: [1]}},
        [[(2, 4), (3, 1)]]),
    "through a grandparent": (
        3, {"parents": {2: 1, 3: 2}, "blocked": {1: [4], 4: [3]}},
        [[(4, 3), (1, 4)]]),
    "an open grandparent above a closed parent": (
        3, {"parents": {2: 1, 3: 2}, "blocked": {1: [4], 4: [3]},
            "closed": [2]}, [[(4, 3), (1, 4)]]),
    "two issues block each other": (
        1, {"blocked": {1: [2], 2: [1]}}, [[(2, 1), (1, 2)]]),
    "in another repo, past the first page": (
        1, {"blocked": {1: [5, 6, "x/y#2"], "x/y#2": [1]}},
        [[("x/y#2", 1), (1, "x/y#2")]]),
    "a parent in another repo": (
        1, {"parents": {1: "x/y#9"}, "blocked": {"x/y#9": [1]}},
        [[("x/y#9", 1)]]),
    "a sub-issue past the first page": (
        1, {"parents": {2: 1, 3: 1, 4: 1}, "blocked": {4: [1]}}, [[(4, 1)]]),
}
CLEAN: dict[str, dict] = {
    "no links": {},
    "a chain": {"blocked": {1: [2], 2: [3], 3: [4]}},
    "sub-issues that block each other": {
        "parents": {2: 1, 3: 1, 4: 1}, "blocked": {3: [2], 4: [3, 2]}},
    "epics in order": {
        "parents": {2: 1, 4: 3}, "blocked": {3: [1], 4: [2]}},
    "a closed blocker": {"blocked": {1: [2], 2: [1]}, "closed": [2]},
    "a closed parent's old link": {
        "parents": {3: 1}, "blocked": {1: [4], 4: [3]}, "closed": [1]},
    "a closed issue's old link to its own sub-issue": {
        "parents": {2: 1}, "blocked": {1: [2]}, "closed": [1]},
    "a closed sub-issue": {
        "parents": {2: 1}, "blocked": {2: [1]}, "closed": [2]},
}


class LoopTest(unittest.TestCase):
    def test_loops(self):
        """Each loop exits 3 with one line naming the links to remove."""
        for name, (number, graph, expected) in LOOPS.items():
            with self.subTest(name):
                code, out = run(Fake(**graph), number)
                self.assertEqual(code, links.LOOP, out)
                lines = out.splitlines()
                self.assertEqual(len(lines), len(expected), out)
                for line, wanted in zip(lines, expected):
                    named = line.partition(" (")[0]
                    self.assertEqual(
                        sorted(named.split(": ", 1)[1].split(" or ")),
                        sorted(f"{ref(a)} blocked by {ref(b)}"
                               for a, b in wanted), line)

    def test_clean(self):
        """A plan with no loop exits 0."""
        for name, graph in CLEAN.items():
            with self.subTest(name):
                self.assertEqual(run(Fake(**graph))[0], 0)

    def test_stale_counts_hide_no_loop(self):
        """Counts of 0 and no parent URL beside lists that hold a loop
        still exit 3."""
        fake = Fake(parents={2: 1}, blocked={1: [2]})
        self.assertEqual(fake.issue("o/r#1")["sub_issues_summary"],
                         {"total": 0})
        self.assertEqual(run(fake)[0], links.LOOP)

    def test_nothing_is_read_twice(self):
        """Each list is read once, and a listed sub-issue's parent is not
        asked for."""
        fake = Fake(parents={2: 1}, blocked={2: [3], 1: [3]})
        self.assertEqual(run(fake)[0], 0)
        self.assertEqual(len(fake.calls), len(set(fake.calls)), fake.calls)
        self.assertNotIn("repos/o/r/issues/2/parent", fake.calls)


class ErrorTest(unittest.TestCase):
    def test_api_error_in_each_call(self):
        """An API error exits 4, whichever call raised it."""
        for part in ("issues/2", "/parent", "/sub_issues", "/blocked_by"):
            fake = Fake(parents={2: 1, 4: 2}, blocked={1: [3]})
            fake.failing = part
            code, out = run(fake, 2)
            self.assertEqual(code, links.FAILED, part)
            self.assertIn("boom", out)

    def test_gh_failures_are_api_errors(self):
        """A failed or missing `gh`, or a reply that is not JSON, raises."""
        for patch in (
                {"return_value": subprocess.CompletedProcess(
                    [], 1, "", "gh: Not Found (HTTP 404)")},
                {"return_value": subprocess.CompletedProcess([], 0, "<", "")},
                {"side_effect": FileNotFoundError("gh")}):
            with mock.patch("subprocess.run", **patch):
                self.assertRaises(links.github.ApiError,
                                  links.github.get, "repos/o/r")

    def test_hung_gh_call_exits_as_not_checked(self):
        """A `gh` call over its 30 s limit exits 4 and names the command."""
        limits = []

        def hang(cmd, **kwargs):
            limits.append(kwargs.get("timeout"))
            raise subprocess.TimeoutExpired(cmd, 30)

        out = io.StringIO()
        with mock.patch("subprocess.run", hang), \
                contextlib.redirect_stderr(out):
            code = links.main(["1", "--repo", "o/r"])
        self.assertEqual((code, limits), (links.FAILED, [30]))
        self.assertIn("gh api repos/o/r/issues/1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
