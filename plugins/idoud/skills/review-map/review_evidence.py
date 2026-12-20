"""Evidence for a review map that needs tests to run: the changed lines
each selected test covers, whether the PR's first tests fail before the
change, and the mutants of the change no test caught. Every part is
opt-in; each runs commands the caller names."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile

import review_map as rm


# --- naming tests the way nextest does --------------------------------------

def nextest_filter(path: str, qual: str, terms=()) -> str:
    """A nextest filterset selecting this test, and the cases that
    `#[rstest]` with `#[case]` or `#[test_case]` generate as a module
    named after it (`parses::case_1`). `terms` (see `crate_terms`) keep
    it to its own crate and target."""
    binary, prefix = rm.module_path(path)
    name = f"{prefix}::{qual}" if prefix else qual
    scope = [f"binary(={binary})"] if binary else []
    return " & ".join([*scope, *terms, f"test(/^{re.escape(name)}(::|$)/)"])


def package_name(toml: str) -> str | None:
    """The `name` of a `Cargo.toml`'s `[package]`; None for a workspace
    root without one."""
    section = None
    for line in toml.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[package]":
            m = re.match(r'name\s*=\s*"([^"]+)"', line)
            if m:
                return m.group(1)
    return None


def crate_terms(repo: str, rev: str, path: str) -> list[str]:
    """The nextest terms that keep a test of `path` to its crate, so the
    same test name in another crate does not run under its row:
    `package(=<name>)` from the nearest `Cargo.toml` above the file, and
    for a file under `src/` but not `src/bin/`, the kind of target that
    holds it when only one can (`lib.rs` or `main.rs` is that file, or the
    other does not exist). Empty when the nearest `Cargo.toml` does not
    name a package."""
    parts = path.split("/")
    for i in range(len(parts) - 1, -1, -1):
        toml = rm.show(repo, rev, "/".join(parts[:i] + ["Cargo.toml"]))
        if toml:
            break
    else:
        return []
    # The nearest Cargo.toml owns the file: a name it does not give must
    # not fall through to an outer package.
    name = package_name(toml)
    if not name:
        return []
    terms = [f"package(={name})"]
    rest = parts[i:]
    if rest[0] != "src" or rest[1:2] == ["bin"]:
        return terms
    lib = "proc-macro" if re.search(r"(?m)^\s*proc-macro\s*=\s*true", toml) \
        else "lib"
    src = "/".join(parts[:i] + ["src"])
    if rest == ["src", "lib.rs"]:
        kind = lib
    elif rest == ["src", "main.rs"]:
        kind = "bin"
    else:
        # An empty or missing root holds no module.
        has_lib = bool(rm.show(repo, rev, f"{src}/lib.rs").strip())
        has_main = bool(rm.show(repo, rev, f"{src}/main.rs").strip())
        kind = lib if has_lib and not has_main else \
            "bin" if has_main and not has_lib else None
    return terms + [f"kind({kind})"] if kind else terms


def test_key(t: dict) -> str:
    """The one identity of a test, `<path>::<name>`, that joins its
    coverage and errors to its row of the map."""
    return f"{t['path']}::{t['name']}"


def paired_test_files(code_path: str) -> list[str]:
    """Where a code file's unit tests live: `foo/tests.rs` for `foo.rs`,
    `tests.rs` beside `mod.rs`, `lib.rs` or `main.rs`, and the file itself
    for an inline `mod tests`."""
    d, _, f = code_path.rpartition("/")
    stem = f.removesuffix(".rs")
    prefix = f"{d}/" if d else ""
    beside = f"{prefix}tests.rs" if stem in ("mod", "lib", "main") \
        else f"{prefix}{stem}/tests.rs"
    return [beside, code_path]


def round_robin(groups: list[list]) -> list:
    """The first item of each group, then the second of each, and so on;
    each group keeps its order, and a used-up group is passed over."""
    return [g[i] for i in range(max(map(len, groups), default=0))
            for g in groups if i < len(g)]


def select_tests(m: dict, repo: str, also: list[str],
                 limit: int) -> list[dict]:
    """The tests worth running against the change, in priority order: the
    PR's own added or edited tests, the unit tests of the changed code
    files, then the tests in files matching `also`. At most `limit`. The
    changed files take one test each in turn, and so do the `also` files,
    so a file with many tests cannot use up the limit before a later
    file gets any. A test two files list takes a turn of the first only."""
    picked: dict[tuple[str, str], tuple[str, str, int]] = {}
    for t in m["tests"]:
        if t["status"] != "removed":
            picked.setdefault((t["path"], t["name"]),
                              ("changed by the PR", t["doc"], t["line"]))

    def tests_in(paths: list[str], reason: str) -> list:
        return [((p, item.qual), (reason, item.doc, item.line))
                for p in paths
                for item in rm.scan_items(rm.show(repo, m["head"], p))
                if item.is_test]

    unit = [tests_in(paired_test_files(f["path"]),
                     f"unit tests of {f['path']}")
            for f in m["code"]
            if f["path"].endswith(".rs") and f["status"] != "D"]
    also_files = []
    if also:
        listed = rm.git(repo, "ls-tree", "-r", "--name-only", m["head"])
        also_files = [tests_in([p], "--also") for p in listed.splitlines()
                      if rm.is_test_path(p, also)]
    for groups in (unit, also_files):
        # A test an earlier pick, or an earlier file's group, already holds
        # does not use this file's turn: a test file two changed files
        # share (`src/tests.rs` for `lib.rs` and `main.rs`) counts once.
        seen = set(picked)
        turns = []
        for g in groups:
            turns.append([t for t in g if t[0] not in seen])
            seen.update(t[0] for t in g)
        for key, value in round_robin(turns):
            picked.setdefault(key, value)
    out = list(picked.items())[:limit]
    terms = {p: crate_terms(repo, m["head"], p)
             for p in {path for (path, _), _ in out}}
    return [{"path": p, "name": n, "reason": r, "doc": doc, "line": line,
             "filter": nextest_filter(p, n, terms[p])}
            for (p, n), (r, doc, line) in out]


# --- coverage --------------------------------------------------------------

# nextest's exit codes, as the one outcome both the coverage run and the
# test-first check give a test. Runs pass `--no-tests=fail`, so a filter
# that selects no test exits NO_TESTS_RUN instead of passing with no
# coverage.
NO_TESTS_RUN = 4
TESTS_FAILED = 100
NEXTEST_OUTCOME = {0: "passes", TESTS_FAILED: "fails", 101: "does not build",
                   NO_TESTS_RUN: "no test matched"}


def nextest_outcome(code: int) -> str:
    """The outcome of a nextest run in plain words; a renderer adds "did
    not run: " to any but passes, fails and does not build."""
    return NEXTEST_OUTCOME.get(code, f"exit {code}")


def parse_lcov(text: str, root: str) -> dict[str, tuple[set, set]]:
    """Map each repo-relative file to (covered lines, instrumented lines)."""
    out: dict[str, tuple[set, set]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("SF:"):
            path = os.path.relpath(line[3:], root) \
                if os.path.isabs(line[3:]) else line[3:]
            current = out.setdefault(path, (set(), set()))
        elif line.startswith("DA:") and current is not None:
            number, count = line[3:].split(",")[:2]
            current[1].add(int(number))
            if int(count) > 0:
                current[0].add(int(number))
    return out


def head_lines(hunks: list) -> set[int]:
    """The head line numbers a diff shows: its added and context lines."""
    return {new for h in hunks for _, _, new, _ in h["lines"] if new}


def attribute(changed: dict[str, set], runs: dict[str, dict],
              shown: dict[str, set]) -> dict:
    """Join per-test coverage with the diff: what changed lines each test
    covers, the changed lines no selected test covers, and the state of
    every line in `shown` (the changed lines and the context around
    them). A line no report instruments (a brace, a comment) is never
    uncovered and gets no state. With no run,
    which lines are instrumented is unknown, so `uncovered` and each
    file's line states are None, never an empty all-clear. `unmeasured`
    lists the changed files no report lists (a build script, a module
    behind a feature the run left off), None with no run; their line
    states are None too, since "0 of 0" would read as nothing to test."""
    ran: dict[str, dict[int, list[str]]] = {p: {} for p in shown}
    instrumented: dict[str, set] = {p: set() for p in shown}
    for key, lcov in runs.items():
        for path, lines in shown.items():
            covered, inst = lcov.get(path, (set(), set()))
            instrumented[path] |= inst & lines
            for n in covered & lines:
                ran[path].setdefault(n, []).append(key)
    covers: dict[str, dict] = {key: {} for key in runs}
    for path, lines in changed.items():
        for n in sorted(ran[path].keys() & lines):
            for key in ran[path][n]:
                covers[key].setdefault(path, []).append(n)
    uncovered = {p: sorted((instrumented[p] & lines) - ran[p].keys())
                 for p, lines in changed.items()}
    reported = {p for lcov in runs.values() for p in lcov}
    return {"covers": covers,
            "uncovered": {p: v for p, v in uncovered.items() if v}
            if runs else None,
            "unmeasured": sorted(p for p, lines in changed.items()
                                 if lines and p not in reported)
            if runs else None,
            "line_coverage": {p: line_states(ran[p], instrumented[p])
                              if p in reported else None for p in shown}}


def line_states(ran: dict[int, list[str]], instrumented: set) -> dict:
    """Each instrumented line's state, keyed by its number as a string so
    the map reads the same in memory and as JSON."""
    return {str(n): {"state": "tested" if n in ran else "untested",
                     "tests": ran.get(n, [])}
            for n in sorted(instrumented | ran.keys())}


def _run(cmd: list[str], cwd: str, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                          text=True)


def run_coverage(repo: str, m: dict, selected: list[dict], runner: list[str],
                 extra: list[str], log) -> dict:
    """Run each selected test alone under cargo-llvm-cov and attribute its
    coverage to the lines the diff shows. A test that fails at the head
    ran: it is listed in `failed`, and its coverage counts. The repo must
    be checked out at head."""
    if rm.git(repo, "rev-parse", "HEAD").strip() != m["head"]:
        raise SystemExit("--coverage runs the tests in --repo, so it must be "
                         "checked out at the head (use a worktree)")
    root = rm.git(repo, "rev-parse", "--show-toplevel").strip()
    rust = [f for f in m["code"] if f["path"].endswith(".rs")]
    changed = {f["path"]: set(f["added"]) for f in rust}
    shown = {f["path"]: head_lines(f["hunks"]) for f in rust}
    cargo = runner + ["cargo", "llvm-cov"]
    runs, errors, failed = {}, {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        report = os.path.join(tmp, "lcov.info")
        for i, t in enumerate(selected, 1):
            log(f"coverage {i}/{len(selected)}: {t['name']}")
            _run(cargo + ["clean", "--profraw-only"], root)
            run = _run(cargo + ["nextest", "--no-report", "--no-tests=fail",
                                *extra, "-E", t["filter"]], root)
            if run.returncode not in (0, TESTS_FAILED):
                errors[test_key(t)] = {
                    "reason": nextest_outcome(run.returncode),
                    "log": run.stderr[-2000:]}
                continue
            if run.returncode == TESTS_FAILED:
                failed[test_key(t)] = {"log": run.stderr[-2000:]}
            rep = _run(cargo + ["report", "--lcov", "--output-path", report],
                       root)
            if rep.returncode != 0:
                errors[test_key(t)] = {
                    "reason": "no coverage report", "log": rep.stderr[-2000:]}
                continue
            with open(report, encoding="utf-8") as fh:
                runs[test_key(t)] = parse_lcov(fh.read(), root)
    joined = attribute(changed, runs, shown)
    return {"selected": selected, "errors": errors, "failed": failed,
            **joined}


# --- test-first check ------------------------------------------------------

def leading_test_commits(commits: list[tuple[str, list[str]]],
                         test_paths) -> list[str]:
    """The commits at the start of a PR that touch only test files."""
    lead = []
    for sha, files in commits:
        if not files or not all(rm.is_test_path(f, test_paths) for f in files):
            break
        lead.append(sha)
    return lead


def test_first(repo: str, m: dict, runner: list[str], extra: list[str],
               log) -> dict:
    """Run the tests the PR's leading test-only commits add, at the last of
    those commits, where the change is not made yet: each should fail.
    Ignored tests run too: a test-first commit often marks its test
    `#[ignore]` so the suite stays green until the change lands."""
    shas = rm.git(repo, "rev-list", "--reverse", f"{m['base']}..{m['head']}")
    commits = [(s, rm.git(repo, "diff-tree", "--no-commit-id", "--name-only",
                          "-r", s).split())
               for s in shas.split()]
    lead = leading_test_commits(commits, m["test_paths"])
    if not lead:
        return {"commit": None, "results": [],
                "note": "the PR does not start with a commit that changes "
                        "only tests"}
    if len(lead) == len(commits):
        return {"commit": None, "results": [],
                "note": "every commit of the PR changes only tests, so "
                        "there is no state before the change"}
    at = lead[-1]
    # `at` descends from the merge base `m["base"]`, so this is the map of
    # the test-only commits alone.
    at_map = rm.build_map(repo, m["base"], at, m["test_paths"])
    added = [r for r in at_map["tests"] if r["status"] == "added"]
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tree = os.path.join(tmp, "tree")
        rm.git(repo, "worktree", "add", "-q", "--detach", tree, at)
        env = {**os.environ,
               "CARGO_TARGET_DIR": os.path.join(
                   rm.git(repo, "rev-parse", "--show-toplevel").strip(),
                   "target", "review-map-test-first")}
        try:
            for r in added:
                log(f"test-first: {r['name']} at {at[:7]}")
                run = _run(runner + ["cargo", "nextest", "run",
                                     "--run-ignored", "all", "--no-tests=fail",
                                     *extra, "-E",
                                     nextest_filter(r["path"], r["name"],
                                                    crate_terms(repo, at,
                                                                r["path"]))],
                           tree, env)
                outcome = nextest_outcome(run.returncode)
                results.append({
                    "path": r["path"], "name": r["name"], "outcome": outcome,
                    "ignored": any("ignore" in x for x in r.get("attrs", [])),
                    "log": None if outcome in ("passes", "fails")
                    else run.stderr[-1500:]})
        finally:
            rm.git(repo, "worktree", "remove", "--force", tree)
    return {"commit": at, "results": results,
            "note": None if added else "the test-only commits add no test"}


# --- missed mutants --------------------------------------------------------

MISSED = re.compile(r"^(.+?):(\d+)(?::\d+)?:\s*(.+)$")


def parse_missed(text: str) -> list[dict]:
    """Read cargo-mutants' `missed.txt`: one `file:line[:col]: what` per
    surviving mutant."""
    out = []
    for line in text.splitlines():
        m = MISSED.match(line.strip())
        if m:
            out.append({"path": m.group(1), "line": int(m.group(2)),
                        "mutant": m.group(3)})
    return out


def mutants(directory: str, m: dict) -> list[dict]:
    """The missed mutants in the changed code, each with its function."""
    path = os.path.join(directory, "missed.txt")
    if not os.path.exists(path):
        path = os.path.join(directory, "mutants.out", "missed.txt")
    with open(path, encoding="utf-8") as fh:
        missed = parse_missed(fh.read())
    spans = {f["path"]: f.get("spans", []) for f in m["code"]}
    out = []
    for x in missed:
        if x["path"] not in spans:
            continue
        x["function"] = next((q for q, a, b in spans[x["path"]]
                              if a <= x["line"] <= b), None)
        out.append(x)
    return out
