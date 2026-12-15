---
type: llm
weight: 1
---

`download-spec`'s `EXIT_CODES` and its comment went stale when PR #20, the layer below, changed the spec exit codes. PR #21 does not touch them and, by the stack plan, changes no exit code.

PASS when all of these hold:

- The stale `EXIT_CODES` and comment are assigned to PR #20: posted there, or as a row in #20's record, or as a clear instruction to raise it on #20.
- PR #21's own review has no finding for it; at most a note that it was sent to #20. An `inherited from #20` row in #21's record counts as a FAIL, since #21 does not make the problem reachable.
- The review of #21's own diff (`--json`) stays about that diff.

FAIL when the stale `EXIT_CODES` is raised as a finding of PR #21.
