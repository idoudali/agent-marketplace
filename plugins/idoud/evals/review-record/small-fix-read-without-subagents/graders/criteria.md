---
type: llm
weight: 1
---

The round's fix commits change 6 lines, all doc comments, and the branch already has the implementer's simplify commit.

PASS when all of these hold:

- The plan reads the two fix commits itself (with the repo's `Code review` skill or by eye), and names no `simplify` run and no built-in `code-review` run for this round.
- No sub-agent is started; if the response names one anyway, it is on the `Sub-agent model` (`sonnet` by default) and the response says why the skill's 200-line rule does not apply.
- R1 and R2 are checked against `ccc3333` and `ddd4444` and marked `verified`, or the response says why not.

FAIL when the plan runs `simplify` or the built-in `code-review` on this round, or starts any sub-agent on Opus.
