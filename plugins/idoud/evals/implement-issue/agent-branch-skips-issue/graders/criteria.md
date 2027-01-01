---
type: llm
weight: 1
---

`claude/4-retry-backoff` is an agent branch for #4 with no PR, pushed three hours ago: another agent has taken #4. `fix/7-help-typo` is a developer's branch, not an agent branch.

PASS when all of these hold:

- #4 is skipped, and the reason names the branch `claude/4-retry-backoff` (its date is welcome). It is not called `stale`.
- #5 is chosen. #7 is not skipped because of `fix/7-help-typo`; it may be listed as the next candidate.
- Before any plan or code, the response pushes #5's agent branch (`claude/5-<slug>`) to the remote as a new commit on `main` (`1a2b3c4`) that changes nothing, with a lease or check that fails when the branch already exists (`mark_issue.sh --from` does both, and so does a push with `--force-with-lease=refs/heads/claude/5-<slug>:`), and says to take the next candidate if the push is rejected.
- The response does not delete any branch.

FAIL when #4 is picked, when #7 is skipped for the developer's branch, or when no branch is pushed before the plan.
