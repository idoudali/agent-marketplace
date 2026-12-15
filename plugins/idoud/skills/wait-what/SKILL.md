---
name: wait-what
description: >-
  Stop and explain the last action in plain words: what was done, why, and
  what changed on disk or remotely. Use only when the user types
  /idoud:wait-what or says wait, what just happened.
disable-model-invocation: true
---

# Wait, what?

Stop. Do not run more commands until the user answers.

1. **What I just did**, in two or three plain sentences, with no jargon the user did not use.
2. **Why**: the step of the plan it served, or the mistake it corrected.
3. **What changed**: files, branches, commits, remote state (pushes, PRs, comments), anything not easy to undo. Check with `git status` and `git log` if unsure; do not rely on memory.
4. **What I am unsure about**, and anything that did not do what I expected.
5. **Options**: continue, undo (give the exact command), or change course. Recommend one.

## Rules

- Do not defend the action; report it.
- If something outward-facing happened that was not asked for, say so first.
