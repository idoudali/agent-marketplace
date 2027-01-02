# agent-marketplace

Plugins, skills and tooling for working on a repo with a coding agent. Today it is a Claude Code plugin marketplace (`idoudali`) with three plugins: a set of skills for working on a repo with an agent, from planning an issue to a reviewed pull request, the house rules that go with them, and a mentor setup for a repo whose owner writes part of the code to learn. The skills are plain `SKILL.md` files; only the `.claude-plugin/` manifests, the hooks and `.claude/` are specific to Claude Code, so tooling for other agents can live beside them. A skill's scripts sit in its folder, `plugins/<plugin>/skills/<skill>/`; the `idoud` scripts import the code they share from `plugins/idoud/lib/`, so copy the whole plugin folder, not one skill, to run them elsewhere.

| Plugin | Skills / hooks |
| --- | --- |
| `house-rules` | SessionStart hook injecting the shared rules; SessionStart line when the repo's pinned release is old; PreToolUse hook blocking agent trailers in `git commit`, `gh pr create/edit/merge`, writing `gh api` calls and the GitHub MCP write tools, and an agent adding the `no-issue` label, merging or approving a PR, dropping commits of an open PR with a forced push, or pushing to a branch that is not its own; a PreToolUse hook blocking a hand-typed `git push` to a `Claim ref` ref; a `gh` wrapper, first on the Bash tool's PATH, that adds a line when GitHub's rate limit refuses a call or the same read repeats |
| `learner` | Hooks that refuse an edit tool on the paths in the project's `.claude/learner-paths` until the owner unlocks them for the session, and refuse an approving PR review (a PreToolUse hook and a `gh` shim); the mentor skills `/learner:rust-hint` (escalating hints, no code) and `/learner:rust-review` (ranked teaching feedback, no fix) |
| `idoud` | The skills, called as `/idoud:<skill>`; [Skills by goal](#skills-by-goal) groups them by what you want done |

## Skills by goal

An **entrypoint** is a skill to call for a goal. A **helper** is called by an entrypoint, which wraps it in steps the helper skips (the plan, the review record, the checks); call a helper alone only where its row says it is fine. Each skill is listed once, under the goal it serves. `scripts/check_skills_listed.py` fails when a skill directory under `plugins/*/skills/` has no row here or has two, so a new skill adds one row to a table below.

### Set up a repo for the workflow

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:setup-repo` | entrypoint | Asks a few questions and writes the `## Agent workflow` table into `AGENTS.md`; see [Repo settings](#repo-settings). |

### Take an issue to a reviewed PR

Start here for any code change. These two call the planning, review and comment skills for you; running one of those alone skips the step the entrypoint wraps around it.

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:implement-issue` | entrypoint | One issue end to end, filed first when the request names none: plan, code, checks, PR, review, fixes. Calls `plan-issue`, `review-pr`, `address-pr-comments`. |
| `idoud:implement-stack` | entrypoint | A chain of issues as stacked PRs, one `implement-issue` per layer. |

### Plan before any code

`plan-issue` stages an issue into one-kind PRs. `grill`, `to-spec` and `to-tickets` take an idea to issues, in that order; each is typed by a person. `triage` sorts a backlog.

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:plan-issue` | entrypoint | Stage an issue or epic into PRs with an acceptance test per row. Also called by `implement-issue`, `implement-stack`, `to-spec` and `to-tickets`. |
| `idoud:grill` | entrypoint | Interview about a plan until both sides agree; hands settled terms to `domain-modeling`. |
| `idoud:to-spec` | entrypoint | Write the spec for what `grill` settled. |
| `idoud:to-tickets` | entrypoint | Split a spec into vertical-slice issues. |
| `idoud:triage` | entrypoint | Label, group and rank a backlog. |
| `idoud:research` | entrypoint | Investigate a question and write a sourced note. |
| `idoud:codebase-design` | entrypoint | Shape modules and interfaces before a structural change. |
| `idoud:domain-modeling` | helper | Writes glossary terms and ADRs. Called by `grill`, `to-spec` and `codebase-design`; `review-pr` points at it for a decision that outlives the PR. Fine to call alone when a term or decision settles. |

### Review a PR

`review-pr` runs the repo's `Code review` skill (default `code-review`) and keeps the review record. The other reviewers each check one kind of change and keep no record; call them alone for a quick look, or name one in `Code review`.

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:review-pr` | entrypoint | Review a PR or the layers of a stack and keep one review record per PR. |
| `idoud:code-review` | helper | Correctness review; the default `Code review` skill, so `review-pr` runs it. |
| `idoud:review-map` | helper | Review map of a Rust PR: code without tests, then the tests it touched. Called by `review-pr` and `test-review`; fine alone. |
| `idoud:docs-review` | entrypoint | Markdown and docs changes. |
| `idoud:test-review` | entrypoint | Test coverage and quality. |
| `idoud:security-review` | entrypoint | Auth, crypto, sessions, secrets. |
| `idoud:perf-review` | entrypoint | Hot paths, N+1 queries, allocations. |
| `idoud:cross-reference-check` | entrypoint | Links, file lists and repeated facts in a docs change. |
| `idoud:triage-review` | helper | For a CI review pipeline: classifies a PR for a dispatcher. No skill calls it. |
| `idoud:consensus-review` | helper | For a CI review pipeline: merges findings of two or more reviewers. No skill calls it. |

### Answer review comments

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:address-pr-comments` | entrypoint | Triage the comments, fix what is in scope, reply, push. Also called by `implement-issue`, `implement-stack` and `pr-sweep`. |

### Keep the agent's PRs moving

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:pr-sweep` | entrypoint | One pass of the loop: rebase, review, fix, mark ready, start the next issue. Often scheduled. |
| `idoud:rebase-prs` | entrypoint | Rebase the agent's PRs that are behind. The first step of `pr-sweep`; fine alone after a merge. |
| `idoud:land-stack` | entrypoint | One merge round of a stack: confirm the merge, check the next PR's base and tree, write the next squash messages. `implement-stack` points at it for the merge rounds. |

### Fix a bug

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:diagnosing-bugs` | entrypoint | Reproduce, isolate, fix with a regression test. `pr-sweep` uses it for red checks. |
| `idoud:tdd` | helper | Test first. Called by `diagnosing-bugs` for the regression test; fine alone for a feature. |

### Write code to the standard

The workflow skills read the style skill the language needs; call these directly when writing or checking by hand.

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:commit-message` | entrypoint | Conventional Commits message for a diff that exists. |
| `idoud:succinct-code` | helper | Strip padding from a diff. Called by `python-practices`; fine alone after an agent edits code. |
| `idoud:rust-style` | entrypoint | Write Rust to the standard; its last step runs `rust-lint`. |
| `idoud:rust-lint` | helper | rustfmt, clippy, deny, tests, coverage. Called by `rust-style`; fine alone before a PR. |
| `idoud:python-style` | entrypoint | Python naming, formatting and docstrings; its last step runs `python-lint`. |
| `idoud:python-practices` | entrypoint | Python typing, models, errors and dependencies; ends with `python-lint` and `succinct-code`. |
| `idoud:python-testing` | entrypoint | Python tests: fixtures, markers, no network, coverage. |
| `idoud:python-lint` | helper | Ruff, mypy and pytest. Called by `python-style` and `python-practices`; fine alone before a PR. |

### Session

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:handoff` | helper | Note for a fresh session. `implement-stack` suggests one when its session grows long; a person can type it any time. |
| `idoud:retro` | entrypoint | Turn what went wrong into a rule, skill or doc change. |
| `idoud:wait-what` | entrypoint | Stop and explain the last action in plain words. |
| `idoud:usage-cost` | entrypoint | Count and price token usage from the local transcripts by day, model, project and sub-agent kind; compare with an earlier report. Figures are API-equivalent. |

### Write for agents

| Skill | Role | Use |
| --- | --- | --- |
| `idoud:writing-for-agents` | entrypoint | Write or edit `AGENTS.md`, `SKILL.md`, prompts and issue bodies. |

### Learn Rust with a mentor

For a repo whose owner writes part of the code to learn; the `learner` plugin's guards keep the agent off those paths. The owner calls both; they write no code.

| Skill | Role | Use |
| --- | --- | --- |
| `learner:rust-hint` | entrypoint | Escalating hints for a compiler error, a failing test or a design question; no code. |
| `learner:rust-review` | entrypoint | Ranked teaching feedback on the learner's Rust, with no fix. `review-pr` posts it when the review is for a PR. |

### Typed by a person only

`grill`, `handoff`, `retro`, `setup-repo`, `to-spec`, `to-tickets`, `triage`, `triage-review`, `consensus-review` and `wait-what` set `disable-model-invocation: true`: a model never starts them, a person types `/idoud:<name>`.

### The other plugins

- `house-rules` has hooks and no skills: the shared rules at session start, the attribution guard, the merge and push guard, the claim push guard and the `gh` wrapper.
- `learner` has the learner-path and approval guards and the mentor skills `learner:rust-hint` and `learner:rust-review`; they have their own rows in the groups above, and [The learner plugin](#the-learner-plugin) says how to turn it on.

## Install

On a machine (once):

```text
claude plugin marketplace add idoudali/agent-marketplace
claude plugin install idoud@idoudali
claude plugin install house-rules@idoudali
```

Inside a session the same commands are `/plugin marketplace add idoudali/agent-marketplace` and `/plugin install <plugin>@idoudali`.

For a repo or cloud environment, commit this to `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "idoudali": { "source": { "source": "github", "repo": "idoudali/agent-marketplace" } }
  },
  "enabledPlugins": { "house-rules@idoudali": true, "idoud@idoudali": true }
}
```

To pin a release, add `"ref": "v<version>"` next to `"repo"`. A push to `main` tags the `idoud` version when it has no tag yet, on the commit that last changed the version. In a repo that pins an older one, `house-rules` says so in one line at session start; change `ref` to move. It asks GitHub with `git ls-remote`, waits at most 2 seconds, and prints nothing when that fails.

### The learner plugin

`learner` is a personal choice, so it goes in user settings (`~/.claude/settings.json`), not in a repo's: an outside contributor to the same repo writes all of their code themselves and gets no guard.

```json
{
  "extraKnownMarketplaces": {
    "idoudali": { "source": { "source": "github", "repo": "idoudali/agent-marketplace" } }
  },
  "enabledPlugins": { "learner@idoudali": true }
}
```

or `claude plugin install learner@idoudali --scope user`. A repo opts in by committing `.claude/learner-paths`: one glob per line, relative to the repo root (`**` matches any depth, `#` starts a comment), and a line starting with `!` is an exception that stays open (`!crates/*/src/**/tests.rs`). In a repo without that file the guard and unlock hooks do nothing; the approval guard stays on everywhere the plugin is enabled.

In a session, a message that is exactly `unlock learner paths` unlocks those paths for that session, and one that is exactly `lock learner paths` locks them again; a new or resumed session starts locked. The phrase counts only as the whole message, never inside a longer one, a file or a tool result. Where prompts arrive wrapped, as in a claude.ai project thread, set `LEARNER_CLAUDE_MAY_WRITE=1` in the session's environment instead, which unlocks the whole run (`AICLOS_CLAUDE_MAY_WRITE=1`, its older name, still works). The hooks need `bash` and `jq`. The skills use `idoud:rust-lint` for the checks and `idoud:review-pr` to post a PR review, so install `idoud` too.

## Repo settings

The workflow skills, `rust-lint`, `rust-style` and the learner plugin's skills read what differs from their defaults from a `## Agent workflow` table in the repo's `AGENTS.md`. `shared/agent-workflow.md` is the contract: every key, its meaning, its default and an example. `/idoud:setup-repo` writes the table for a new repo.

### Without the section

The house rules apply their workflow rules only to a repo whose `AGENTS.md` has the section. Without it, `plan-issue`, `implement-issue`, `implement-stack`, `review-pr` and `rebase-prs` say the workflow does not apply and ask whether to go on with the defaults, and `pr-sweep` stops. `address-pr-comments` falls back to the repo's documented test command, and `rust-lint` to the commands it finds in `mise.toml`, `AGENTS.md` or `CONTRIBUTING.md`.

### The smallest useful section

```markdown
## Agent workflow

| Key | Value |
|---|---|
| `Verify` | the command that must pass before a PR, for example `make verify` |
| `Tracker` | issues in `owner/repo` (only when the issues live in another repo) |
```

Every other key has a default, so add one only when the repo differs from it.

### Keys each skill reads

Look a key up in `shared/agent-workflow.md` for what it changes. `scripts/check_skills_listed.py` fails when a key below is not in that file.

| Skill | Keys |
| --- | --- |
| `idoud:implement-issue` | `Agent branches`, `Worktrees`, `Quick checks`, `Verify`, `PR size limit`, `Size exclusions`, `Coverage`, `Tracker`, `Project`, `Closed statuses`, `Agent label`, `Pick order`, `Claim ref`, `Agent ID`, `Sub-issue titles`, `Owner-only paths`, `Code review`, `Sub-agent model`, `PR template`, `Factory records` |
| `idoud:implement-stack` | `Agent branches`, `Worktrees`, `Verify`, `PR size limit`, `Size exclusions`, `Project`, `Agent label`, `Pick order`, `Claim ref`, `Agent ID` |
| `idoud:plan-issue` | `Verify`, `PR size limit`, `Coverage`, `Tracker`, `Project`, `Agent label`, `Sub-issue titles` |
| `idoud:review-pr` | `Agent branches`, `Worktrees`, `Quick checks`, `Verify`, `PR size limit`, `Size exclusions`, `Coverage`, `Test paths`, `Tracker`, `Owner-only paths`, `Code review`, `Sub-agent model`, `Second reviewers`, `Review threads` |
| `idoud:address-pr-comments` | `Agent branches`, `Worktrees`, `Quick checks`, `Verify`, `PR size limit`, `Size exclusions`, `Tracker`, `Owner-only paths`, `Sub-agent model`, `Developer-branch answers`, `Review threads`, `Comment triage` |
| `idoud:pr-sweep` | `Agent branches`, `Agent label`, `Pick order`, `Claim ref`, `Agent ID`, `Fix rounds`, `Handoff label`, `Open agent PRs`, `Comment triage` |
| `idoud:rebase-prs` | `Agent branches`, `Worktrees`, `Quick checks` |
| `idoud:review-map` | `Worktrees`, `Quick checks`, `Verify`, `Coverage`, `Test paths` |
| `idoud:to-spec` | `Tracker`, `Spec location` |
| `idoud:to-tickets` | `Tracker`, `Project`, `Agent label`, `Sub-issue titles` |
| `idoud:triage` | `Tracker`, `Pick order` |
| `idoud:domain-modeling` | `Glossary location`, `ADR location`, `ADR naming` |
| `idoud:tdd` | `Quick checks`, `Verify`, `Coverage` |
| `idoud:python-testing` | `Quick checks` |
| `idoud:python-practices` | `Verify` |
| `idoud:diagnosing-bugs` | `Verify` |
| `idoud:setup-repo` | `Tracker`, `Spec location` (it asks for these and writes the whole table) |
| `idoud:rust-lint` | `Quick checks`, `Verify`, `Coverage` |
| `idoud:rust-style` | `Quick checks`, `Verify` |
| `learner:rust-hint` | `Tracker`, `Quick checks` |
| `learner:rust-review` | `Agent branches`, `Tracker`, `Review rules`, `Quick checks`, `Verify`, `Coverage` |

### What else the skills expect in a repo

- The shared rules block, `shared/AGENTS-common.md`: the `house-rules` plugin injects it at session start, so a repo does not copy it.
- A pull request template when `PR template` is set; `implement-issue` fills it in.
- A glossary and an ADR folder for `domain-modeling`, at the `Glossary location` and `ADR location` defaults (`GLOSSARY.md`, `docs/adr/`) unless the table moves them.
- `.claude/learner-paths`, the globs the `learner` plugin guards; `Owner-only paths` can point at it.

## PR rules check

`.github/actions/pr-rules` checks one PR and names every rule it breaks:

- The description closes an issue of the same repo (`Closes #<n>`, `Fixes` or `Resolves`) that was filed before the PR. Text in code or a comment does not count.
- On a branch of `Agent branches` (not a fork), the added and deleted lines stay within `PR size limit`, without `Size exclusions`. All three are read from `AGENTS.md` "Agent workflow" on the default branch, so neither the PR nor a stack layer below it can raise the limit.

The owner can lift a rule with a label: `no-issue` for the first, `size-ok` for the second. A label counts only when a person added it, and a `no-issue` that an app or bot added fails the check even beside a valid issue. An agent that uses the owner's own token is not caught. Dependabot's PRs pass. An API error fails the check.

After the rules, it warns about agent attribution in the PR body, comments, reviews, review comments and commit messages: one log line per place, and one annotation. It warns and never fails, because a cloud environment adds its footer after the agent's call, where the attribution guard cannot see it, and only the owner can delete it on GitHub. A comment added later shows on the next run.

When the PR closes an issue, one more warning lists the open boxes of its description, outside code and comments. It never fails the check, since some boxes can be ticked only after the merge.

To use it, add a workflow and pin the action to a release tag:

```yaml
name: pr-rules
on:
  pull_request:
    types: [opened, edited, reopened, synchronize, ready_for_review, labeled, unlabeled]
permissions:
  contents: read
  issues: read
  pull-requests: read
jobs:
  pr-rules:
    name: pr rules
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: idoudali/agent-marketplace/.github/actions/pr-rules@v<version>
```

Do not give the job an `if:` or cancel its runs: a required check that is skipped or cancelled blocks the merge. After the first run, the owner adds `pr rules` as a required check in the repo's ruleset.

Know its limits:

- A PR can edit the workflow that calls the check, so look for that in the diff. `pull_request_target` would prevent it, but GitHub [blocks it by default in public repos](https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2/).
- A PR that another workflow opened with its `GITHUB_TOKEN` starts no check. Close and reopen it.
- Merge queues are not supported.

## Claims

When agents run on more than one machine, or an agent and the owner work at once, two of them can pick the same issue before either opens a PR. A repo that sets `Claim ref` (for example `claim/<n>`) in its "Agent workflow" table makes `implement-issue`, `implement-stack` and `pr-sweep` claim an issue before work starts. `claim.py`, beside `implement-issue`, does it with git alone, so no new service runs:

- `claim <n>` pushes a new, empty commit to `refs/heads/claim/<n>` with `--force-with-lease=refs/heads/claim/<n>:`, whose empty expected value means "the ref must not exist". The server rejects the second claimant. Each commit names the agent, the time to the microsecond and the worktree, because two pushes of the same commit would both succeed (the second is "up to date").
- `heartbeat` moves the ref to a child commit, `release` deletes it only while it holds the caller's commit, and `takeover` replaces a stale claim with the stale sha as the lease, so of two takers one wins.
- `list` shows each claim with its agent, its last commit's time and `stale` after 48 hours. The owner claims with `--agent human`: such a claim never goes stale and is never taken over.
- `claim` and `takeover` refuse, with exit 6 and the list, an agent ID that holds four live claims; `--over-limit "<reason>"` goes on and writes the reason into the claim commit. At four, a claim on a closed issue of `--repo` does not count. `human` has no limit. Two sessions of one ID can still race past the count, and a heartbeat can revive a stale claim past it.
- `sweep --repo <owner/name>` lists the claims whose issue is closed, and with `--apply` deletes them after reading each issue again. It deletes a claim only while it still holds the listed commit. Each repo decides what runs it.

Why a ref and not a label, an assignee, a Project field or a comment: each of those accepts a second write (the assignee list grows, a field keeps the last value), so two agents can both believe they hold the issue. Creating a ref that exists is the one write GitHub refuses on a race. The ref is keyed by the issue number only, and the agent ID lives only in the claim commit's message, never in a commit that merges. When the `Project` has a single-select `Agent` field, the skills copy the agent ID there too, for display.

With `Claim ref` unset, the agent branch is the mark: `implement-issue` pushes `claude/<n>-<slug>` (the repo's `Agent branches` pattern) as an empty commit with an empty lease right after it picks an issue, and skips an issue that has such a branch on the remote. A branch older than 48 hours with no open PR shows as `stale` and still holds its issue; only `pr-sweep` offers to delete it, with the owner's OK. This is weaker than a claim ref, since two agents can push branches with different slugs for one issue, so a repo with several agent machines should set `Claim ref`.

## Factory records

The rules keep thread links out of commits and PRs, so GitHub does not say which agent thread made a PR. A repo that sets `Factory records` to a private repo makes `implement-issue` write that down there when a PR opens. `record_event.py`, beside the skill, adds one JSON file per event, `events/<owner>/<repo>/<year-month>/<time>-pr-opened-<random>.json`, with the PR, the issue, the agent ID and the thread link.

- A file is written once and never edited, and each has its own name, so writers do not conflict. When another writer pushed first, the push is refused and the script puts its file on top of theirs, up to eight times within a minute and a half.
- No field takes free text. The script refuses a record repo that is not private. The key itself is public in a public repo's `AGENTS.md`, and so is the record repo's name.
- Work never waits for a record: when one cannot be written, the agent says so and goes on. A record is no approval either, since agents write it.
- Protect the record repo's default branch against forced pushes and deletion.

## Shared AGENTS.md block

`shared/AGENTS-common.md` is the canonical list of common rules. `plugins/house-rules/hooks/rules.md` is a copy; `scripts/check_rules_sync.py` fails if they differ.

## Guard limits

The attribution guard checks each unquoted `|`, `;` or `&` segment of a Bash command that runs `git commit`, `gh pr create/edit/merge` or a writing `gh api` call (`-X` other than GET, `-f/-F/--field/--input`), including the message files they name (`-F file`, `--body-file`, `--input`, `-F body=@file`). It also checks the message fields of the GitHub MCP write tools, never file contents. Newlines do not split a command, so text on a later line of the same call is scanned. It does not see message files written in an earlier call; the SessionStart rules cover that. The same hook refuses a `gh pr` or `gh issue` label flag, a writing `gh api` call on an issue and a GitHub MCP tool that adds the `no-issue` label, in every repo where the plugin is on, with or without an "Agent workflow" section. It reads the command's words, so a label in a variable or set by a script gets past it, as do `gh pr -R <repo> edit`, joined short flags (`-dl`) and `--input - < file`; and it refuses such a command quoted as text in single quotes, which a heredoc avoids: it is a guard against habit, not a security boundary. Tests: `python3 scripts/test_guard.py`.

The claim push guard (`guard-claims.py`) reads `Claim ref` from the `AGENTS.md` of the project the session runs in, or else of the folder the call runs in, and refuses a `git push` whose destination matches it, also a delete. It does nothing without that key, and lets the call through on its own errors. It reads the command's words, so a ref in a variable, a push of the current branch by name (`git push`, `HEAD`), a push in a script, in backticks or through `bash -c`, a `$(...)` with parentheses inside it, `cd <repo> && git push` from a folder that sets no `Claim ref`, or a push in another repo with another pattern gets past it. It also works the other way: `git -C <other repo> push` to a matching ref is refused even when that repo sets no `Claim ref`, and so is text in single quotes or a comment that holds such a push inside `$(...)`. A parenthesis in quotes inside any `$(...)` lets the whole call through. The guard is for a habit; it is not a security boundary. Tests: `python3 scripts/test_guard_claims.py`.

The merge and push guard (`guard_merges.py`) runs in the same process, in every repo where the plugin is on. It refuses:

- **A merge, approval or auto-merge**: `gh pr merge`, `gh pr review --approve`, and the `gh api` (REST and GraphQL) and GitHub MCP calls that do the same. Turning auto-merge off passes.
- **A forced push that drops commits of an open PR**, compared with the remote branch as last fetched. A commit is kept when the push holds its patch, or a commit with its author date and subject, so a rebase passes, also one that solved a conflict. Commits below the first kept one count as a lower stack layer's; folding only the first commits of a branch therefore passes. A `git reset` in the same command is followed. A push in the same command as `squash_ready.py` passes, whatever the check said, as does one after a `rebase`, `cherry-pick`, `merge`, `pull` or `commit --amend`: the hook runs before the command and cannot know the result.
- **A push to a branch that is not the agent's**: the default branch, and, with an "Agent workflow" section in the `AGENTS.md` of the repo pushed, any branch outside the prefixes (the text before `<`) of `Agent branches` and `Claim ref`. Deleting such a branch counts; tags and a remote on the local disk do not. Of the GitHub MCP tools that commit to a branch, those on `main` or `master` are refused.

It reads the command's words and lets through what it cannot tell: a branch in a variable, `gh stack push`, `git push --all` or `--mirror`, a push in a script or by a git alias, a commit through `gh api .../contents/...`, an MCP commit to a default branch with another name, no fetched copy of the remote branch, no network, or an error of its own. The repo's ruleset is the real boundary. Tests: `python3 scripts/test_guard.py`.

The learner hooks and the `gh` shim need bash 4.3 or later on `PATH` (on macOS, Homebrew's `bash` ahead of `/bin/bash`, which is 3.2): on an older bash each one refuses with exit 2 and a message naming the version, so the guards fail closed, not open. The learner-path guard checks only in a project with a `.claude/learner-paths`. The learner guard sees only the edit tools (Write, Edit, MultiEdit, NotebookEdit), not a file changed through Bash; its message and the skills tell the agent not to. Claude Code runs the unlock hook on more than typed prompts: also on a scheduled task or `/loop` firing, a background subagent reporting back and a message from another session, and its input has no field that tells those from a typed prompt (checked against the hooks reference and Claude Code 2.1.332). So a message an agent schedules into its own session that is exactly `unlock learner paths` unlocks it; only a prompt to a subagent or teammate, which carries an `agent_id`, is refused. The approval guard reads the text of a Bash command or GitHub MCP call, and the `gh` shim, first on the Bash tool's PATH, reads gh's real arguments, files and stdin. Both refuse a REST or MCP event of `approve` in any case, since it is not known whether GitHub takes the lowercase value. They miss three routes: a gh called by its full path meets only the text check; an `--input` file that spells the event with a JSON escape (`"\u0041PPROVE"`) passes both; and a gh alias that approves (`gh alias set ap 'pr review --approve'`, then `gh ap 5`) passes the shim, which sees only the alias name. Tests: `python3 -m unittest discover -s scripts -p "test_learner_*.py"`.

The house-rules `gh` wrapper runs on bash 3.2. It only adds lines on stderr: it never blocks or retries a call, makes no API call of its own, and keeps gh's output and exit code. After a rate-limit failure it gives the reset time only when the output carries the response headers (`gh api --include`), and says the time is unknown otherwise. It warns once when the same read runs more than three times in five minutes, counted per session in a file under `$TMPDIR`. It and the learner shim chain in either order: each carries a `# gh-shim: <kind>` line, `GH_SHIM_CHAIN` lists the kinds that already ran, and the real gh runs once. Like the learner shim, it misses a gh called by its full path, and sees only the name of a gh alias. Tests: `python3 -m unittest discover -s scripts -p "test_house_rules_*.py"`.

## Checks

The scripts and their tests run on Python 3.9 or later: CI runs the tests on every version from that one to the newest release, in the `tests` jobs. The checks also need [pre-commit](https://pre-commit.com/). Run `pre-commit install` once per clone; the hooks then run on every commit, and CI runs them on every PR with `pre-commit run --all-files`, without the hook for the tests. They cover whitespace, YAML/JSON syntax, private keys, `actionlint`, `ruff` and `mypy` over the Python files (settings in `pyproject.toml`; the `mypy` hook needs pre-commit running on Python 3.10 or later), a block on committed Python bytecode, the rules-copy sync check, every `test_*.py` in the repository (`scripts/run_tests.py`, below), the settings sync check (`scripts/check_settings_sync.py` fails when a skill's Settings default differs from the contract), the skill portability check (`scripts/check_skill_portability.py` fails when a workflow skill, or a plugin's `lib/`, hard-codes a repo-specific value; such values belong in the repo's `AGENTS.md` "Agent workflow" section, whose keys `shared/agent-workflow.md` lists), and the skills-listed check (`scripts/check_skills_listed.py` fails when a skill directory has no row, or two, in [Skills by goal](#skills-by-goal), or when a key in the [Repo settings](#repo-settings) table is not in the contract).

CI also runs `claude plugin validate --strict` on the marketplace and on each plugin, with a pinned Claude Code and no sign-in. Its last job, `checks passed`, is green only when every other job of the `checks` workflow succeeded: a job that failed, was cancelled or was skipped turns it red. It is the one name a branch rule needs beside `pr rules`.

`python3 scripts/run_tests.py` runs every `test_*.py` that git does not ignore, several files at once, prints the full output of a file that fails, and fails when a file runs no test or skips them all. A new test file needs no entry anywhere. To run some of them, name folders or files: `python3 scripts/run_tests.py plugins/idoud/skills/review-map`.

Tests that need the GitHub API answer it from data with `testing/fake_github.py`, which no installed plugin holds: it gives lists in pages as GitHub does, and can make a call fail, hang, or return what GitHub said before a change. A read of a path the test did not declare fails the test.

`testing/recorded_replies.json` holds real replies from merged pull requests and closed issues of this repository, cut down to the fields the scripts read, and `testing/test_recorded_replies.py` runs the scripts on them. Every week the `recorded-replies` workflow reads them again and turns red, with the difference in its log, when a field, a type or the paging changed on GitHub; it opens and pushes nothing. To run it yourself: `python3 testing/recorded_replies.py compare`. When the scripts read a new field, add it to `REPLIES` in that script and run `python3 testing/recorded_replies.py record`.

A skill's commands that belong together are a shell script beside its `SKILL.md` (`squash.sh`, `squash_layers.sh`, `mark_issue.sh`), which the `SKILL.md` calls in one line. Their tests run them with `testing/scratch_repos.py`: in scratch repositories with a local remote and a fake `gh`. The tests also remove a script's guards, one at a time, and check that work is then lost. `testing/test_skill_blocks.py` checks the syntax of the shell blocks left in each `SKILL.md`, in bash and, where it is installed, in zsh, as CI does. It also refuses `$name:` before a letter, which zsh reads as a modifier of the name.

Two of the test files check more than one script:

- `scripts/test_installed_plugins.py` runs each plugin from a copy of its own folder, and fails when a skill script, a `bin/` command or a hook needs a file or module that is not installed with the plugin.
- `scripts/test_hook_isolation.py` runs the other files again with `GIT_INDEX_FILE` set, as under `git commit`, and fails when one changes the commit's index. A test that runs `git` in a scratch repo clears the `GIT_*` variables first.

## History

These plugins came from an earlier private marketplace, which keeps only skills tied to its owner's private planning tools. Skills specific to one project stay in that project's repo.

## Licence

[Apache-2.0](LICENSE).
