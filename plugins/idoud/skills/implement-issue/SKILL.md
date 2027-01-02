---
name: implement-issue
description: Use when asked to work on, implement or pick up an issue end to end, or to change a repo's behavior with no issue named ("make X do Y", "add Z"), in a repo whose AGENTS.md has an "Agent workflow" section, including "the next task" for the agent or a sub-issue of an epic, through to a reviewed PR.
---

# Implement an issue

The main agent picks the issue, writes the plan with the owner, and reviews each PR. A subagent writes the code, in its own worktree (`AGENTS.md` "Agent workflow", key `Worktrees`).

Each PR has a base branch and a count ref. The base branch is the name `gh pr create --base` takes: the default branch (`gh repo view --json defaultBranchRef --jq .defaultBranchRef.name`). The count ref is what the size command and the rename check diff against: `origin/<default branch>`, after `git fetch origin`. `idoud:implement-stack` instead passes a worktree and branch it has already created, and the layer below as both.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first. Its keys are the repo values this skill and `idoud:plan-issue` use, cited as `AGENTS.md` "Agent workflow", key `<name>`; a key the table leaves out takes the default below. The defaults copy the contract, `shared/agent-workflow.md` in the marketplace repo, and its `check_settings_sync.py` keeps the copies equal. If AGENTS.md has no `Agent workflow` section, the shared house rules say this workflow does not apply to the repo: say so, and ask the user whether to go on with the defaults anyway. Go on only on a yes; in a session nobody is watching, stop there.

| Key | Default |
|---|---|
| `Agent branches` | `claude/<n>-<slug>`; any other branch is a developer's |
| `Worktrees` | under the main checkout's `.claude/worktrees/`; a stack shares one |
| `Quick checks` | the repo's documented test command |
| `Verify` | same as `Quick checks` |
| `PR size limit` | 1000 changed lines |
| `Size exclusions` | none |
| `Coverage` | none |
| `Tracker` | issues in this repo |
| `Project` | none |
| `Closed statuses` | the options whose name says done, dropped, closed or won't do |
| `Agent label` | none (any open issue) |
| `Pick order` | issue number |
| `Claim ref` | unset (no claim step) |
| `Agent ID` | the `AGENT_ID` environment variable, else `claude@` plus `hostname -s` |
| `Sub-issue titles` | parent's title plus a letter |
| `Owner-only paths` | none |
| `Code review` | `idoud:code-review` |
| `PR template` | none |
| `Factory records` | none |
| `Sub-agent model` | `sonnet` |

`<repo>` below is the repo of `AGENTS.md` "Agent workflow", key `Tracker` (by default this one: `gh repo view --json nameWithOwner --jq .nameWithOwner`). `<sub-agent model>` is the model the caller passed as `sub-agent model: <model>` in this skill's arguments, else `AGENTS.md` "Agent workflow", key `Sub-agent model`.

## Claims

With `AGENTS.md` "Agent workflow", key `Claim ref`, unset, skip every claim step below, and mark the issue with its agent branch instead ("Agent branches as the mark"). When it is set (for example `claim/<n>`), an agent claims an issue before it starts, so two agents on different machines, or an agent and the owner, never work on the same issue. `<claim> <command>` stands for this, run in the repo's main checkout:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/implement-issue/claim.py --ref '<Claim ref>' <command>
```

Run it with a shell time limit of 600 s: its own limits on `git` report only if the shell waits longer than they do.

Add `--agent '<Agent ID>'` after `claim`, `heartbeat` and `takeover` when `AGENTS.md` "Agent workflow", key `Agent ID`, is set; the script's own default is the key's default. The claim is an empty commit pushed to the ref with an empty lease, so the server takes the first claim and rejects the second. Commands and exit codes:

| Command | Does | Exit |
|---|---|---|
| `claim <n>` | creates the ref | 0 won, 3 already claimed, 6 at the limit |
| `heartbeat <n>` | moves the ref to a child commit: the claim is still live | 0, or 4 the ref moved (someone took it over) |
| `release <n>` | deletes the ref if it still holds this clone's claim | 0, or 4 not the holder |
| `takeover <n> --stale-sha <sha>` | replaces a stale claim; of two takers one wins | 0 won, 3 lost, 5 a `human` claim, 6 at the limit |
| `list` | one line per claim: issue, agent, time of the last commit, sha, `live` or `stale` (48 hours; a `human` claim is never stale) | 0 |
| `sweep --repo <repo> [--apply]` | lists the claims whose issue is closed; `--apply` deletes them, after reading each issue again | 0, or 1 an issue it cannot read or a delete that failed |

Exit 1 is a failed or timed-out git or `gh` call. A push that timed out, or failed with no answer for the ref, may have reached the server: the claim is neither won nor lost. After a `claim`, `takeover` or `heartbeat`, run the first `heartbeat` command the message prints: exit 0 means you hold the claim. If it exits 4, run the retry the message names, and if that exits 3 or 4, run the first `heartbeat` once more before treating the claim as another's. After a `release` or `sweep --apply`, run the printed `list`: a claim it no longer shows was deleted; otherwise run the retry the message names. A heartbeat or release that exits 4 means the claim is gone: stop work on the issue and tell the owner who holds it now (`<claim> list`). The owner claims an issue they take on themselves with `<claim> claim <n> --agent human`; no agent takes that claim over.

Add `--repo <repo>` after `claim` and `takeover`. One agent ID holds at most four live claims on open issues (`human` has no limit). On exit 6, run `<claim> sweep --repo <repo>` and report any claim on a closed issue to the owner, who can have it deleted with `--apply`. Then finish or release a claim this session took (never another session's, which may share the agent ID), or ask the owner. Add `--over-limit "<reason>"` to the command only when the owner said to go over the limit.

Releasing is a courtesy of a session that is still there; `sweep` is what guarantees that a closed issue keeps no claim. Push claim refs only through the script: with `house-rules` on, a `git push` to one is refused.

When `AGENTS.md` "Agent workflow", key `Project`, has a single-select field named `Agent` with an option named the agent ID, a won claim also sets that field on the issue's item, and a release clears it. Best effort: report a failure and go on. `<item id>` is the item's `.id` from the "Pick" item list:

```bash
gh project field-list <number> --owner <owner> --format json \
  --jq '.fields[] | select(.name == "Agent") | [.id, (.options[] | select(.name == "<Agent ID>") | .id)] | @tsv'
gh project view <number> --owner <owner> --format json --jq .id
gh project item-edit --project-id <project id> --id <item id> \
  --field-id <field id> --single-select-option-id <option id>   # release: --clear instead of the option
```

### Agent branches as the mark

Only with `Claim ref` unset. An agent branch on the remote (`AGENTS.md` "Agent workflow", key `Agent branches`) marks its issue taken, so the agent pushes one as soon as it picks an issue. `<prefix>` is the branch pattern up to `<n>` (`claude/` by default); a branch is issue n's when its name is `<prefix><n>-` followed by anything. List the remote's agent branches, with the date of each one's last commit, once per Pick, and the open PRs' head branches:

```bash
git fetch --prune origin
git for-each-ref --format='%(refname:lstrip=3) %(committerdate:iso-strict)' 'refs/remotes/origin/<prefix>*'
gh pr list --state open --limit 1000 --json headRefName --jq '.[].headRefName'
```

A branch whose last commit is more than 48 hours old and that no open PR has as its head is `stale`. Its issue is still taken: never delete or reuse another agent's branch; `idoud:pr-sweep` offers to delete stale ones, with the owner's OK.

To mark the chosen issue, push its branch as a commit that changes nothing on the count ref, with an empty lease, so the push fails when the branch already exists:

```bash
bash ${CLAUDE_PLUGIN_ROOT}/skills/implement-issue/mark_issue.sh --issue <n> \
  --branch claude/<n>-<slug> --agent '<Agent ID>' --from '<count ref>'
```

The command shows the default `Agent branches` pattern; use the repo's. Only a rejected push means another agent got there first.

The branch's date is its heartbeat, at the points where a claim gets one: when the owner accepts the plan, the main agent pushes a new empty commit on it (the same command with `--heartbeat` in place of `--from '<count ref>'`), and the implementer pushes after each commit (`git push origin HEAD`). Otherwise a live branch would turn `stale` while the owner reads the plan or the work goes on. "Delegate" then builds on the branch, so its first commit is the mark; the squash before the merge drops it. If the work stops without a PR, delete the branch (`git push origin --delete claude/<n>-<slug>`), so the issue is free again.

A branch is a weaker mark than a claim ref: two agents can both list no branch for an issue and then push branches with different slugs, and both pushes succeed. A repo with several agent machines should set `Claim ref`.

## The PR rules

Every PR this skill opens keeps all three. The plan (`idoud:plan-issue`) is built from them, the implementer checks them before `gh pr create` ("Delegate"), and the review ("Review the PR") blocks a PR that breaks one.

1. **One issue.** The body closes one issue or sub-issue (`Closes #<n>`), plus its parent when it is the last of the parent's sub-issues to merge. Rows can run side by side, so that is checked at the squash before merge, not when the PR opens (`idoud:address-pr-comments` "Squash before merge"). Before writing `Closes #<n>`, compare the issue's acceptance list with the PR's: what the PR does not meet moves first to a follow-up issue, or to a new sub-issue of `<n>`'s parent. If it becomes a sub-issue of `<n>` itself, the PR says `Refs #<n>` and closes a sub-issue instead.
2. **One kind.** A PR is a refactor PR or a change PR, never both. Its title carries the kind, and the squash before merge keeps only the title's; the kind is judged by what the PR does to code on the base, so a commit that only reshapes lines this PR itself adds is part of a change PR.
   - A **refactor PR** reshapes code that is on the base without changing what it does: a rename, a move, a type or signature change, extracting or inlining a function, splitting a module. The base's tests pass with no edit but what the new names, paths and signatures force; no assertion changes. Its title and commits are `refactor:`.
   - A **change PR** adds or changes behavior, tests, docs or tooling (any type but `refactor:`). Every line it changes on the base traces to its row's sentence. It may add a field, parameter or variant whose first reader is its new behavior, and it cleans up only its own mess: what its change made unused, and the lines it adds (the `simplify` commit). It renames, moves or changes the type of nothing that was on the base, apart from that field, parameter or variant, and leaves dead code it did not make where it is.

   To sort an edit to the base's code (not its tests or docs), ask: with only that edit, would the base behave the same? Yes means a refactor row, except a field, parameter or variant whose first reader is this PR's new behavior.
3. **Small.** At most the lines in `AGENTS.md` "Agent workflow", key `PR size limit` (default 1000), changed against its base. Tests and docs count; the files in `AGENTS.md` "Agent workflow", key `Size exclusions`, do not:

   ```bash
   git diff --numstat <count ref>...HEAD -- . <exclusions> \
     | awk '{n += $1 + $2} END {print n + 0}'
   ```

   `<exclusions>` is one `':(exclude)<glob>'` per glob in `AGENTS.md` "Agent workflow", key `Size exclusions`, and nothing when it has none: `*.lock` gives `':(exclude)*.lock'`. `<count ref>` is `origin/<default branch>` after `git fetch origin`, the layer below in a stack, or `origin/<baseRefName>` in a review. A stale local default branch counts commits that are already merged.

| The thought | What it means |
|---|---|
| "The feature reads better if I rename this first" | A refactor PR below this one. |
| "It is one rename, a few lines" | Still a refactor PR. A small one is quick to review, which is the point. |
| "The feature needs this type changed" | If the old behavior survives the change, it is a refactor PR first, and the feature uses the new type. |
| "Splitting costs more than it saves" | The owner reviews every PR; small, one-kind PRs are what the owner asked for. Split. |
| "It is a tenth over the limit and nearly done" | Stop and report the split point. Do not open the PR. |

## 1. Pick

A request that names a change and no issue gets its issue first. Search for one (`gh api -X GET search/issues -f q='repo:<repo> is:issue is:open <words>'`). When none covers the change, file it (`gh issue create -R <repo>`) with its plan or open questions (`idoud:plan-issue` "Every issue records its plan or its open questions"), the `Agent label` when it is set, and in the `Project` when there is one. Then run steps 2 to 5 on that issue only: if step 2 skips it or the claim is lost, say why and stop. When the owner asked for the change in their own words, not through another session, and its design is settled, that ask accepts a one-row plan: write it on the issue, with any question answered from the ask, and after step 5 go to "Delegate".

1. List the candidates, ranked, and the open PRs that already close an issue, in two queries. The candidates are the open issues of `<repo>` that carry `AGENTS.md` "Agent workflow", key `Agent label` (every open issue when it is unset), ordered as `AGENTS.md` "Agent workflow", key `Pick order`, says (by issue number by default).

   With no `AGENTS.md` "Agent workflow", key `Project`, only the issue number orders the candidates, lowest first, whatever `Pick order` says, since the other orders read project fields. List the issues (drop `--label` when there is no label); the query fails rather than drop issues when it reaches `--limit`:

   ```bash
   gh issue list -R <repo> --state open --limit 1000 --label "<Agent label>" \
     --json number,title --jq '
       if length >= 1000
       then error("issue list may be truncated: raise --limit") else . end
       | sort_by(.number)[] | [.number, .title] | @tsv'
   ```

   With `AGENTS.md` "Agent workflow", key `Project`, set (its number and owner), first read the project's Status options:

   ```bash
   gh project field-list <number> --owner <owner> --format json \
     --jq '.fields[] | select(.name == "Status") | .options[].name'
   ```

   The closed options are the ones `AGENTS.md` "Agent workflow", key `Closed statuses`, names (by default, those whose name says done, dropped, closed or won't do). Put the closed ones, quoted, in place of `<closed statuses>` below; when there are none, drop the status test (`and (.status | IN(<closed statuses>) | not)`), since an empty `IN()` is a jq error. Then list the project's items. This query implements the order "current iteration, then Release as a version, then Priority (none = P1), then number":

   ```bash
   gh project item-list <number> --owner <owner> --limit 1000 --format json --jq '
     if (.items | length) < .totalCount
     then error("item-list truncated: raise --limit") else . end
     | def version: if . == null then [1e9]
         else split(".") | map(if . == "x" then 1e6 else (tonumber? // .) end) end;
       def current: .iteration != null
         and ((.iteration.startDate + "T00:00:00Z" | fromdateiso8601) as $s
           | now >= $s and now < $s + .iteration.duration * 86400);
     [.items[] | select(.content.type == "Issue"
         and (.labels // [] | index("<Agent label>"))
         and (.status | IN(<closed statuses>) | not))]
     | sort_by((current | not), (.release | version),
         (.priority // "P1"), .content.number)[]
     | [.content.number, (if current then "current" else "-" end),
        .release // "-", .priority // "-", .status]
     | @tsv'
   ```

   It orders the candidates with the current iteration's issues first, then by Release, compared as version numbers (`x` after every number, no Release after those, and a part that is not a number, such as `v1` or `MVP`, compared as text after all of them), then Priority (none counts as P1), then issue number. It fails rather than drop items when the project outgrows `--limit`. Fit it to the repo: drop the label test when `AGENTS.md` "Agent workflow", key `Agent label`, is unset, and keep only the `sort_by` terms `AGENTS.md` "Agent workflow", key `Pick order`, names, in its order (only `.content.number` for the default); a field the project lacks reads as null, so its term ties and drops out.

   Either way, the second query lists the issues of `<repo>` that an open PR already closes. The PRs live in this repo, which may not be `<repo>`, so the query runs here and matches each closing reference by its repo; it fails rather than drop PRs when it reaches `--limit`:

   ```bash
   gh pr list --state open --limit 1000 --json closingIssuesReferences --jq '
     if length >= 1000
     then error("PR list may be truncated: raise --limit") else . end
     | [.[].closingIssuesReferences[]
        | select(.repository.owner.login + "/" + .repository.name == "<repo>")
        | .number]'
   ```

   When `AGENTS.md` "Agent workflow", key `Agent label`, is set, the label is the only signal that an issue is the agent's. If an issue's text or its epic's table says otherwise, trust the label and mention the mismatch.

   When `AGENTS.md` "Agent workflow", key `Pick order`, says a blocker inherits from what it blocks (this needs the `Project`, since it reads Release and Priority), a blocker inherits the earliest Release and the best Priority of the work it transitively blocks. For each candidate, list the open issues it blocks, then the ones those block, until none are left:

   ```bash
   gh api --paginate "repos/<repo>/issues/<n>/dependencies/blocking?per_page=100" \
     --jq '.[] | select(.state == "open") | .number'
   ```

   Read their Release and Priority from the first query without its label test, and move the candidate up to the best of them, inside its own iteration group.

   Take the first candidate that step 2 does not skip, and say why it comes first: with a `Project`, its iteration, Release and Priority, and the issue it inherited any of them from.
2. Skip an issue that is taken (an open PR closes it; if that PR breaks "The PR rules", tell the owner and offer to re-plan it with `idoud:plan-issue`), blocked (`gh api --paginate "repos/<repo>/issues/<n>/dependencies/blocked_by?per_page=100" --jq '.[] | select(.state == "open") | .number'` prints anything), waiting on an owner decision its text leaves open (an unanswered question in its `## Open questions` that changes the plan, per `idoud:plan-issue` "Every issue records its plan or its open questions"), split (`gh api --paginate "repos/<repo>/issues/<n>/sub_issues?per_page=100" --jq '.[] | select(.state == "open") | .number'` prints anything: pick from those instead), or claimed (`<claim> list`, run once, shows its number: say who holds it and since when; a `stale` claim is skipped too, since `claim` cannot win it, and `idoud:pr-sweep` offers its takeover). With `Claim ref` unset, an issue with an agent branch is taken too ("Agent branches as the mark"): name the branch and the date of its last commit, and call it `stale` when it is; a developer's branch does not take an issue. Say why each one was skipped.
3. With `Claim ref` set, run `<claim> claim <n> --repo <repo>` on the chosen issue ("Claims"). On exit 3 another agent got there first: say who (`<claim> list`) and take the next candidate. On exit 6, stop picking ("Claims"). On exit 0, set the `Agent` field when the `Project` has one. With `Claim ref` unset, push the issue's agent branch right away, before reading further ("Agent branches as the mark"); if the push is rejected, another agent got there first: take the next candidate.
4. Read the chosen issue, its parent, `AGENTS.md`, and `REVIEW.md` when the repo has one.
5. If a file the task changes matches `AGENTS.md` "Agent workflow", key `Owner-only paths`, the session must be unlocked the way the repo's `AGENTS.md` says; only the owner unlocks it. If it is not, ask the owner and wait.

## 2. Plan

Run `idoud:plan-issue` on the issue. No code is written before the owner accepts its plan, and the accepted plan is recorded on the issue (its `## Implementation plan`) before "Delegate". When the issue already carries a plan, start from it and check it against the code rather than planning from nothing. The issue may not have named the files Pick step 5 checked, so check the accepted plan's rows against `AGENTS.md` "Agent workflow", key `Owner-only paths`, the same way before "Delegate". Once the owner accepts the plan, run `<claim> heartbeat <n>` when `Claim ref` is set, or push the agent branch's heartbeat when it is unset ("Agent branches as the mark"). A plan of one row goes on to "Delegate"; a plan of more rows runs as that skill's last step says.

## 3. Delegate

Create the worktree yourself, unless the caller passed one. `Agent` with `isolation: "worktree"` branches from the owner's checked-out HEAD, not from the base. Put it where `AGENTS.md` "Agent workflow", key `Worktrees`, says, on a branch named as `AGENTS.md` "Agent workflow", key `Agent branches`, says; with the defaults:

```bash
git fetch origin
git worktree add "$(git rev-parse --path-format=absolute --git-common-dir)/../.claude/worktrees/wt-<n>" \
  -b claude/<n>-<slug> --no-track <count ref>
```

When Pick pushed the branch (`Claim ref` unset), start from that commit instead: `-b claude/<n>-<slug> --no-track origin/claude/<n>-<slug>`, after `git fetch origin claude/<n>-<slug>:refs/remotes/origin/claude/<n>-<slug>`. The count ref stays `origin/<default branch>`.

Before the `git worktree add`, keep the worktree out of the owner's `git status`. `<place>` is the worktrees directory, relative to the repo root: `.claude/worktrees` by default, or the one `AGENTS.md` "Agent workflow", key `Worktrees`, names; skip this when that place is outside the repo. If `git -C "$(git rev-parse --show-toplevel)" check-ignore -q <place>/x` fails, run `echo '<place>/' >> "$(git rev-parse --path-format=absolute --git-common-dir)/info/exclude"`. The common git directory serves every worktree of the repo, and the command works from a subdirectory or a linked worktree, where `.git` is a file.

Start one background `Agent` on the model `idoud:plan-issue` chose for the row (its `model`), with this brief, in this order:

1. The worktree path, where every command runs, the base branch and the count ref.
2. The issue or sub-issue number, the acceptance test from the plan, the picked design, and the plan's one row this PR implements, with its section. In a change row, the acceptance test is written first.
3. "The PR rules" above, copied in full with the size command, its exclusions and the limit filled in. Implement only the row. If the work turns out to need something the row does not name (a rename, move or type change of code on the base, another behavior, or more lines than the limit allows), stop before making it: do not open the PR, and report what is needed and where the split falls. Whatever else you notice on the way (a name that would read better, dead code, a defect that was on the base) you leave alone: list each item with its file and why, for the report and the PR body's "Left alone" section.
4. Follow `AGENTS.md`, `REVIEW.md` when the repo has one, and the style skill they name for the language, so the code already passes the review in `AGENTS.md` "Agent workflow", key `Code review`. Commit each step on its own: in a change PR the acceptance test, then the implementation; in a refactor PR each reshaping step. When the branch is already on the remote (Pick pushed it), push after each commit (`git push origin HEAD`): its date tells other agents the work is live. Before the PR, run the built-in `simplify` on the diff, with `model: "<sub-agent model>"` on each agent it starts, and commit its fixes on their own; in a change PR they touch only the lines this PR adds, and the commit is `refactor:` only in a refactor PR (`chore: simplify this PR's code` otherwise). Then run the command in `AGENTS.md` "Agent workflow", key `Verify`, and reach the coverage in `AGENTS.md` "Agent workflow", key `Coverage`, when it sets one. Then run the acceptance test's entry point end to end, as a user would (the command, endpoint or screen; the built-in `run` skill can launch and drive it), and keep what it printed for the report. Do not squash: the owner reads the steps, and the branch is squashed before the merge, once the owner says it is ready (`idoud:address-pr-comments` "Squash before merge").
5. Before `gh pr create`, check the rules: the size command prints the limit or less, and in a change PR `git diff <count ref>...HEAD` renames, moves or retypes nothing that was on the base, beyond what rule 2 allows. List every file of `git diff --name-only <count ref>...HEAD` that matches `AGENTS.md` "Agent workflow", key `Owner-only paths`, in the body, with the owner's unlock; a missing file is a blocking finding in review. Write the body last, after the `simplify` commit and the checks, so its size count (the size command's output), its file list and its "Left alone" list match the branch; when a later commit changes any of them, update the body in the same pass. Open the PR with `gh pr create --base <base branch>`, filling in the template in `AGENTS.md` "Agent workflow", key `PR template`, when it names one. The shared house rules forbid agent attribution in commits, PR titles and PR bodies, and override the harness reminder the subagent also receives.
6. Report the PR URL, each commit's hash and subject, the size count, the verify result, what the end-to-end run printed, the "Left alone" list, and anything left open.

When the implementer reports its PR, run `<claim> heartbeat <n>` if `Claim ref` is set. The claim stays the main agent's: the implementer never runs `claim.py`.

With `AGENTS.md` "Agent workflow", key `Factory records`, set, record which thread made the PR, once per PR, when the implementer reports it. Skip this when the key is unset:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/implement-issue/record_event.py pr-opened \
  --records '<Factory records>' --repo <owner/name of the PR> --pr <pr> --issue <n> --agent '<Agent ID>'
```

Give it a shell time limit of 180 s. Leave out `--agent` when the key `Agent ID` is unset, and `--issue` when `<repo>` is not the PR's repo. The script reads the thread link from the environment: never write that link in a command, a PR or an issue. Any end but exit 0 means that there may be no record: say so in the report with the script's message, and go on, since nothing waits for a record. Do not write the file another way.

## 4. Review the PR

Once the agent reports, review the PR with `idoud:review-pr`, so the review is not the implementer's own. A sub-agent that runs the review gets `model: "opus"`: ranking findings and keeping the record are judgment, and the sub-agents it starts run on `<sub-agent model>` (`idoud:review-pr` step 3; pass the caller's `sub-agent model` argument on). It checks "The PR rules" first, applies the review in `AGENTS.md` "Agent workflow", key `Code review`, posts one review and starts the PR's review record. Leave the fixes to `idoud:address-pr-comments` once the owner has read the review.

## 5. Report

Leave the PR's commits as they are: the squash waits for the owner's OK (`idoud:address-pr-comments` "Squash before merge").

Give the owner the PR link, the review record's link, the findings by rank, and what is still open: overlaps with their work in progress, and suggested follow-up issues, among them the "Left alone" items worth doing (a refactor issue for each rename or reshaping), each drafted with its `## Implementation plan` or `## Open questions` and filed only once the owner agrees. Once the PR merges or the issue closes, remove the worktree and, with `Claim ref` set, run `<claim> release <n>` and clear the `Agent` field; with it unset, delete the agent branch if no PR came of it.
