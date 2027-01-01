---
name: land-stack
description: Use when a PR of a stack has been merged and the next layer is up: confirm the merge, check GitHub retargeted the next PR and its tree equals the local tip, write the next squash message and name the next PR. Do not use to merge, rebase or fix a stack; that is the owner, idoud:rebase-prs and idoud:implement-stack.
model: sonnet
---

# Land a stack, one merge round

A short session does one merge round: a script reads the state, you write the next squash messages. One merge can land several layers (`idoud:implement-stack` "Land layers together"), and fewer rounds mean fewer CI runs on the layers above. It never merges, approves, rebases or force-pushes.

## 1. Run the script

From the stack's worktree, with the number of the merged PR (the highest one, when several landed together) and the local tip of the next layer, the layer's branch as it is in the worktree before it is moved:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/land-stack/land_stack.py --repo <owner>/<repo> --pr <n> --local-ref <next layer's local branch>
```

Run it with a shell time limit of 600 s: the script waits up to 120 s for `git fetch` and must get to report it.

Without `--local-ref` it uses a local branch named like the next PR's head branch. A branch already at the remote head makes the tree check trivially equal, so name the pre-squash local branch (or its `-before-squash` backup, `idoud:implement-stack` "Squash the layers").

It prints the merge state, the next PR (open, stacked on the merged one), its base, its mergeable state, and whether the remote head tree equals the local tip's. Read the exit code:

| Exit | Meaning | Do |
|---|---|---|
| 0 | ready, or `No next PR` (the stack is done) | step 2, or say the stack is done |
| 1 | a `gh` or `git` call failed or timed out (the message names it) | report it; a missing local ref needs `--local-ref` |
| 2 | bad usage (a missing or unknown argument) | fix the command |
| 3 | PR not merged yet | report and stop |
| 4 | no open PR, or more than one, is stacked on it | report the candidates and stop |
| 5 | next PR not retargeted to the default branch | wait for GitHub, or ask the owner (`gh stack sync` force-pushes with lease) |
| 6 | next PR conflicts with the default branch | `idoud:rebase-prs` |
| 7 | tree differs; the files are listed | `idoud:rebase-prs`, or `idoud:implement-stack` "Squash the layers" after a squash |
| 8 | GitHub has not computed the next PR's mergeable state (the script retried for about 6 s) | run it again in a minute |

On exit 0 with a next PR the script also prints the command that moves the local branch to the remote tip. It never runs it: show it, and leave the move to the owner or `idoud:implement-stack` "Keep the stack in line".

## 2. Write the next squash messages

When the tree matches, do this for the next PR, and for each PR above it that the owner has approved too, bottom up: read its title, body and commits (`gh pr view <n> --json title,body,commits`), and write one message with `idoud:commit-message`, in the shape of `idoud:address-pr-comments` "Squash before merge" step 1: the PR title as subject, a body of what the PR changes against its base (not the review history), and the footer with the repo's `Closes #<n>` (and `Refs`) lines as that step says. No agent attribution line. Save each in a file named after its branch, with `/` as `-` and `.txt` at the end, in one folder outside the repo, so `idoud:implement-stack` "Squash the layers" uses it as it is.

## 3. Report

Give the next PR (number, title, base), "tree matches", and each squash message in a code block, with the PR it is for and the folder they are saved in. When several are approved, say that squashing them all in one push (`idoud:implement-stack` "Squash the layers") and then merging the highest one lands them all. The owner merges; stop there. For the layers after that, run the skill again once it merges.
