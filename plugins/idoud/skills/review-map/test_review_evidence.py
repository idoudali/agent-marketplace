"""Tests for review_evidence.py: naming tests for nextest, picking the
tests to run, reading coverage and mutants, and the test-first commits."""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import review_evidence as ev  # noqa: E402
import review_map as rm  # noqa: E402
from test_review_map import commit, git  # noqa: E402


def git_repo(root: str, commits: list[dict[str, str]]) -> list[str]:
    """A git repo at `root` with one commit per dict of file contents, in
    order; returns their shas."""
    git(root, "init", "-q")
    return [commit(root, files) for files in commits]


class FakeRuns:
    """Stands in for review_evidence._run: records each command and exits
    with `code`. With `lcov`, a `report` command exits 0 and writes it to
    its `--output-path`."""
    def __init__(self, code: int, lcov: str | None = None):
        self.code, self.lcov = code, lcov
        self.commands: list = []

    def __call__(self, cmd, cwd, env=None):
        self.commands.append(cmd)
        if self.lcov is not None and "report" in cmd:
            with open(cmd[cmd.index("--output-path") + 1], "w") as fh:
                fh.write(self.lcov)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, self.code, "", "")


def patched_runs(code: int, lcov: str | None = None):
    """Context in which every command review_evidence runs exits `code`
    (a report writes `lcov`, when given); it yields the FakeRuns that
    records them."""
    return mock.patch.object(ev, "_run", FakeRuns(code, lcov))


class NamingTest(unittest.TestCase):
    def test_filter_for_an_example_names_its_binary(self):
        """A test in `examples/x.rs` is kept to binary `x`, like one in
        `tests/x.rs`."""
        self.assertEqual(ev.nextest_filter("examples/demo.rs", "t"),
                         "binary(=demo) & test(/^t(::|$)/)")

    def test_filter_selects_one_test(self):
        """The filter names the test by its full path, and its binary for
        an integration test."""
        self.assertEqual(ev.nextest_filter("src/a/tests.rs", "works"),
                         "test(/^a::tests::works(::|$)/)")
        self.assertEqual(ev.nextest_filter("tests/cli.rs", "runs"),
                         "binary(=cli) & test(/^runs(::|$)/)")

    def test_filter_matches_generated_cases(self):
        """`#[rstest]` with `#[case]` and `#[test_case]` name their tests
        `<fn>::<case>`: the filter matches each case and the bare name,
        and no test whose name only starts the same."""
        found = re.search(r"/(.*)/", ev.nextest_filter(
            "src/foo/tests.rs", "parses"))
        assert found
        rx = re.compile(found.group(1))
        for name in ("foo::tests::parses::case_1",
                     "foo::tests::parses::test_case_1_one",
                     "foo::tests::parses"):
            self.assertTrue(rx.search(name), name)
        self.assertFalse(rx.search("foo::tests::parses_more"))

    def test_filter_for_a_bin_test_names_the_binary(self):
        """A unit test in `src/bin/tool.rs` runs in binary `tool` under its
        module path from there, not under `bin::tool`."""
        self.assertEqual(ev.nextest_filter("src/bin/tool.rs", "tests::x"),
                         "binary(=tool) & test(/^tests::x(::|$)/)")

    def test_crate_terms_keep_a_test_to_its_crate_and_target(self):
        """A test is kept to the package of the nearest `Cargo.toml`, and
        a `src/` file to the one target that can hold it: `lib.rs` itself
        or a crate without `main.rs` is the lib (the proc-macro for a
        proc-macro crate), `main.rs` itself or a crate without `lib.rs` the
        bin. With both roots, or outside `src/`, only the package is known;
        with no package, nothing is."""
        ws = '[workspace]\nmembers = ["crates/*"]\n'
        files = {
            "Cargo.toml": ws,
            "crates/a/Cargo.toml": '[package]\nauthors = ["x"]\nname = "a"\n',
            "crates/a/src/lib.rs": "mod x;\n",
            "crates/m/Cargo.toml": '[package]\nname = "m"\n[lib]\nproc-macro = true\n',
            "crates/m/src/lib.rs": "mod x;\n",
            "crates/t/Cargo.toml": '[package]\nname = "t"\n',
            "crates/t/src/main.rs": "mod cli;\n",
            "crates/b/Cargo.toml": '[package]\nname = "b"\n',
            "crates/b/src/lib.rs": "mod x;\n", "crates/b/src/main.rs": "fn main() {}\n",
        }
        cases = {
            "crates/a/src/x/tests.rs": ["package(=a)", "kind(lib)"],
            "crates/m/src/x.rs": ["package(=m)", "kind(proc-macro)"],
            "crates/t/src/cli/tests.rs": ["package(=t)", "kind(bin)"],
            "crates/b/src/lib.rs": ["package(=b)", "kind(lib)"],
            "crates/b/src/main.rs": ["package(=b)", "kind(bin)"],
            "crates/b/src/x.rs": ["package(=b)"],
            "crates/b/src/bin/tool.rs": ["package(=b)"],
            "crates/b/tests/cli.rs": ["package(=b)"],
            "src/lib.rs": [],
        }
        with mock.patch.object(rm, "show",
                               lambda repo, rev, path: files.get(path, "")):
            for path, terms in cases.items():
                self.assertEqual(ev.crate_terms(".", "h", path), terms, path)
        self.assertEqual(
            ev.nextest_filter("crates/a/src/x/tests.rs", "t",
                              ["package(=a)", "kind(lib)"]),
            "package(=a) & kind(lib) & test(/^x::tests::t(::|$)/)")

    def test_crate_terms_stop_at_a_cargo_toml_whose_name_is_not_read(self):
        """A member `Cargo.toml` whose name `package_name` cannot read
        (`name = 'a'`) gives no package term, not the name of the root
        package above it."""
        files = {
            "Cargo.toml": '[package]\nname = "app"\n[workspace]\n'
                          'members = ["crates/*"]\n',
            "crates/a/Cargo.toml": "[package]\nname = 'a'\n",
            "crates/a/src/lib.rs": "mod x;\n",
        }
        with mock.patch.object(rm, "show",
                               lambda repo, rev, path: files.get(path, "")):
            self.assertEqual(ev.crate_terms(".", "h", "crates/a/src/lib.rs"),
                             [])

    def test_paired_test_files(self):
        """`foo.rs` is tested in `foo/tests.rs`; `mod.rs` in `tests.rs`
        beside it; both may have inline tests."""
        self.assertEqual(ev.paired_test_files("src/cache.rs"),
                         ["src/cache/tests.rs", "src/cache.rs"])
        self.assertEqual(ev.paired_test_files("src/cli/mod.rs"),
                         ["src/cli/tests.rs", "src/cli/mod.rs"])


class SelectTest(unittest.TestCase):
    def test_pr_tests_come_first_and_the_cap_holds(self):
        """The PR's own tests are picked before the unit tests of the
        changed code, removed tests are not run, at most `limit` are
        returned, and each filter keeps its test to its crate."""
        m = {"head": "h", "tests": [
                {"status": "added", "path": "src/a/tests.rs", "name": "new",
                 "doc": "New.", "line": 3},
                {"status": "removed", "path": "src/a/tests.rs", "name": "old",
                 "doc": "", "line": None}],
             "code": [{"path": "src/a.rs", "status": "M"}]}
        files = {"src/a/tests.rs": "#[test]\nfn new() {}\n#[test]\nfn other() {}\n",
                 "Cargo.toml": '[package]\nname = "a"\n', "src/lib.rs": "mod a;\n"}
        with mock.patch.object(rm, "show",
                               lambda repo, rev, path: files.get(path, "")):
            picked = ev.select_tests(m, ".", [], 10)
            capped = ev.select_tests(m, ".", [], 1)
        self.assertEqual([(p["name"], p["reason"]) for p in picked],
                         [("new", "changed by the PR"),
                          ("other", "unit tests of src/a.rs")])
        self.assertEqual(picked[0]["filter"],
                         "package(=a) & kind(lib) & "
                         "test(/^a::tests::new(::|$)/)")
        self.assertEqual(len(capped), 1)

    def test_the_cap_is_shared_round_robin_across_the_changed_files(self):
        """Under the cap, the PR's own tests all come first; then the
        changed code files take one unit test each in turn, each in its
        file's order, so a later file's tests are not crowded out by an
        earlier file's; the `--also` files share what is left the same
        way."""
        m = {"head": "h", "tests": [
                {"status": "added", "path": "src/b/tests.rs", "name": "new",
                 "doc": "", "line": 1},
                {"status": "edited", "path": "src/a/tests.rs", "name": "a1",
                 "doc": "", "line": 1}],
             "code": [{"path": "src/a.rs", "status": "M"},
                      {"path": "src/b.rs", "status": "M"}]}
        files = {"src/a/tests.rs": "".join(
                     f"#[test]\nfn {n}() {{}}\n"
                     for n in ("a1", "a2", "a3", "a4")),
                 "src/b/tests.rs": "".join(
                     f"#[test]\nfn {n}() {{}}\n" for n in ("new", "b1", "b2")),
                 "tests/x.rs": "#[test]\nfn x1() {}\n#[test]\nfn x2() {}\n",
                 "tests/y.rs": "#[test]\nfn y1() {}\n",
                 "Cargo.toml": '[package]\nname = "a"\n',
                 "src/lib.rs": "mod a;\nmod b;\n"}
        listed = "\n".join(sorted(files))
        with mock.patch.object(rm, "show",
                               lambda repo, rev, path: files.get(path, "")), \
                mock.patch.object(rm, "git", lambda *args: listed):
            picked = ev.select_tests(m, ".", ["tests/*.rs"], 9)
            capped = ev.select_tests(m, ".", ["tests/*.rs"], 4)
        self.assertEqual([p["name"] for p in picked],
                         ["new", "a1", "a2", "b1", "a3", "b2", "a4",
                          "x1", "y1"])
        self.assertEqual([p["name"] for p in capped],
                         ["new", "a1", "a2", "b1"])

    def test_a_test_file_two_changed_files_share_takes_one_turn(self):
        """`lib.rs` and `main.rs` both pair with `src/tests.rs`; its tests
        take the turns of the first file that lists them only, so
        `main.rs`'s own inline test still gets a place under the cap."""
        m = {"head": "h", "tests": [],
             "code": [{"path": "src/lib.rs", "status": "M"},
                      {"path": "src/main.rs", "status": "M"}]}
        files = {"src/tests.rs": "".join(
                     f"#[test]\nfn {n}() {{}}\n" for n in ("s1", "s2", "s3")),
                 "src/main.rs": "mod tests {\n#[test]\nfn m1() {}\n}\n",
                 "src/lib.rs": "mod tests;\n",
                 "Cargo.toml": '[package]\nname = "a"\n'}
        with mock.patch.object(rm, "show",
                               lambda repo, rev, path: files.get(path, "")):
            capped = ev.select_tests(m, ".", [], 3)
        self.assertEqual([p["name"] for p in capped],
                         ["s1", "tests::m1", "s2"])


LCOV = """SF:/repo/src/a.rs
DA:1,0
DA:2,3
DA:4,0
end_of_record
SF:/repo/src/b.rs
DA:7,1
end_of_record
"""


class CoverageTest(unittest.TestCase):
    def test_lcov_gives_covered_and_instrumented_lines(self):
        """Paths become repo-relative; a zero count is instrumented but not
        covered."""
        got = ev.parse_lcov(LCOV, "/repo")
        self.assertEqual(got["src/a.rs"], ({2}, {1, 2, 4}))
        self.assertEqual(got["src/b.rs"], ({7}, {7}))

    def test_attribution_and_uncovered_lines(self):
        """Each test covers the changed lines it ran; changed lines no test
        ran are uncovered, and a line no report instruments is never
        listed."""
        changed = {"src/a.rs": {2, 3, 4}}
        runs: dict[str, dict] = {"t::one": {"src/a.rs": ({2}, {2, 4})},
                                 "t::two": {"src/a.rs": (set(), {2, 4})}}
        got = ev.attribute(changed, runs, changed)
        self.assertEqual(got["covers"], {"t::one": {"src/a.rs": [2]},
                                         "t::two": {}})
        self.assertEqual(got["uncovered"], {"src/a.rs": [4]})

    def test_file_in_no_report_is_not_measured(self):
        """A changed file that no coverage report lists (a build script, a
        feature-gated module) is not measured: it is named as such, and
        the all-clear is not given."""
        changed = {"src/a.rs": {2}, "build.rs": {3}}
        got = ev.attribute(changed, {"t": {"src/a.rs": ({2}, {2})}}, changed)
        self.assertEqual((got["uncovered"], got["unmeasured"]),
                         ({}, ["build.rs"]))
        m = evidence_map({"covers": {"src/a.rs": [2]}},
                         {"selected": [{}], "errors": {}, **got})
        for out in (rm.render_html(m), rm.render_md(m)):
            self.assertIn("build.rs", out)
            self.assertIn(rm.NOT_MEASURED, out)
            self.assertNotIn(rm.ALL_RUN, out)

    def test_no_run_leaves_uncovered_unknown(self):
        """With no coverage report at all, no line is known to be
        instrumented, so the uncovered lines are unknown (None), not an
        empty list that reads as fully covered."""
        got = ev.attribute({"src/a.rs": {2}}, {}, {"src/a.rs": {2}})
        self.assertIsNone(got["uncovered"])
        self.assertIsNone(got["unmeasured"])

    def test_filter_that_matches_nothing_did_not_run(self):
        """A test whose filter selects nothing (nextest exit 4 under
        `--no-tests=fail`) is an error "no test matched", not a run that
        covered no changed line."""
        sel = [{"path": "src/a/tests.rs", "name": "n", "filter": "f"}]
        m = {"head": "h", "code": [{"path": "src/a.rs", "added": [2],
                                     "hunks": []}]}
        with mock.patch.object(rm, "git", lambda repo, *args: "h"), \
                patched_runs(ev.NO_TESTS_RUN) as runs:
            got = ev.run_coverage(".", m, sel, [], [], lambda msg: None)
        self.assertIn("--no-tests=fail", runs.commands[1])
        self.assertEqual(got["errors"][ev.test_key(sel[0])]["reason"],
                         "no test matched")
        self.assertIsNone(got["uncovered"])

    def test_a_test_that_fails_at_the_head_ran(self):
        """A selected test that fails (nextest exit 100) is listed as
        failing, not as a test that did not run, and its coverage counts;
        its row reads "fails at the head", never "did not run"."""
        sel = [{"path": "src/a/tests.rs", "name": "n", "filter": "f"}]
        m = {"head": "h", "code": [{"path": "src/a.rs", "added": [2],
                                    "hunks": [{"header": "@@", "lines": [
                                        ["+", None, 2, "x"]]}]}]}
        with mock.patch.object(rm, "git", lambda repo, *args: "/repo"), \
                patched_runs(ev.TESTS_FAILED, LCOV):
            got = ev.run_coverage("/repo", {**m, "head": "/repo"}, sel, [], [],
                                  lambda msg: None)
        key = ev.test_key(sel[0])
        self.assertEqual(got["errors"], {})
        self.assertEqual(list(got["failed"]), [key])
        self.assertEqual(got["covers"][key], {"src/a.rs": [2]})
        row = {"status": "added", "path": "src/a/tests.rs", "name": "n",
               "line": 1, "doc": "", "link": None,
               "covers": got["covers"][key], "error": None, "fails": True}
        page = evidence_map(row, {k: v for k, v in got.items()
                                  if k != "covers"})
        for out in (rm.render_html(page), rm.render_md(page)):
            self.assertIn("fails at the head", out)
            self.assertNotIn("did not run", out)

    def test_no_run_leaves_every_shown_line_unmeasured(self):
        """With no coverage report at all, each shown file's line states are
        unknown (None), never an empty dict that reads as no line run."""
        got = ev.attribute({"src/a.rs": {2}}, {}, {"src/a.rs": {1, 2}})
        self.assertEqual(got["line_coverage"], {"src/a.rs": None})

    def test_file_in_no_report_has_unknown_line_states(self):
        """When some test produced a report, a file no report lists (a build
        script, a feature-gated module) still has unknown line states
        (None), so it reads "lines not measured" and not "0 of 0"; a file
        a report lists whose changed lines are all uninstrumented keeps an
        empty dict."""
        changed = {"build.rs": {3}, "src/a.rs": {2}, "src/b.rs": {5}}
        runs = {"t": {"src/a.rs": ({2}, {2}), "src/b.rs": (set(), {9})}}
        got = ev.attribute(changed, runs, changed)
        self.assertEqual(got["line_coverage"], {
            "build.rs": None,
            "src/a.rs": {"2": {"state": "tested", "tests": ["t"]}},
            "src/b.rs": {}})
        self.assertEqual(got["unmeasured"], ["build.rs"])
        code = [{"path": p, "added": sorted(v)} for p, v in changed.items()]
        rm.add_line_coverage(code, got["line_coverage"])
        self.assertEqual([rm._tested_count(f) for f in code],
                         [rm.LINES_NOT_MEASURED, "1 of 1 changed lines tested",
                          "0 of 0 changed lines tested"])

    def test_a_test_that_did_not_run_runs_no_line(self):
        """A selected test whose run failed is an error and is named on no
        line, even when an earlier test's report is still on disk."""
        def fake_run(cmd, cwd, env=None):
            if "nextest" in cmd:
                return subprocess.CompletedProcess(
                    cmd, 101 if cmd[-1] == "broken" else 0, "", "")
            if "report" in cmd:
                out = cmd[cmd.index("--output-path") + 1]
                with open(out, "w", encoding="utf-8") as fh:
                    fh.write("SF:src/a.rs\nDA:2,1\nDA:3,0\nend_of_record\n")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        sel = [{"path": "src/a/tests.rs", "name": "ok", "filter": "ok"},
               {"path": "src/a/tests.rs", "name": "bad", "filter": "broken"}]
        m = {"head": "h", "code": [{"path": "src/a.rs", "added": [2, 3],
                                    "hunks": [{"header": "@@", "lines": [
                                        ["+", None, 2, "a"],
                                        ["+", None, 3, "b"]]}]}]}
        with mock.patch.object(rm, "git", lambda repo, *args: "h"), \
                mock.patch.object(ev, "_run", fake_run):
            got = ev.run_coverage(".", m, sel, [], [], lambda msg: None)
        self.assertEqual(got["errors"]["src/a/tests.rs::bad"]["reason"],
                         "does not build")
        self.assertEqual(got["line_coverage"], {"src/a.rs": {
            "2": {"state": "tested", "tests": ["src/a/tests.rs::ok"]},
            "3": {"state": "untested", "tests": []}}})

    def test_shown_lines_get_a_state_and_changed_outputs_keep_their_meaning(self):
        """Every head line the diff shows is tested (with the tests that ran
        it) or untested when a report instruments it, and absent otherwise;
        a context line never enters `covers` or `uncovered`."""
        changed = {"src/a.rs": {3}}
        shown = {"src/a.rs": {1, 2, 3, 4}}
        runs = {"t::one": {"src/a.rs": ({2, 3}, {2, 3, 4})},
                "t::two": {"src/a.rs": ({3}, {2, 3, 4})}}
        got = ev.attribute(changed, runs, shown)
        self.assertEqual(got["line_coverage"], {"src/a.rs": {
            "2": {"state": "tested", "tests": ["t::one"]},
            "3": {"state": "tested", "tests": ["t::one", "t::two"]},
            "4": {"state": "untested", "tests": []}}})
        self.assertEqual(got["covers"], {"t::one": {"src/a.rs": [3]},
                                         "t::two": {"src/a.rs": [3]}})
        self.assertEqual(got["uncovered"], {})

    def test_head_lines_are_added_and_context_lines(self):
        """The head lines a diff shows are its added and context lines; a
        removed line has no head number."""
        hunks = [{"header": "@@", "lines": [[" ", 1, 1, "a"], ["-", 2, None, "b"],
                                            ["+", None, 2, "c"]]}]
        self.assertEqual(ev.head_lines(hunks), {1, 2})


class TestFirstTest(unittest.TestCase):
    def test_only_leading_test_commits_count(self):
        """The leading run of commits that touch only test files ends at the
        first commit that touches code."""
        commits = [("c1", ["src/a/tests.rs"]), ("c2", ["src/a.rs"]),
                   ("c3", ["src/b/tests.rs"])]
        self.assertEqual(ev.leading_test_commits(commits, ["**/tests.rs"]),
                         ["c1"])
        self.assertEqual(ev.leading_test_commits(commits[1:], ["**/tests.rs"]),
                         [])


TEST_FILE = "#[test]\n#[ignore]\nfn new() { assert!(crate::f()); }\n"
CODE_BEFORE = "pub fn f() -> bool { false }\n"
CODE_AFTER = "pub fn f() -> bool { true }\n"


class TestFirstRunTest(unittest.TestCase):
    def run_test_first(self, commits, code):
        """test_first on a repo built from `commits` (the first is the
        base), with every nextest run exiting `code`."""
        with tempfile.TemporaryDirectory() as root:
            shas = git_repo(root, commits)
            m = {"base": shas[0], "head": shas[-1],
                 "test_paths": ["**/tests.rs"]}
            with patched_runs(code) as runs:
                got = ev.test_first(root, m, [], [], lambda msg: None)
        return shas, got, runs

    def test_runs_the_tests_the_leading_commits_add(self):
        """The tests the leading test-only commits add run at the last of
        those commits, ignored ones included, each kept to its crate; a
        test the base already has does not run."""
        shas, got, runs = self.run_test_first(
            [{"src/a.rs": CODE_BEFORE, "src/lib.rs": "mod a;\n",
              "Cargo.toml": '[package]\nname = "a"\n',
              "src/b/tests.rs": "#[test]\nfn old() {}\n"},
             {"src/a/tests.rs": TEST_FILE,
              "src/b/tests.rs": "#[test]\nfn old() { let _x = 1; }\n"},
             {"src/a.rs": CODE_AFTER}], 100)
        self.assertEqual(got["commit"], shas[1])
        self.assertEqual(got["results"], [
            {"path": "src/a/tests.rs", "name": "new", "outcome": "fails",
             "ignored": True, "log": None}])
        self.assertEqual(runs.commands[0][-2:],
                         ["-E", "package(=a) & kind(lib) & "
                                "test(/^a::tests::new(::|$)/)"])
        self.assertIn("--run-ignored", runs.commands[0])

    def test_filter_that_matches_nothing_is_not_a_failed_check(self):
        """At the test-first commit, a test no filter selects reads "did
        not run: no test matched", not a pass or a fail."""
        shas, got, runs = self.run_test_first(
            [{"src/a.rs": CODE_BEFORE}, {"src/a/tests.rs": TEST_FILE},
             {"src/a.rs": CODE_AFTER}], ev.NO_TESTS_RUN)
        self.assertEqual(got["commit"], shas[1])
        self.assertEqual([r["outcome"] for r in got["results"]],
                         ["no test matched"])
        self.assertIn("--no-tests=fail", runs.commands[0])
        self.assertEqual(rm._outcome_class(got["results"][0]["outcome"]), "")
        self.assertIn("did not run: no test matched",
                      rm.render_md({**evidence_map({}),
                                    "test_first": got}))

    def test_a_tests_only_pr_has_no_before(self):
        """When every commit of the PR changes only tests, there is no
        commit before the change: nothing runs, and the note says why."""
        _, got, runs = self.run_test_first(
            [{"src/a.rs": CODE_AFTER}, {"src/a/tests.rs": TEST_FILE}], 0)
        self.assertIsNone(got["commit"])
        self.assertEqual(got["results"], [])
        self.assertIn("every commit of the PR changes only tests", got["note"])
        self.assertEqual(runs.commands, [])


class MutantsTest(unittest.TestCase):
    def test_missed_mutants_map_to_changed_functions(self):
        """Survivors in changed files are kept with the function they are
        in; survivors elsewhere are dropped."""
        text = ("src/a.rs:5:9: replace f -> bool with true\n"
                "src/zz.rs:1: replace g with ()\n")
        self.assertEqual(ev.parse_missed(text)[1],
                         {"path": "src/zz.rs", "line": 1, "mutant": "replace g with ()"})
        m = {"code": [{"path": "src/a.rs", "spans": [("f", 3, 8)]}]}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "missed.txt"), "w") as fh:
                fh.write(text)
            got = ev.mutants(d, m)
        self.assertEqual(got, [{"path": "src/a.rs", "line": 5, "function": "f",
                                "mutant": "replace f -> bool with true"}])


# The key of the one test row of `evidence_map`, and of another test.
ROW_KEY = "src/a/tests.rs::n"
OTHER_KEY = "src/a/tests.rs::x"


def evidence_map(test: dict, coverage: dict | None = None) -> dict:
    """A map with one test row (its key is ROW_KEY) and, when given, a
    coverage result."""
    m: dict = {"title": "t", "pr_url": None, "base": "a" * 40, "head": "b" * 40,
               "test_paths": [], "code": [], "test_files": [], "snapshots": [],
               "tests": [{"status": "added", "path": "src/a/tests.rs",
                          "name": "n", "line": 1, "doc": "D.", "link": None,
                          **test}]}
    if coverage is not None:
        m["coverage"] = coverage
    return m


class AddEvidenceTest(unittest.TestCase):
    def test_coverage_joins_each_run_to_its_row(self):
        """Coverage and errors reach the row of the test they belong to;
        an unchanged test that runs changed lines or fails at the head
        becomes a "runs the change" row, and one that ran nothing adds no
        row."""
        row = {"status": "added", "path": "src/a/tests.rs", "name": "new",
               "line": 1, "doc": "", "link": None}
        failed = {**row, "name": "broken"}
        m: dict = {"pr_url": None, "code": [], "tests": [row, failed]}
        old = {"path": "src/a/tests.rs", "name": "old", "line": 9, "doc": "",
               "reason": "unit tests of src/a.rs"}
        quiet = {**old, "name": "quiet"}
        broken = {**old, "name": "broken_old"}
        selected = [row, failed, old, quiet, broken]
        result = {"selected": selected, "uncovered": {}, "line_coverage": {},
                  "covers": {ev.test_key(row): {"src/a.rs": [2]},
                             ev.test_key(old): {"src/a.rs": [3]},
                             ev.test_key(quiet): {},
                             ev.test_key(broken): {}},
                  "errors": {ev.test_key(failed): {"reason": "exit 101",
                                                   "log": ""}},
                  "failed": {ev.test_key(broken): {"log": ""}}}
        with mock.patch.object(ev, "select_tests", lambda *args: selected), \
                mock.patch.object(ev, "run_coverage", lambda *args: result):
            rm.add_evidence(m, types.SimpleNamespace(
                runner="", cargo_args="", coverage=True, also=None,
                max_tests=40, repo=".", test_first=False, mutants=None))
        got = {t["name"]: (t["status"], t["covers"], t.get("error"),
                           t["fails"]) for t in m["tests"]}
        self.assertEqual(got, {
            "new": ("added", {"src/a.rs": [2]}, None, False),
            "broken": ("added", {}, "exit 101", False),
            "old": ("runs the change", {"src/a.rs": [3]}, None, False),
            "broken_old": ("runs the change", {}, None, True)})


class EvidencePageTest(unittest.TestCase):
    def test_covers_column_and_evidence_section(self):
        """With coverage, each row shows the changed lines it covers, and
        the Evidence section lists the uncovered ones."""
        m = evidence_map({"covers": {"src/a.rs": [3, 4, 5, 9]}},
                         {"selected": [{}], "errors": {},
                          "uncovered": {"src/a.rs": [7]}})
        page = rm.render_html(m)
        self.assertIn("Covers changed lines", page)
        self.assertIn("3–5, 9", page)
        self.assertIn("Changed lines no selected test runs", page)
        md = rm.render_md(m)
        self.assertIn("### Changed lines no selected test runs", md)
        self.assertIn("- `src/a.rs` 7", md)

    def test_failed_runs_never_read_as_covered(self):
        """When no selected test produced coverage, the page and the
        Markdown say nothing is known and that the test did not run; the
        all-clear sentence and "no changed line" appear in neither."""
        m = evidence_map({"covers": {}, "error": "exit 101"},
                         {"selected": [{}], "uncovered": None,
                          "errors": {ROW_KEY: {
                              "reason": "exit 101", "log": ""}}})
        for out in (rm.render_html(m), rm.render_md(m)):
            self.assertIn(rm.NOTHING_RAN, out)
            self.assertIn("did not run: exit 101", out)
            self.assertIn("0 tests run one at a time under coverage, "
                          "1 did not run.", out)
            self.assertNotIn(rm.ALL_RUN, out)
            self.assertNotIn("no changed line", out)

    def test_markdown_evidence_matches_the_page(self):
        """The Markdown gives each evidence part a heading, as the page
        does: the test-first note when there is no test-first commit, the
        mutants under their own heading, and the empty mutants state."""
        m = evidence_map({})
        m["test_first"] = {"commit": None, "results": [],
                           "note": "the PR does not start with a commit "
                                   "that changes only tests"}
        m["mutants"] = []
        md = rm.render_md(m)
        for text in ("## 3. Evidence", "### Before the change",
                     "The PR does not start with a commit that changes only "
                     "tests.", "### Mutants no test caught", rm.NO_MUTANTS):
            self.assertIn(text, md)
        m["mutants"] = [{"path": "src/a.rs", "line": 5, "function": "f",
                         "mutant": "replace f -> bool with true"}]
        self.assertIn("### Mutants no test caught\n\n- `src/a.rs:5` in `f`: "
                      "replace f -> bool with true", rm.render_md(m))

    def test_markdown_and_page_give_the_same_parts(self):
        """With every evidence state at once (uncovered lines, a failing
        and a not-run test, test-first results, mutants), the Markdown has
        one heading for each heading of the page, in the same order."""
        m = evidence_map({"covers": {}, "fails": True},
                         {"selected": [{}, {}], "uncovered": {"src/a.rs": [7]},
                          "failed": {ROW_KEY: {"log": ""}},
                          "errors": {OTHER_KEY: {
                              "reason": "no test matched", "log": ""}}})
        m["test_first"] = {"commit": "c" * 40, "note": None, "results": [
            {"path": "p", "name": "t", "outcome": "fails", "ignored": False}]}
        m["mutants"] = []
        page = re.findall(r"<h3>(.*?)</h3>", rm.render_html(m))
        md = re.findall(r"^### (.*)$", rm.render_md(m), re.M)
        self.assertEqual(md, page)
        self.assertEqual(len(page), 5)

    def test_all_clear_only_after_a_run(self):
        """The all-clear sentence appears, on the page and in the
        Markdown, when a selected test ran and left no changed line
        uncovered."""
        m = evidence_map({"covers": {"src/a.rs": [3]}},
                         {"selected": [{}], "errors": {}, "uncovered": {}})
        for out in (rm.render_html(m), rm.render_md(m)):
            self.assertIn(rm.ALL_RUN, out)
            self.assertNotIn(rm.NOTHING_RAN, out)


if __name__ == "__main__":
    unittest.main()
