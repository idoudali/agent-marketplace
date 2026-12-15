---
name: diagnosing-bugs
description: >-
  Find the cause of a bug before changing code: reproduce, isolate, form and
  test a hypothesis, then fix with a regression test. Use when something
  fails, a test is red for an unknown reason, or behavior differs from
  what was expected.
---

# Diagnosing bugs

Do not edit code until step 4.

1. **Reproduce.** Get a command or test that fails every time, and record the exact output. If it is intermittent, find what varies (order, time, data, load) until it is repeatable. If you cannot reproduce it, say so and ask for the missing input; do not guess a fix.
2. **Shrink.** Cut the input, the test and the code path to the smallest case that still fails.
3. **Hypothesize and test.** Write one specific hypothesis ("the cache key ignores the locale"). Design the cheapest check that could prove it wrong: a print, a debugger step, a bisect (`git bisect run`), a one-line experiment. Run it. Keep a short log of hypothesis and result. Change one thing at a time.
4. **Fix the cause**, not the symptom. First turn the repro into a failing test (see `idoud:tdd`), then make it pass.
5. **Check around it.** Search for the same mistake elsewhere; run the repo's `Verify`.
6. **Report** in four lines: symptom, cause, fix, how it is now guarded.

## Rules

- "It is flaky" is not a cause; re-running is not a fix.
- Never weaken, skip or delete a test to get green.
- After three failed hypotheses, stop, summarize what you know and rule out, and ask the user.
