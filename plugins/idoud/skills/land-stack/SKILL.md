---
name: land-stack
description: Use when a PR of a stack has been merged and the next layer is up: confirm the merge, check GitHub retargeted the next PR and its tree equals the local tip, write the next squash message and name the next PR. Do not use to merge, rebase or fix a stack; that is the owner, idoud:rebase-prs and idoud:implement-stack.
model: sonnet
---

# Land a stack, one merge round

A merge round used to be one owner turn per PR in the long session that built the stack. This skill does the round in a short one: a script reads the state, you write the next squash message. It never merges, approves, rebases or force-pushes.

## 1. Run the script

From the stack's checkout, with the merged PR's number:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/land-stack/land_stack.py --repo <owner>/<repo> --pr <n>
```

It prints the merge state, the next PR (the open PR stacked on the merged one: its base was the merged branch, or its body says `Stacked on #<n>`), that PR's base, and whether the remote head tree equals the local tip's tree (`--local-ref` names the local tip when it is not the PR's head branch name).

- Exit 0 with `No next PR`: the stack is done; say so.
- `not merged yet`: report it and stop.
- `not retargeted`: GitHub has not moved the next PR to the default branch yet; report it and stop.
- `tree differs`: report the listed files and stop. The fix is `idoud:rebase-prs`, or `idoud:implement-stack` "Keep the stack in line" after a squash; do not force-push from here.

A merge conflict on the next PR is reported the same way.

## 2. Write the next squash message

When the tree matches, read the next PR's title, body and commits (`gh pr view <next> --json title,body,commits`). Write one message with `idoud:commit-message`, in the shape of `idoud:address-pr-comments` "Squash before merge" step 1: the PR title as subject, a body of what the PR changes against its base (not the review history), and the footer with the repo's `Closes #<n>` (and `Refs`) lines as that step says. No agent attribution line.

## 3. Report

Give the next PR (number, title, base), "tree matches", and the squash message in a code block. The owner merges; stop there. For the layer after that, run the skill again once it merges.
