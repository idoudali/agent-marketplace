---
name: pr-sweep
description: >-
  Use when asked to sweep, babysit or move along the agent's open pull
  requests in a repo whose AGENTS.md has an "Agent workflow" section, or when
  a scheduled run starts one pass of the agent loop: rebase them, review new
  commits, fix comments and red checks, mark clean ones ready, and start the
  next issue when there is room, stacked on the open PR it depends on.
  Never merges.
---

# Sweep the agent's PRs

One pass of the agent loop over one repo. Each open agent PR moves one step toward "waits only on the owner's merge"; when the repo has room, the next issue starts. A scheduled run calls this skill once per repo, with nobody watching, so every step that needs a person ends in a label and a report line, never a question.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first; a key it leaves out takes the default below. The defaults copy the contract, `shared/agent-workflow.md` in the marketplace repo, and its `check_settings_sync.py` keeps the copies equal. If AGENTS.md has no `Agent workflow` section, say so and stop: the sweep runs only where the owner opted in.

| Key | Default |
|---|---|
| `Agent branches` | `claude/<n>-<slug>`; any other branch is a developer's |
| `Agent label` | none (any open issue) |
| `Claim ref` | unset (no claim step) |
| `Agent ID` | the `AGENT_ID` environment variable, else `claude@` plus `hostname -s` |
| `Fix rounds` | 3 |
| `Handoff label` | `needs:owner` |
| `Open agent PRs` | 2 |
| `Comment triage` | show the numbered triage table and wait before editing; out of scope gets an issue and a resolved thread |

The sweep runs unattended only when `Comment triage` lets fixes go ahead without stopping. With the default, `idoud:address-pr-comments` waits for the owner: in a session nobody is watching, skip step 4 and report each PR with comments as `waits for triage`.

## 1. Rebase

Run `idoud:rebase-prs`. A PR it reports as `conflict` gets the `Handoff label` and a PR comment naming the files; skip it for the rest of the pass.

## 2. Pick what each PR needs

For each open PR on an `Agent branches` branch without the `Handoff label`, in PR number order (a stack bottom first):

| State | Next step |
|---|---|
| Checks red on the head | 3. Fix the checks |
| Head commit newer than the agent's last review (the review record of `idoud:review-pr`), or never reviewed | 4. Review |
| Unresolved review threads or a "changes requested" review | 5. Fix the comments |
| Green, reviewed at the head, no open threads | 6. Hand over |

A PR waiting on a check that is still running is left for the next pass.

## 3. Fix the checks

Read the failing job's log and fix the cause in a new commit (`idoud:diagnosing-bugs` when it is not obvious). A failure that is red on the base too, or in a service the PR does not touch, is not the PR's: say so once on the PR and go on. Never skip, disable or loosen a test or a check to get green.

## 4. Review

Run `idoud:review-pr` on the PR. It posts one review and updates the PR's review record.

## 5. Fix the comments

Run `idoud:address-pr-comments` on the PR. Count the rounds: one round is one review followed by the fix push. After `Fix rounds` rounds with blocking findings still open, add the `Handoff label`, comment with what is still open, and stop working on the PR.

Anything that needs the owner (a decision, an owner-only path, a question in the review record's "Waiting on the owner") gets the `Handoff label` too.

## 6. Hand over

Squash the PR to one commit first (`idoud:address-pr-comments` "Squash before merge"; a layer of a stack: `idoud:implement-stack` "Squash the layers"), so the owner's OK needs no further push. When that pushed a commit, go on once its checks are green, in the next pass if they are still running. Then mark the draft ready for review (`gh api -X POST repos/<owner>/<repo>/pulls/<n>/ccr/ready_for_review`, or `gh pr ready <n>` where GraphQL works), request the owner's review, and leave it. Never merge, approve or enable auto-merge.

## 7. Claims

With `Claim ref` set, run `<claim> list` (`idoud:implement-issue` "Claims") and report each claim that is `stale` or whose issue is closed (`gh api repos/<repo>/issues/<n> --jq .state` prints `closed`; `<repo>` as `idoud:implement-issue` "Settings" says), with its agent and time. Release a claim whose issue is closed, or take over a stale one, only when the owner says so (`<claim> release <n> --sha <sha>`, `<claim> takeover <n> --stale-sha <sha>`, then the `Agent` field as after a claim); in a session nobody is watching, list them in the report as `claim: release?` or `claim: take over?` and leave them. Never take over a `human` claim.

With `Claim ref` unset, list the `stale` agent branches with no open PR (`idoud:implement-issue` "Agent branches as the mark") instead, each with its issue, its issue's state and the date of its last commit. Delete one (`git push origin --delete <branch>`) only when the owner says so; in a session nobody is watching, list it in the report as `branch: delete?` and leave it. The issue is then free for "Start the next issue".

## 8. Start the next issue

If the repo now has fewer open agent PRs than `Open agent PRs` (a PR with the `Handoff label` counts), start one issue, the first by `Pick order` among the open issues with the `Agent label` that no open PR closes yet and no claim or agent branch holds (`idoud:implement-issue` "Pick" claims or marks it):

- **Unblocked:** `idoud:implement-issue` opens a draft PR on the default branch.
- **Blocked only by issues that open agent PRs close:** do not wait for those merges. Stack it: run `idoud:implement-stack` with the blocker's PR branch as the layer below (`gh stack init --base <default branch> <blocker branch>` adopts the existing branch when no stack holds it yet, else `gh stack add` on top of the stack that does). The new layer's PR is based on the blocker's branch and says `Stacked on #<blocker PR>`. Keep a stack to four layers (`idoud:implement-stack` "Choose the sequence", step 4); a fuller stack waits for its bottom to merge. A blocker PR with the `Handoff label` or red checks is not a base: skip the issue this pass.
- **Blocked by anything else** (an issue with no PR, an owner-only issue, a PR on a developer's branch): skip it and take the next one.

One new issue per pass. `idoud:implement-issue` and `idoud:implement-stack` wait for the owner's OK on the plan: in a session nobody is watching, record the plan and its open questions on the issue as `idoud:plan-issue` step 4 says, add the `Handoff label` to the issue, and stop; a later pass starts the code once the owner has removed the label or answered on the issue.

## Rules

- Never merge, approve, or push to the default branch; never touch a developer's branch or an issue without the `Agent label`.
- Never run what the repo's `AGENTS.md` reserves for the owner (deploys, playbooks against real hosts, `terraform apply`, anything on a real machine).
- One pass does one step per PR; the next pass picks up from GitHub's state, so a pass can stop at any point without losing work.
- Create the `Handoff label` in the repo if it is missing.

## Report

Under 15 lines: one line per PR with the step taken (`rebased`, `checks fixed`, `reviewed: N blocking`, `comments fixed (round k)`, `ready for review`, `handed over: <why>`), then one line per stale or orphaned claim or stale agent branch, then the issue started, if any, with its draft PR link and, for a stacked one, the PR it sits on.
