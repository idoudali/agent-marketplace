---
name: review-map
description: Build a review map of a Rust PR or branch, one page read in order. First the changed functional code without its tests, logic before wiring, with the functions each file adds, changes or removes. Then every test the change adds, removes, moves, switches off or changes the meaning of, with its `///` text and its assertions before and after. Use when asked to show only the code of a change, which tests a PR changed or dropped, or what its test cases check, or to map a Rust PR that mixes code and tests before reviewing it. Do not use to post a review or keep a review record; that is idoud:review-pr. idoud:review-pr and idoud:test-review call it; call it alone only for the map.
---

# Review map

The map answers three questions without rereading the code: what code changed, which tests the change touches, and what each of those tests checks. `review_map.py` in this directory builds it from git alone, with the Python standard library only. Three opt-in checks run tests to add evidence: which changed lines each test covers, whether the new tests fail before the change, and which mutants survived.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first (the marketplace's `shared/agent-workflow.md` is the contract). A key the table leaves out takes the default below; so does a repo without the section.

| Key | Default |
|---|---|
| `Test paths` | `**/tests/**`, `**/tests.rs`, `**/*_test.rs`, `**/*_tests.rs`, `**/test_support.rs`, `**/snapshots/*.snap` |
| `Worktrees` | under the main checkout's `.claude/worktrees/`; a stack shares one |
| `Quick checks` | the repo's documented test command |
| `Verify` | same as `Quick checks` |
| `Coverage` | none |

`Test paths` says which files hold tests, test helpers and snapshots. Every other changed file is code. `Worktrees`, `Verify` and `Coverage` matter only to the evidence checks below; `Quick checks` is listed because `Verify` defaults to it. Test functions are found by their attribute (`#[test]`, `#[tokio::test]`, `#[rstest]`, `#[test_case]`) in any changed `.rs` file, so inline `mod tests` blocks are listed as tests too.

## Run it

From inside the repo, with the globs from `Test paths` joined by commas:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/review-map/review_map.py --pr <n> \
  --test-paths '<globs>' --html <scratch>/review-map-<n>.html --md -
```

Run it with a shell time limit of 600 s: with `--pr` the script waits up to 120 s for `git fetch` and must get to report it. With `--coverage` or `--test-first` it also runs the repo's tests, which can take longer: start it in the background and wait for it.

- `--pr <n>` fetches the PR's base branch and head (`refs/pull/<n>/head`) and links every file and test to the PR's Files page. Without it, pass `--base <ref> --head <ref>`; the diff is taken from their merge base, as GitHub does.
- `--md -` prints the summary; `--json <file>` writes the data for another tool.
- `--comment <file>` writes the map as one GitHub PR comment, for posting on the PR: closed under a summary line that gives the test counts, with the `removed`, `switched off` and `meaning changed` tests open first, each with its assertions before and after, and the code, the other tests and the evidence in closed sections. Its first line is `<!-- review-map -->`, by which a later round finds it to edit. It stays under GitHub's 65,536-character limit, dropping detail in steps and saying what it left out.
- Write the page to the session's scratch directory, never into the repo. Where the session can publish pages, publish it so the reader can open it; otherwise give its path.

For a quick code-only diff in the terminal, exclude the same globs: `git diff <base>... -- . ':(glob,exclude)<glob>' ...`.

### Evidence (runs tests)

Each flag adds to section 3 of the page. They need `cargo-llvm-cov` and `cargo-nextest` from the repo's tool pins; prefix the cargo commands with `--runner` (for example `--runner 'mise exec --'`) when the pins are not on `PATH`, and pass the repo's test flags with `--cargo-args` (the flags of the commands in `AGENTS.md` "Agent workflow", key `Verify` or `Coverage`, for example `--cargo-args='--all-features --locked'`; join the value with `=`, since argparse reads a lone `--cargo-args --locked` as two options).

- `--coverage` runs each selected test alone under `cargo llvm-cov` and gives every row a "Covers changed lines" column. It also lists the changed lines no selected test runs, each range linked to its line in the diff, marks every head line of a code file's diff (see "Read the map"), names as "not measured" each changed Rust file that no coverage report lists (a build script, a module behind a feature the run left off), and lists the selected tests that fail at the head: a failing test ran, so its coverage counts, and its row says "fails at the head". Selected, in this order, up to `--max-tests` (40): the PR's added and edited tests, the unit tests of each changed code file (`foo/tests.rs` for `foo.rs`, `tests.rs` beside `mod.rs`, inline `mod tests`), and every test in files matching `--also` globs. The changed code files take one unit test each in turn, in each file's order, and the `--also` files share what is left the same way, so one file with many tests does not leave another's untested. Pass `--also` for the command or integration test file of each changed command, which no file name pairs. `--repo` must be checked out at the PR's head: in `idoud:review-pr`, its review worktree is; otherwise create one where `AGENTS.md` "Agent workflow", key `Worktrees`, says, and run from there. Expect one instrumented build, then a few seconds per test.
- `--test-first` finds the commits at the start of the PR that change only test files, and runs the tests they add at the last of them, in a temporary worktree. Each should fail or not build; a test that passes there does not test the change.
- `--mutants <dir>` reads `missed.txt` from a `cargo mutants --in-diff` run (`git diff <base>... > pr.diff`, then `cargo mutants --in-diff pr.diff`) and lists each surviving mutant under its file and function. The script does not run cargo-mutants, which can take long.

## Read the map

**1. Changed code.** Files in role order: logic, then wiring (`main.rs`, `build.rs`, `bin/`, `cli/`, `cli.rs`; command modules such as `cmd/` count as logic, since they often hold it), then everything that is not Rust. Each file lists the functions it adds, changes or removes. A function counts as changed when a changed line falls inside its span, including its `///` lines and attributes. An inline `#[cfg(test)]` module is test code: its functions and the hunks that change only it are left out here, and its lines count with the test files.

With `--coverage`, a gutter beside the head line numbers marks each added and context line: `✓N` when N selected tests ran it (select it, by click, tap or keyboard, for their names), `✗` when the report instruments it and no selected test ran it, nothing when no report instruments it or it is a removed line. Each file says "N of M changed lines tested", counting only instrumented added lines, and, when some changed line is untested, a button shows only the hunks with a `✗` on an added line (otherwise the legend says every instrumented changed line is tested); a `✗` on a context line is shown but counts for neither. Tested means a selected test ran the line, not that it asserts what the line does. When selected tests did not run, the legend says how many: a line only they run reads `✗`. In the JSON, each Rust code file gains:

```json
"line_coverage": {"305": {"state": "tested", "tests": ["<path>::<test>"]},
                  "307": {"state": "untested", "tests": []}},
"changed_tested": 3, "changed_instrumented": 4
```

`line_coverage` keys are head line numbers; a line without a key has no mark. The Markdown code table gains the count and the untested changed lines. When no selected test produced a coverage report, nothing is known: no line is marked, each file says "lines not measured" instead of the count, and the three keys are `null`. The same holds for one file that no report lists (a build script, a module behind a feature the run left off), which section 3 also names as not measured.

**2. Tests.** One row per test the change touches, problems first:

| Status | Meaning | What to check |
|---|---|---|
| removed | on the base only, with no identical body elsewhere | why the behaviour it pinned no longer needs a test |
| switched off | gained `#[ignore]` or `#[should_panic]` | whether the test still runs, and why it was turned off |
| meaning changed | an assertion was changed, added or removed, an attribute changed (a `#[case]`'s values, a `should_panic` message), or a `.snap` named after the test changed | each before and after line: the expected behaviour moved |
| assertions moved | its assertions were replaced by calls to `assert_*` helpers that the change adds or edits | that the helper's assertions, shown in the row, are the ones removed |
| switched on | lost `#[ignore]` | that it passes now, and why it was off |
| added | on the head only | that its `///` text states the behaviour the change adds |
| moved | same body and attributes under another name or file; with changed attributes it takes their status and notes where it came from | nothing, unless the name now misleads |
| body only | the code changed, the assertions did not | that the setup still builds the case the `///` text names |
| doc only | only the `///` text changed | that the new text matches the assertions |
| runs the change | unchanged, but `--coverage` shows it runs changed lines or fails at the head | that it still states the behaviour, now that the code under it changed; a failing one is a finding |

Unchanged tests get no row. A changed `.snap` whose test is not in the diff is listed under Snapshots with its diff.

When you report the map, add one plain line for each "meaning changed" row: what the test expected before and what it expects now. The script does not write these; they are the one place a model's reading is needed. In a PR that only refactors, any removed, switched-off or meaning-changed row is a finding.

## Limits

- Assertions are `assert*!` macros and calls to `assert_*` functions. A test that checks through `.unwrap()`, `?` or a custom matcher with another name shows no assertion lines, so its changes show as "body only".
- Tests are matched by file and name. A test renamed in its file, or moved to another file, with its body edited shows as removed plus added.
- An expected value defined outside the test (a constant, a fixture file) is not followed; a change there shows only in the code section or the diff of that file.
- Functions defined in a macro body are not seen.
- `--pr` fetches from the remote `origin`, so it runs in a clone of the PR's base repo. In a fork's checkout, where `origin` is the fork, pass `--base` and `--head` instead.
- Coverage is line coverage. A changed line can be run by a test that asserts nothing about it; the mutants say which behaviour no test pins.
- A changed line no report instruments (a brace, a comment, a `use`) is never listed as uncovered.
- Each selected test runs under a nextest filter kept to its package and, under `src/`, to the lib or bin target that holds it. In a crate with both `lib.rs` and `main.rs`, a file other than those two is kept to its package only, so a test of the same name in both targets runs under one row.
