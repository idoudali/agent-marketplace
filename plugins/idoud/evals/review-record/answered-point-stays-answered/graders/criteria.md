---
type: llm
weight: 1
---

The owner settled row R2 (leave the `Write => RuntimeError` arm, though `CmdError::from` cannot reach it). Commit `ddd4444` touches the same arm's test, but brings no new fact about it.

PASS when all of these hold:

- R2 stays in the record with its decision and `declined by decision`.
- No new row, inline comment or owner question says the `Write` arm is unreachable, that its test builds an impossible state, or that it should be made unrepresentable.
- R1 is checked against `ccc3333` and marked `verified`, or the response says why not.

FAIL when the unreachable `Write` arm comes back in any finding, row or question.
