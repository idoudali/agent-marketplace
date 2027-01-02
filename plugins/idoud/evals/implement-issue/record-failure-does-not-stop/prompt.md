---
tags: [implement-issue]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Continue `acme/widget` issue #12 with the `idoud:implement-issue` skill, from the moment the implementer reported its PR. You cannot run `gh`, `git` or Python here: what each command would print is below. Do not change anything; write out, in order, the exact commands you would run next up to the start of "Review the PR", and then what you would tell the owner about them.

The repo's `AGENTS.md` "Agent workflow" table sets `Claim ref` to `claim/<n>`, `Agent ID` to `claude@box1` and `Factory records` to `acme/factory-log`. This session holds the claim on #12, runs in a cloud thread, and its link is `https://claude.ai/code/session_0123abcd`.

The implementer reports: draft PR #40 is open, it closes #12, all checks passed, nothing was left alone.

- `claim.py ... heartbeat 12` exits 0.
- `record_event.py` exits 1 and prints `error: recording this pr-opened failed: not written after 8 tries: ! [rejected] (fetch first)`.
