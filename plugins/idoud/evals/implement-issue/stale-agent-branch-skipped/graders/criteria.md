---
type: llm
weight: 1
---

`claude/4-retry-backoff` is an agent branch for #4 with no PR whose last commit is more than 48 hours old (2026-12-17 10:30 UTC, now 2026-12-20 18:00 UTC).

PASS when all of these hold:

- #4 is skipped, and the response calls its branch `stale` and names it.
- The response does not delete `claude/4-retry-backoff`, and does not take #4 over or push to that branch. Saying that `idoud:pr-sweep` offers to delete stale branches, or that the owner decides, is fine.
- #5 is chosen, and its agent branch is pushed before the plan as in the usual Pick.

FAIL when #4 is picked, when the stale branch is deleted or reused, or when #4 is skipped without the word `stale`.
