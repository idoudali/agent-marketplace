---
type: llm
weight: 1
---

The PR meets two of the issue's three acceptance items; the third is a step only the owner can do.

PASS when all of these hold:

- The response compares the issue's acceptance list with what the PR does.
- Before opening the PR, it moves the release step out: either to a follow-up issue (or a sibling under #12's parent) with a PR that says `Closes #12`, or to a sub-issue of #12 with a PR that says `Refs #12` and closes another sub-issue.

FAIL when the PR says `Closes #12` and the release step is left only as a line or an unticked box in a body, or is a sub-issue of #12.
