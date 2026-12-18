---
name: handoff
description: >-
  Write a compact note so a fresh session, another agent or another machine
  can continue the work. Use only when the user types /idoud:handoff, or
  asks to hand off, pause or move work to another session.
  idoud:implement-stack suggests one when its session grows long.
disable-model-invocation: true
---

# Handoff

The reader has no memory of this session. Give them what they cannot find in the repo.

## Note

Write it to a file the user names, or print it if none. Keep it under about 60 lines:

```markdown
# Handoff: <task>

## Goal
One paragraph, and the issue or PR link.

## State
Branch and worktree path, last commit, what passes and what fails (with the command and its output).

## Done
What is finished and merged or pushed.

## Next
The next three steps, in order, each concrete enough to start.

## Decisions and why
Choices already made, and options already rejected with the reason.

## Traps
Things that failed, odd behavior, files not to touch, commands that need credentials or approval.

## Open questions
What needs the owner.
```

## Rules

- Link instead of pasting: issues, PRs, files with line numbers, ADRs.
- Never include secrets, tokens or private data; name where they live.
- Commit and push work-in-progress first if the next session runs elsewhere; say which branch holds it.
- State what you did not verify.
