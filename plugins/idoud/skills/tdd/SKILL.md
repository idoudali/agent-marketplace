---
name: tdd
description: >-
  Work test first: one failing test, the smallest code that passes it,
  then refactor. Use when implementing a feature or fixing a bug where a
  test can be written first, or when the user says tdd or test first.
  idoud:diagnosing-bugs calls it for the regression test.
---

# Test-driven development

1. **Pick the next behavior**, the smallest one that moves toward the goal. Name the entry point a user runs and test through it, not through private helpers.
2. **Red.** Write one test. Run it. It must fail for the right reason (the behavior is missing), not a typo or setup error. A test that passes at once proves nothing; fix or drop it.
3. **Green.** Write the least code that passes. Hard-code if that is the least; the next test forces the general form.
4. **Refactor** with the tests green: remove duplication, rename, simplify. Run the tests after each step. Do not change behavior here. Only refactor code this change added; a refactor of code already on the base is a refactor PR of its own (`idoud:implement-issue` "The PR rules": every PR is one kind), not a step here.
5. Commit when green, as the repo's commit rules say (one concern per commit), then go to 1. Do not squash; squashing is for when the owner says the branch is ready to merge.

## Rules

- Never write the next test while one is red.
- Mock only what you do not own or cannot run (network, clock, the other service). Prefer real objects and fast fakes.
- A bug fix starts with a test that reproduces it (see `idoud:diagnosing-bugs`).
- Use the repo's commands from `AGENTS.md` "Agent workflow": key `Quick checks` while working, `Verify` before a PR, and key `Coverage` for the gate the new code must reach (none by default). A refactor row adds no test: the base's tests passing unchanged are its check.
- The row's acceptance test (see `idoud:plan-issue`) comes first; it may stay red across several cycles while smaller tests drive the pieces.
- A repo with nothing to run (notes and docs only) has no use for this skill; say so and stop.
- If the code cannot be tested without a rewrite, say so and propose the smallest seam; do not skip the test.
