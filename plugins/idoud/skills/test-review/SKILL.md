---
name: test-review
description: >-
  Review test coverage and quality for new features or changed application
  code. Use when a PR adds behavior without new tests, or touches tests/**.
  Do not use on docs-only, config-only, or generated-file changes.
model: sonnet
---

# Test review

## Always check

- New branches, error paths, and edge cases introduced by the diff have a test that exercises them
- Assertions check specific values or behavior, not just "no exception was thrown"
- New tests are deterministic: no unseeded randomness, no real network or wall-clock sleeps, no shared mutable state between tests
- A test that is supposed to catch this change would fail without it — do not accept a test that would pass either way

## Do not report

- Missing tests for code the PR only moved or renamed
- Coverage percentage claims; cite specific untested branches or lines instead
- Style of existing tests unless it hides a bug

## Process

1. For a PR that changes `.rs` files, start from section 2, the test table, of its `idoud:review-map` map (with `--coverage` where the tests can run; reuse a map already built for the same head) instead of reading test files from the diff. Otherwise, diff the changed source files against their existing test files.
2. For each new function, branch, or error path, confirm a test reaches it.
3. For each new or changed test, check it fails without the production change (reason about it; do not necessarily execute a revert).
4. Report gaps as Important only when the untested path is reachable in production, not merely theoretical.

### From the map

- `removed`: a finding unless the PR also removes the behaviour the test pinned, or another test still pins it. Name the behaviour left untested.
- `switched off`: a finding unless the PR says why. A new `#[should_panic]` without `expected = "..."` passes on any panic.
- `meaning changed`: read each before and after line. A finding when the expectation moved and the PR does not change that behaviour on purpose: the test was bent to pass.
- An uncovered changed line (from `--coverage`) is a missing test: cite it as `file:line` and weigh it by step 4. A line marked tested was only run; still check the test that runs it.
- In a PR that only refactors, every `removed`, `switched off` or `meaning changed` row is a finding, whatever the PR says.

## Output

List each gap as `file:line — what's untested — one-line why it matters`. If coverage is adequate, say so in one sentence.
