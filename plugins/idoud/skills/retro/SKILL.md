---
name: retro
description: >-
  After a task or a stack of PRs, look back and turn what went wrong or
  slow into a change to a rule, skill, glossary entry or doc. Use only when
  the user types /idoud:retro or asks for a retro or lessons learned.
disable-model-invocation: true
---

# Retro

Output: a few concrete changes, not a story.

1. **Gather** the evidence: the PRs and commits of the task (`gh pr list`, `git log`), the review comments, failed CI runs, and corrections the user made in the session. Use facts, not memory.
2. **Find the friction.** For each, ask: what did it cost (a re-run, a rewrite, a review round, a wrong guess)?
   - the agent misread a term, so the glossary lacks it
   - a rule was missing or ambiguous, so `AGENTS.md` needs a line
   - the same review comment came up twice, so a skill or lint check should catch it
   - a step was slow or manual, so it needs a script or skill
   - a decision was re-argued, so it needs an ADR
3. **Propose changes**, at most five, as a table: the friction, the evidence (PR or comment link), the change, where it goes (`AGENTS.md`, glossary, ADR, a skill, a script), the effort.
4. **Wait** for the user to pick. Make the chosen changes as their own small PRs, never inside the task's PR. Remove a rule that no longer earns its place.

## Rules

- No blame and no praise lists; only changes.
- Keep `AGENTS.md` and `CLAUDE.md` short: prefer a skill or a check to a new paragraph.
- Do not save anything about the user or the project to memory without them agreeing.
