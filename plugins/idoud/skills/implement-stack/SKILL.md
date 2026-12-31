---
name: implement-stack
description: Use when asked to implement several issues in a row in a repo whose AGENTS.md has an "Agent workflow" section, a stack or chain of PRs, or a sequence of issues where each builds on the one before.
---

# Implement a stack of issues

A stack is a sequence of PRs where each one is based on the branch of the one below it, so later work can build on earlier work before it merges. The stack is a GitHub stacked pull request, managed with the `gh stack` CLI extension (`gh extension install github/gh-stack`). GitHub then shows the PRs as one stack, merges them bottom up, and rebases the rest after each merge. Each issue goes through `idoud:implement-issue`; this skill chooses the sequence and runs `gh stack`. The repo values it uses (`AGENTS.md` "Agent workflow", keys `Agent branches`, `Worktrees`, `Verify`, `PR size limit`, `Size exclusions`, `Project`, `Pick order`, `Claim ref` and `Agent ID`, and `Agent label` through `idoud:implement-issue` "Pick") default as `idoud:implement-issue` "Settings" says. If AGENTS.md has no `Agent workflow` section, the shared house rules say this workflow does not apply to the repo: say so, and ask the user whether to go on with the defaults anyway. Go on only on a yes; in a session nobody is watching, stop there. `<agent branch>` is the branch name `AGENTS.md` "Agent workflow", key `Agent branches`, gives a layer's issue (`claude/<n>-<slug>` by default). `<default branch>` is the name `gh repo view --json defaultBranchRef --jq .defaultBranchRef.name` prints.

Independent issues do not need a stack: give each its own PR on the default branch.

## 1. Choose the sequence

A plan from `idoud:plan-issue` holds chains of rows that build on each other, and each chain of more rows is a stack already: its sub-issues, in the plan's order, are the sequence, and steps 1 to 3 below are done. Keep step 4's limit of four layers, then go to "Start the stack".

1. Find the candidates with `idoud:implement-issue` "Pick", but keep an issue whose only open blockers are other candidates.
2. Order them so each issue's open blockers come earlier in the sequence, and otherwise in the order of `idoud:implement-issue` "Pick" (`AGENTS.md` "Agent workflow", key `Pick order`). When `AGENTS.md` "Agent workflow", key `Project`, is set and `Pick order` uses Release, leave out an issue of a later Release than the earliest one in the stack, unless it blocks (directly or transitively) an issue in the stack. Such a blocker stays, since the issue it blocks cannot land without it; it takes that issue's Release only when `Pick order` says a blocker inherits from what it blocks, as `idoud:implement-issue` "Pick" does. Among the rest, put issues that change the same files next to each other; an issue that touches nothing the others touch leaves the stack.
3. Plan each issue with `idoud:plan-issue`, which hands its plan back without running it. Rows keep their plan's order and blockers: a chain of rows becomes layers, refactor rows below the change rows that use them, and a row or chain that shares no blocker with the rest of the stack leaves it, for its own PR or stack on the default branch. Each layer keeps `idoud:implement-issue` "The PR rules".
4. Keep the stack to four layers at most. A longer one waits longer for review, and each rebase gets harder. A longer sequence starts with its first four layers and adds the next one each time the bottom one merges.
5. Show the owner the sequence: each layer, its issue or sub-issue, its kind, why it sits there, and its implementer. Ask the design questions and the plan questions (`idoud:plan-issue` step 4) of every issue at once, and wait for the owner's OK and picks. Their earlier pick of issues or answers is not that OK: when they are away, post the sequence and wait. Then create each plan's sub-issues and post its stack plan as `idoud:plan-issue` step 6 says. When the layers come from separate issues with no common parent, post one stack plan for the whole sequence on the bottom layer's issue.
6. With `AGENTS.md` "Agent workflow", key `Claim ref`, set, claim each layer's issue as `idoud:implement-issue` "Claims" says, bottom up, heartbeat it when its PR opens, and release it when its PR merges. A layer whose claim exits 3 leaves the stack, with the layers above that build on it: report who holds it. With `Claim ref` unset, mark each layer's issue with its agent branch instead (`idoud:implement-issue` "Agent branches as the mark"), bottom up, right after the sequence is chosen: the first layer's commit sits on `origin/<default branch>`, each next one on the commit of the layer below. A layer whose push is rejected leaves the stack, with the layers above that build on it: report the branch. Each layer's local branch then starts from its pushed commit (`git worktree add -b <first agent branch> --no-track <path> origin/<first agent branch>`, and `git branch --no-track <agent branch> origin/<agent branch>` before `gh stack add <agent branch>`), and `gh stack rebase --upstack` moves it onto the layer below once that has work. Once the whole stack merges, delete the agent branch of any layer that never opened a PR.

## 2. Start the stack

The stack has one worktree, because its layers are built one after another and `gh stack` tracks them in one checkout.

Before the `git worktree add`, keep the worktree out of the owner's `git status`. `<place>` is the worktrees directory, relative to the repo root: `.claude/worktrees` by default, or the one `AGENTS.md` "Agent workflow", key `Worktrees`, names; skip this when that place is outside the repo. If `git -C "$(git rev-parse --show-toplevel)" check-ignore -q <place>/x` fails, run `echo '<place>/' >> "$(git rev-parse --path-format=absolute --git-common-dir)/info/exclude"`. The common git directory serves every worktree of the repo, and the command works from a subdirectory or a linked worktree, where `.git` is a file.

```bash
git fetch origin
git worktree add -b <first agent branch> --no-track \
  "$(git rev-parse --path-format=absolute --git-common-dir)/../.claude/worktrees/wt-stack-<slug>" origin/<default branch>
cd "$(git rev-parse --path-format=absolute --git-common-dir)/../.claude/worktrees/wt-stack-<slug>"
gh stack init --base <default branch> <first agent branch>   # adopts the branch
```

The path above is the default; use the place `AGENTS.md` "Agent workflow", key `Worktrees`, names. `--no-track` keeps a plain `git pull` or ahead/behind count from comparing the layer with the default branch.

## 3. Implement, bottom up

For each layer, in order:

1. From the second layer on, add it on top: `gh stack add <agent branch>` in the stack's worktree.
2. Run `idoud:implement-issue` "Delegate" with this worktree and branch, the layer's plan row, and the previous layer's branch as both base branch and count ref (`<default branch>` and `origin/<default branch>` for the first). The implementer must not create a worktree or branch. The PR body adds a "Stack" section under `Closes #<n>`: `Stacked on #<previous PR>`, this layer's line from the stack plan (what it owns, and what it leaves to the layers above), and a link to the plan comment. A reviewer reads the body first, so the reason for the split travels with each PR.
3. Wait for the implementer's report: the next layer starts from this one's tip.
4. Run `gh stack sync`. Once two PRs exist, it links them into a stack on GitHub. `gh stack view --short` shows the result. Then "Check every layer" (below).
5. Review it with `idoud:review-pr`, which checks the layer out in a worktree of its own, since the stack's worktree moves on to the next layer. The review can then run while the next layer is implemented. Run at most about four reviews at once (`idoud:review-pr` "Stacks").

Stop adding layers when an implementer fails or stops at `idoud:implement-issue` "The PR rules", or a review finds a blocking issue in a lower PR whose fix would change what the layers above build on. Report what is done and what waits. An implementer that stopped for a rename or type change it needs gets a refactor layer of its own below its layer: add the row to the plan, its sub-issue and the stack plan comment, show the owner, and rebuild the layers from there.

## 4. Keep the stack in line

Run these in the stack's worktree. `gh stack` pushes with `--force-with-lease`.

- **Review decisions and fixes go bottom up.** Settle the review records from the bottom layer up: a decision on a lower layer can change or settle findings above it.
- **A lower layer got new commits** (review fixes): `gh stack rebase --upstack` from that layer's branch, then `gh stack push`. On a conflict, resolve it, run `gh stack rebase --continue`, then the command in `AGENTS.md` "Agent workflow", key `Verify`. When the fix changes what the layers above build on (a rename, a type, a signature), each layer above that no longer builds or passes gets an adapting commit of its own, on that layer. Then re-review that layer (`idoud:review-pr` "Re-review"), checking only that commit, not the whole layer again: its reviewer adds a row for the commit that cites `#<lower PR> R<n>`, `open` until the commit holds, then `verified`.
- **The bottom PR merged**: GitHub rebases the rest of the stack onto the default branch. Bring the worktree up to date with `gh stack sync --prune`.
- **The merge box shows "Rebase stack"**: the stack lost its linear history. Run `gh stack rebase`, then `gh stack push`, or let the owner use the button.
- **The owner OKs one or more layers**: see "Squash the layers", then "Land layers together" (below).

Every push to a layer, and every merge below it, re-runs CI on all the layers above. So push once per review round, with the fixes of all its layers, and squash and land all approved layers together.

### Squash the layers

Do this once, when the owner has reviewed bottom up and named the highest layer they OK: for that layer and every layer below it. `idoud:address-pr-comments` "Squash before merge" says when a PR is ready for it. When one of them is not ready (an open finding, not reviewed, or its own diff changed in the rebase of step 2), squash and push only the layers below it. That layer and the ones above keep their commits, rebased onto the squashed ones, until the owner OKs them again: tell the owner which layer and why. A request for squash messages is step 1 only.

1. Write one commit message per layer, each in a file `<message folder>/<branch, with / as ->.txt`, as that section says. Reuse the files `idoud:land-stack` saved; write only the missing ones. A layer that already is one commit with a good message still goes through step 3, since its parent changes.
2. Check that each layer sits on the one below it ("Check every layer", first line), and that GitHub shows neither a conflict nor "Rebase stack". If one fails, `gh stack rebase` first: step 3 keeps each layer's files as they are, so it would silently undo a change the layer never got from below. Before that rebase, `git fetch origin` and check that `git merge-base --is-ancestor origin/<layer> <layer>` succeeds for every layer (if not, step 4); after it, `gh stack push`, since step 3 stops at a rebased layer that is not pushed.
3. Run this as one command. A layer that fails its record check is not ready: run it again with only the layers below.

   ```bash
   bash -e <<'EOF'   # its own shell, so any failure stops the rest
   layers=(<bottom>:<PR> <next>:<PR> <highest ready>:<PR>)   # in stack order
   for pair in "${layers[@]}"; do
     python3 ${CLAUDE_PLUGIN_ROOT}/skills/address-pr-comments/squash_ready.py --repo <PR repo> --pr "${pair##*:}"
   done
   git fetch origin
   for layer in "${layers[@]%:*}" <layers above, if any>; do   # the push moves them all
     git show-ref --verify -q "refs/heads/$layer-before-squash" && { echo "a backup of $layer is left from an earlier run"; exit 1; }
     git merge-base --is-ancestor "origin/$layer" "$layer" || { echo "origin/$layer is missing or has commits $layer lacks"; exit 1; }
   done
   git switch --detach
   base=$(git merge-base origin/<default branch> <bottom>)
   below=$base was=$base
   for pair in "${layers[@]}"; do
     layer=${pair%:*}
     git branch "$layer-before-squash" "$layer"
     tip=$(git commit-tree "$layer^{tree}" -p "$below" -F "<message folder>/${layer//\//-}.txt")
     git branch -f "$layer" "$tip"
     git diff --exit-code --stat "$layer-before-squash" "$layer"   # the tree is unchanged
     echo "Squashed into $(git rev-parse --short "$tip"). Replaced: $(git log --format=%h "$was..$layer-before-squash" | tr '\n' ' ')" |
       tee "<message folder>/${pair##*:}.note"
     below=$layer was=$layer-before-squash
   done
   # only when there are layers above; <highest ready> is the last layer squashed:
   git rebase --update-refs --onto <highest ready> <highest ready>-before-squash <top layer>
   git switch <highest ready>   # gh stack push needs a branch of the stack
   gh stack push   # sets its own lease: a commit pushed since the check above is overwritten
   for pair in "${layers[@]}"; do
     gh api repos/<PR repo>/issues/"${pair##*:}"/comments -F body=@"<message folder>/${pair##*:}.note"
   done
   EOF
   ```

4. When it stops:
   - **"is missing or has commits <layer> lacks"**: nothing was rewritten. Push a layer that is missing on GitHub. Otherwise pull those commits into the layer, review them, and ask for the owner's OK again, since the PR changed after it.
   - **While it squashes the layers**, before the last `.note` file: point each layer that has a backup at it (`git branch -f <layer> <layer>-before-squash`), delete the backups, fix the cause and run the block again.
   - **After the last `.note` file**: do not run it again. Run the commands left and post the notes still missing. When `gh stack push` is among them, `git fetch origin` first: if that brings new commits on a layer, do not push, and tell the owner.
   - **"a backup is left"**: an earlier run stopped at one of the two points above; finish it that way. If it did finish, delete the backup.

   Then "Check every layer", and delete the backups (`git branch -D <layer>-before-squash`).

### Land layers together

GitHub merges a stacked PR together with every open PR below it, as one operation, and a squash merge leaves one commit per PR. So one merge of the highest squashed layer lands it with all below it.

1. "Squash the layers" first. Without it, the merge joins the commit messages of each PR that has several: the merge box takes no message per PR of a group.
2. When the checks are green, the owner opens the highest squashed PR and picks **Squash and merge**. The merge box must list the PRs below it; when it does not, the PRs are not linked as a GitHub stack: run `gh stack sync`, or land them one at a time.

### Check every layer

After every sync, rebase, squash or push, for each layer and the layer below it. For the bottom layer, the layer below is the point it branched from: `git merge-base origin/<default branch> <bottom>`, after `git fetch origin`. The default branch moving on is not a fault; the bottom is rebased onto it only when GitHub shows a conflict or "Rebase stack", or the owner asks.

- `git merge-base --is-ancestor <layer below> <layer>` succeeds;
- `git log --oneline <layer below>..<layer>` lists only this layer's own commits;
- the command in `AGENTS.md` "Agent workflow", key `Verify`, passes on the layer's tip: a rebase can break a layer above without a conflict;
- the size command of `idoud:implement-issue` "The PR rules", run as `git diff --numstat <layer below>...<layer> …` with the exclusions of `AGENTS.md` "Agent workflow", key `Size exclusions`, still prints the limit of key `PR size limit` (1000 by default) or less.

A layer that fails one is not ready for review or merge: fix the stack before anything else.

Merging is the owner's call: leave the stack's merge to them.

## 5. Report

Paste the output of `gh stack view --short`, with each layer's issue, review record link and blocking findings. Then say what waits for the owner.

After each merge, `idoud:land-stack` checks what landed and the next layer's base and tree, and writes the next squash messages in a short session.

This session now holds every layer's plan, reports and reviews, and each turn re-reads all of it: a one-line turn such as "#n merged, next PR" costs as much as the session is long. Write a handoff note (`idoud:handoff`) with the stack's worktree, branches, PRs, record links and open questions, and suggest the owner run the fix and merge rounds from a fresh session that starts from it. Once the whole stack merges, remove its worktree with `git worktree remove <worktree>` (no `--force`: if it refuses, report what is left in it), then delete this stack's layer branches, and any `-before-squash` backup, by name with `git branch -D`, only for layers whose PR is merged. Do not run `commit-commands:clean_gone`: it force-removes the worktree and branch of every gone branch in the repo, the owner's and other chains' included.
