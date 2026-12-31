---
name: rebase-prs
description: >-
  Use when asked to rebase, refresh or update the agent's open pull requests
  that are behind their base, after a merge to the default branch, or as the
  first step of idoud:pr-sweep, in a repo whose AGENTS.md has an "Agent
  workflow" section. Never for a developer's branch.
---

# Rebase the agent's open PRs

Bring each of the agent's open PRs up to date with its base, so its checks and review run against what it will merge into. A developer's PR is listed, never touched.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first; a key it leaves out takes the default below. The defaults copy the contract, `shared/agent-workflow.md` in the marketplace repo, and its `check_settings_sync.py` keeps the copies equal. If AGENTS.md has no `Agent workflow` section, say so, and ask the user whether to go on with the defaults anyway. Go on only on a yes; in a session nobody is watching, stop there.

| Key | Default |
|---|---|
| `Agent branches` | `claude/<n>-<slug>`; any other branch is a developer's |
| `Worktrees` | under the main checkout's `.claude/worktrees/`; a stack shares one |
| `Quick checks` | the repo's documented test command |

## 1. List

```bash
gh api "repos/<owner>/<repo>/pulls?state=open&per_page=100" \
  --jq '.[] | [.number, .head.ref, .base.ref, .draft] | @tsv'
```

For each PR, `gh api repos/<owner>/<repo>/compare/<base>...<head> --jq '[.behind_by, .ahead_by] | @tsv'` says how far behind it is. Keep the PRs whose head branch matches `Agent branches` and whose `behind_by` is above 0. A PR whose base is another open PR's branch is a stack layer: handle the stack as one, bottom first.

## 2. Rebase

Work in the PR's worktree (`Worktrees`); create it from the branch if there is none. Never rebase in the owner's checkout.

First `git fetch origin`, then `git merge --ff-only origin/<head>` on the branch, or on each layer of a stack: a commit someone else pushed is then rebased too, not overwritten.

When it refuses, the two have diverged. Compare their patches:

- `git log --oneline --cherry-pick --right-only <head>...origin/<head> ^origin/<default branch>` lists the commits missing here, and `git log --oneline --cherry-pick --left-only <head>...origin/<head>` those missing on GitHub. If either prints one, stop and report the PR.
- Both print nothing: only the base differs. `git reset --keep origin/<head>` and go on.

- **A single PR:** `git rebase origin/<base>`, then `git push --force-with-lease --force-if-includes origin <head>`.
- **A stack:** with `gh stack` available, `gh stack sync`, then `gh stack rebase` and `gh stack push` (`idoud:implement-stack` "Keep the stack in line"). Without it, rebase each layer onto the new head of the layer below with `git rebase --onto <new lower head> <old lower head> <head>`, bottom first, and push each the same way.

Keep the PR's commits as they are: review fixes stay separate commits until the owner says the PR is ready to merge (house rules).

**On a conflict:** resolve it only when both sides are the agent's own change and the right result is clear from the PR's issue. Otherwise `git rebase --abort`, leave the branch as it was, and report the PR and the conflicting files. Never guess a resolution in code the PR did not write.

## 3. Check

After each push, run `Quick checks` in the worktree. A failure that the rebase caused (the base changed an API the PR uses) gets a fix commit on top; any other failure is reported with its first error and left to `idoud:address-pr-comments` or the owner.

## Rules

- Only `Agent branches`. A developer's PR that is behind is listed in the report with "behind by N", nothing more.
- `--force-with-lease --force-if-includes`, never `--force`: after a fetch, the lease alone passes over commits you do not have.
- Never push to the default branch.
- Do not rebase a PR the owner has approved unless asked: a rebase can dismiss the approval. List it instead.

## Report

One line per PR: number, branch, `rebased` / `up to date` / `conflict in <files>` / `checks fail: <first error>` / `developer branch, behind by N` / `approved, left`.
