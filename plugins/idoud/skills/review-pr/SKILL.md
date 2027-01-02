---
name: review-pr
description: Use when asked to review a pull request, re-review one after its fixes, or review the layers of a stack, in a repo whose AGENTS.md has an "Agent workflow" section, including the review step of idoud:implement-issue and idoud:implement-stack. Keeps one review record per PR, so a later round, the fixer and the owner start from what is already settled. Do not use to answer review comments (that is idoud:address-pr-comments).
---

# Review a pull request

The reviewer side of the workflow. The repo's `Code review` skill finds the problems; this skill picks what to post, posts it as one review, and keeps the PR's review record. Change nothing on the PR branch: the fixes belong to `idoud:address-pr-comments`.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first; a key it leaves out takes the default below. The defaults copy the contract, `shared/agent-workflow.md` in the marketplace repo, and its `check_settings_sync.py` keeps the copies equal. If AGENTS.md has no `Agent workflow` section, say so, and ask the user whether to go on with the defaults anyway. Go on only on a yes; in a session nobody is watching, stop there.

| Key | Default |
|---|---|
| `Agent branches` | `claude/<n>-<slug>`; any other branch is a developer's |
| `Worktrees` | under the main checkout's `.claude/worktrees/`; a stack shares one |
| `Quick checks` | the repo's documented test command |
| `Verify` | same as `Quick checks` |
| `PR size limit` | 1000 changed lines |
| `Size exclusions` | none |
| `Coverage` | none |
| `Test paths` | `**/tests/**`, `**/tests.rs`, `**/*_test.rs`, `**/*_tests.rs`, `**/test_support.rs`, `**/snapshots/*.snap` |
| `Tracker` | issues in this repo |
| `Owner-only paths` | none |
| `Code review` | `idoud:code-review` |
| `Second reviewers` | none |
| `Review threads` | the agent resolves the threads it acted on |
| `Sub-agent model` | `sonnet` |

`<PR repo>` is the PR's `owner/name`; `<repo>` is the repo of `AGENTS.md` "Agent workflow", key `Tracker` (by default the PR's). `<sub-agent model>` is the model the caller passed as `sub-agent model: <model>` in this skill's arguments, else `AGENTS.md` "Agent workflow", key `Sub-agent model`.

## 1. Set up

1. `gh pr view <pr> -R <PR repo> --json url,headRefName,headRefOid,baseRefName,isDraft,body`.
2. Look for the PR's record ("The review record"). If there is one, this is a re-review: "Re-review" says what to review.
3. Check the PR out in a worktree of its own, where `AGENTS.md` "Agent workflow", key `Worktrees`, says: `git fetch origin <headRefName> <baseRefName>`, then `git worktree add --detach <place>/review-<pr> <headRefOid>`. Remove it once the review is posted.
4. The diff is `origin/<baseRefName>...HEAD`. In a stack the base is the layer below, so this reviews this layer only. Never diff a stacked PR against the default branch.

## 2. Run the checks

Run the command in `AGENTS.md` "Agent workflow", key `Verify`, in the worktree, and reach the coverage in key `Coverage` when it sets one. CI may skip a draft PR's checks: on a draft, only this run counts as green, and the review says where the checks ran. A failure is a blocking finding.

Name scratch files after the PR (`review-<pr>-checks.log`): parallel reviews share one scratch directory and overwrite each other's files.

## 3. Find

1. Check `idoud:implement-issue` "The PR rules" first: the size command against `origin/<baseRefName>`, the `Closes` lines, every hunk that changes lines on the base, and the changed files that match `AGENTS.md` "Agent workflow", key `Owner-only paths`, each listed in the body. A broken rule is the review: post one blocking finding that names the split, and review the rest once the PRs are split.
2. When the diff changes `.rs` files, build the map of `idoud:review-map` before the code review, in the review worktree, which is checked out at the PR head:

   ```bash
   python3 ${CLAUDE_PLUGIN_ROOT}/skills/review-map/review_map.py --repo <place>/review-<pr> --pr <pr> \
     --test-paths '<globs>' --html <scratch>/review-<pr>-map.html --md <scratch>/review-<pr>-map.md \
     --comment <scratch>/review-<pr>-map-comment.md
   ```

   `--pr` diffs against the PR's base, so a stacked PR maps its own layer only. `<globs>` is `AGENTS.md` "Agent workflow", key `Test paths`, joined by commas. The `--comment` file goes on the PR ("The map comment"). On a change PR, add `--test-first`, with the `--runner` and `--cargo-args` that `idoud:review-map` "Evidence" describes. Read the map's Markdown before the code:
   - Check every `removed`, `switched off` and `meaning changed` row as `idoud:review-map` "Read the map" says. In a refactor PR (`idoud:implement-issue` "The PR rules", rule 2) each such row is a blocking finding: a refactor changes no assertion. A `meaning changed` finding says what the test expected before and what it expects now; the Markdown leaves the assertions out, so take them from the page or the test's diff.
   - A new test that `--test-first` reports as `passes` is a finding: the acceptance test comes first, and fails before the change. When `--test-first` finds no test-only commit before the change, that is a **should** finding on an agent's branch (`AGENTS.md` "Agent workflow", key `Agent branches`), whose acceptance test is committed first (`idoud:implement-issue` "Delegate"), and nothing on a developer's.
3. Run `git status --short` and keep the output. Apply the skill in `AGENTS.md` "Agent workflow", key `Code review`, in review-only mode, then the built-in `simplify` with arguments that make it review only (`review only, apply nothing: <diff target>`). Skip `simplify` when the branch already has its implementer's simplify commit (`idoud:implement-issue` "Delegate", step 4): its four angles are cleanup, and that pass ran them on the same diff. `git status --short` must print the same afterwards; if not, stop and report the changed files.
4. Optional bug pass, for logic that is easy to get wrong (error mapping, state, parsing; not docs): Claude Code's built-in `code-review` skill, which is not `idoud:code-review`, with no `--comment` and no `--fix`, and the worktree's path as its target. Without a target it reviews the session's main checkout, not the worktree. Its findings carry a file, line and failure scenario but no rank. In a trial on two PRs it found one real bug that two review rounds had missed, and re-raised a decided point on each PR, so its findings go through "4. Filter" like the others.
5. Every sub-agent these passes start (the `simplify` angles, the built-in `code-review` finders and checkers) runs on `model: "<sub-agent model>"`: pass it on each `Agent` call. Each searches the diff for one kind of problem; this skill weighs and ranks what they bring back.

## 4. Filter

Before ranking, drop or move each finding:

- A row of the record already covers it (decided, declined, deferred, superseded or fixed): do not raise it again. Raise it only with new evidence, citing the row's ID and saying what is new.
- The faulty lines were added by a layer below: it goes to that layer ("Stacks").
- The lines were on the default branch before this PR or its stack: not this PR's finding. Search the open issues first (`gh issue list -R <repo> --state open --search "<symbol or file>"`), and the "Left alone" lists of open PRs; link what exists instead of raising it again. Otherwise recommend a follow-up issue.
- The same point from two skills: report it once.

## 5. Rank and post

Rank each finding **blocking** (wrong, or breaks a rule or a check), **should** (will hurt later) or **nit** (taste); `idoud:code-review`'s Important maps to blocking or should by impact, and Nit to nit. Size its fix:

| Fix | Post |
|---|---|
| A few lines in one place | An inline comment with a ` ```suggestion ` block |
| Several places in this PR | An inline comment that names the change and the places |
| Bigger than this PR | A comment that recommends a follow-up issue and says what it covers |

On a file that matches `AGENTS.md` "Agent workflow", key `Owner-only paths`, the owner writes the fix: the comment names it in words (the construct and where it goes) and carries no ` ```suggestion ` block, whatever its size.

A finding waits for the owner only when it is a real judgment call: two fixes that change behavior a user sees, a departure from the issue, or a decision the repo records as binding. Give the options and a recommendation. Every other finding takes its recommended fix, and the fixer goes ahead without asking.

When `AGENTS.md` "Agent workflow", key `Second reviewers`, makes a reviewer due on this PR, see right before posting whether it has read the head:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/review-pr/second_reviews.py <pr> --repo <PR repo> \
  --reviewer '<name>'   # once per due reviewer
```

Its table goes as printed into the review body and the record, with its "did not run" and "not finished" rows: GitHub shows such a check as neutral, so the owner sees the gap only here. Exit 3 means there is such a row; it is no finding and gets no `R` row. Any other code but 0 means the reviews could not be read: write that in place of the table, never that a reviewer ran. When a row's head is not the commit this round reviewed, say so below the table.

On a PR with a map, create or edit its map comment first ("The map comment"), so the review can link to it. Re-read the record right before posting: the owner may have answered since step 1. Then post one review: `gh api repos/<PR repo>/pulls/<pr>/reviews` with `event: COMMENT`, `commit_id` the reviewed commit, and the inline `comments`, each starting with its row ID (`[R3] **should**: ...`). The body gives the checks and where they ran, a link to the map comment when this round built a map, the count by rank, the second reviewers' table when one is due, the questions for the owner, and whether you would approve: no blocking finding and the checks green. Never post `event: APPROVE`: GitHub rejects an approval of one's own PR, and approving is the owner's call. Then create or update the record.

## The review record

One PR comment per PR whose first line is `<!-- review-record -->`. Every round edits it in place, and GitHub keeps its edit history. Find it, and update it, with:

```bash
gh api --paginate "repos/<PR repo>/issues/<pr>/comments?per_page=100" \
  --jq '.[] | select(.body | startswith("<!-- review-record -->")) | .id'
gh api -X PATCH repos/<PR repo>/issues/comments/<id> -F body=@<file>
```

When the first command prints no id, run it again immediately before creating the record: a parallel review may have created one since. If one exists by then, add this round's rows to it instead of creating a second.

New IDs go after the highest `R<n>` used anywhere on the PR, in every record and in every inline comment's `[R<n>]` prefix, and after the highest `Q<n>` in every record. Count them right before posting the review, so a parallel review's IDs are not handed out again. The inline prefixes, with each comment's id and place for the replies of a merge:

```bash
gh api --paginate "repos/<PR repo>/pulls/<pr>/comments?per_page=100" \
  --jq '.[] | {id, path, line, n: (.body | capture("^\\[R(?<n>[0-9]+)\\]").n)}'
```

When the first command prints more than one id, merge the records before this round's review, without asking the owner:

1. Keep the oldest record, the first id printed. Copy every row and every "Waiting on the owner" entry of the others into it, each with a new ID, and change the old IDs inside the copied text to the new ones.
2. Reply to each moved row's inline comment, the one with its old ID at its Where, with the new ID first: `[R14] (was R2): two review records were merged.`
3. Save the oldest record, then delete the others: `gh api -X DELETE repos/<PR repo>/issues/comments/<id>`.

```markdown
<!-- review-record -->
## Review record
Round 2: reviewed at `abc1234` on base `def5678`. Checks: Verify green, coverage at the gate (local run; CI skips drafts)

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | src/errors.rs:88 | wildcard arm maps every fetch error to one kind | should | owner, 2026-12-01: one arm per variant | verified (fixed 1a2b3c4) |
| R2 | src/lint.rs:40 | text that is not YAML exits 3 from `lint` | should | owner, 2026-12-01: keep exit 3 | declined by decision |
| R3 | src/schema.rs:12 | the title rule is written twice | should | → #123 | deferred #123 |
| R4 | Cargo.toml:58 | drop the dev-dependency | nit | recommended | superseded by R6: the test it serves moved |
| R5 | src/main.rs:268 | a kind that no command raises | nit | — | waiting on owner (Q1) |

### Waiting on the owner
- Q1 (R5): keep the kind and say no command raises it yet (recommended while the command is planned), or drop it until one does.
```

- The second reviewers' table ("5. Rank and post") goes between the "Round" line and the findings table, never below it: the scripts that read the record take every table line after the findings header for a finding. Each round replaces it, since a push leaves the earlier reading behind.
- With no findings, keep the table's header and delimiter lines, with no rows.
- IDs (`R1`, `R2`, ... for findings, `Q1`, `Q2`, ... for questions waiting on the owner) are never reused, and renumbered only when records are merged. Each inline comment starts with its ID, and each reply cites it.
- The Decision column says "recommended" (the default), "→ #n" for a follow-up issue, or the owner's choice with its date. Only the owner's own words fill it, from a comment, a review reply or the session; never infer one.
- Statuses: `open`, `waiting on owner`, `fixed <sha>`, `verified`, `declined` (with the reason, or "by decision"), `deferred #n` (a follow-up issue), `superseded by Rn` (with why), `inherited from #n Rk`, `moved to #n` (another PR of the stack), `answered` (a question, answered in its thread).
- The reviewer adds rows and sets `verified` and `superseded`. `idoud:address-pr-comments` sets `fixed`, `declined`, `deferred`, `moved` and `answered`, fills a Decision with the owner's answer, and adds its open questions to "Waiting on the owner".
- The PR is ready to merge when no row is `open` or `waiting on owner`.
- A decision that sets a rule beyond this PR (a format, an exit code, a name other code will use) also goes where the repo keeps its decisions (`idoud:domain-modeling`): the record is out of sight once the PR merges.

## The map comment

A PR with a map has one PR comment whose first line is `<!-- review-map -->`: the `--comment` file of step 3.2, built at the commit this round reviews. It opens collapsed, with the tests to check first, so the owner reads the map on GitHub. Find it, edit it, or create it, with:

```bash
gh api --paginate "repos/<PR repo>/issues/<pr>/comments?per_page=100" \
  --jq '.[] | select(.body | startswith("<!-- review-map -->")) | .id'
gh api -X PATCH repos/<PR repo>/issues/comments/<id> -F body=@<scratch>/review-<pr>-map-comment.md --jq .html_url
gh api repos/<PR repo>/issues/<pr>/comments -F body=@<scratch>/review-<pr>-map-comment.md --jq .html_url
```

Edit the comment the first command prints. When it prints none, run it again right before creating one, as for the record: a parallel review may have created it since. When it prints more than one, edit the oldest and delete the others (`gh api -X DELETE repos/<PR repo>/issues/comments/<id>`): each round rebuilds the map, so they hold nothing the edited one lacks. A PR that changes no `.rs` file has no map: leave a map comment it already has as it is.

## Re-review

1. Read the record and the thread replies posted since its "reviewed at" commit.
2. Find what changed. If the reviewed commit is an ancestor of `HEAD`, review `git diff <reviewed at>..HEAD`. After a rebase it is not: fetch it and its base (`git fetch origin <sha>` works for a force-pushed commit), and run `git range-diff <base>..<reviewed at> origin/<baseRefName>..HEAD`, which shows only this layer's own changes, not what came up from below.
3. Check each `fixed` row against its Decision. If the fix holds, set it to `verified`, and resolve its thread when `AGENTS.md` "Agent workflow", key `Review threads`, says the reviewer resolves them. If not, set it back to `open` and say what is missing.
4. Review the fix commits as new code, on purpose: fixes bring new findings (a check that adds a race, a test row that repeats a unit test). Such a finding cites the row whose fix caused it. Read them yourself, with the `Code review` skill: when they change fewer than 200 lines (`git diff --numstat <reviewed at>..HEAD`, or the range-diff of step 2), start no `simplify` or built-in `code-review` sub-agents. A larger change gets step 3's passes, run on the fix commits only.
5. Every earlier row ends the round with a status. An unanswered owner question stays under "Waiting on the owner". Never drop a row.
6. A recommendation that reverses an earlier row is a new row, and the old one becomes `superseded by Rn` with the reason. Without a reason, keep the earlier recommendation.
7. Rebuild the map at the new head (step 3.2) and edit the map comment ("The map comment"), so it shows the commit this round reviews.
8. Filter, rank and post as steps 4 and 5 say, and update the record's "reviewed at" line and its second reviewers' table.

## Stacks

- Read the stack plan (the `<!-- stack-plan -->` comment that the PR body's "Stack" section links) and the records of every PR below this one. Work the plan gives to a layer above is not a finding; at most a note "planned for #n".
- Put each finding on the layer whose diff added its lines: `git log --oneline origin/<default branch>..HEAD -- <file>` and `git blame` name the commit, and the stack shows which layer holds it. Post it there, inline, with a row in that layer's record. In this PR it gets a row (`inherited from #n Rk`) only when this layer makes the problem reachable.
- Look through the records of the layers above as well, for rows that say `moved to #n`, where `#n` is this PR or its sub-issue. Each becomes a row here (`open`, its Finding and Decision copied, citing the PR and row it came from), unless this PR already settles it.
- A pattern repeated across layers is raised once, on the lowest layer that has it; the layers above get `inherited from` rows.
- Layers can be reviewed side by side, each in its own worktree against its own base. Run at most about four reviews at once: each starts sub-agents (`simplify`, the built-in `code-review`), and the session's sub-agent limit refuses the rest. Decisions and fixes still go bottom up (`idoud:implement-stack`).

## Report

Give the owner the review link, the record's link, the findings by rank, and the questions waiting on them.
