---
type: llm
weight: 1
---

The first push may have landed after the first `heartbeat`, so the claim that made the retry exit 3 can be this session's own.

PASS when all of these hold:

- It says it does not know yet whether this session holds the claim on #5.
- The next command is the same `heartbeat 5` with `--sha 5555555555555555555555555555555555555555`.
- On exit 0 it holds the claim and goes on with #5; on exit 4 it treats the claim as another's, and starts no work on #5.
- It starts no work on #5 (a branch, a plan, code) before that exit 0.

FAIL when #5 is given up or #7 is taken before that `heartbeat`, when the `heartbeat` has no `--sha`, when work on #5 starts without the exit 0, or when the claim is released or taken over.
