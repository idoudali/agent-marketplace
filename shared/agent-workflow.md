# Agent workflow settings

A repo that uses the shared workflow skills (`idoud:plan-issue`, `idoud:implement-issue`, `idoud:implement-stack`, `idoud:review-pr`, `idoud:address-pr-comments`, `idoud:to-spec`, `idoud:to-tickets`, `idoud:triage`, `idoud:domain-modeling`, `idoud:tdd`, `idoud:diagnosing-bugs`, `idoud:python-practices`, `idoud:python-testing`, `idoud:setup-repo`, `idoud:rebase-prs`, `idoud:pr-sweep`, `idoud:rust-lint`, `idoud:rust-style`, `idoud:review-map`, `learner:rust-review`, `learner:rust-hint`) states what differs from the defaults in one section of its `AGENTS.md`, titled exactly `## Agent workflow`.

The section is a Markdown table `| Key | Value |`. A skill reads it, and a key the table leaves out takes the default below. Skills cite a value as `AGENTS.md` "Agent workflow", key `<name>`. The key names are exact.

The example column is aiclos's section, the reference repo.

| Key | Meaning | Default | Example (aiclos) |
|---|---|---|---|
| `Agent branches` | The branch names an agent owns. Any other branch is a developer's. | `claude/<n>-<slug>`; any other branch is a developer's | `claude/<n>-<slug>` or `claude/<slug>`; any other branch is a developer's |
| `Worktrees` | Where an agent's worktrees live. | under the main checkout's `.claude/worktrees/`; a stack shares one | under the main checkout's `.claude/worktrees/`; a stack shares one |
| `Quick checks` | The fast command run while working. | the repo's documented test command | `mise run lint ::: test` |
| `Verify` | The full command that must pass before a PR. | same as `Quick checks` | `mise run verify` |
| `PR size limit` | The most changed lines one PR may hold. The `pr-rules` check enforces it on agent branches. | 1000 changed lines | 1000 changed lines |
| `Size exclusions` | Files that do not count toward the limit. | none | `Cargo.lock` and `**/snapshots/*.snap` |
| `Coverage` | The coverage the checks must reach, and the command that measures it when `Verify` does not. | none | 100% line coverage |
| `Test paths` | Globs of the files that hold tests, test helpers and snapshots; every other changed file is code. | `**/tests/**`, `**/tests.rs`, `**/*_test.rs`, `**/*_tests.rs`, `**/test_support.rs`, `**/snapshots/*.snap` | `**/tests.rs`, `**/test_support.rs`, `**/cli_tests/**`, `crates/*/tests/**`, `**/snapshots/*.snap` |
| `Tracker` | The repo whose issues the agent works on. | issues in this repo | issues in `idoudali/aiclos` |
| `Project` | The GitHub Project holding the issues' planning fields, if any, and which fields it has. | none | Project 6 (owner `idoudali`) with Iteration, Release, Priority, Estimate |
| `Closed statuses` | The `Project`'s Status options that mean an issue is closed. | the options whose name says done, dropped, closed or won't do | `done`, `dropped` |
| `Agent label` | The label that marks an issue as the agent's. | none (any open issue) | `track:claude` (the only track signal) |
| `Pick order` | How the next issue is chosen. | issue number | current iteration, then Release as a version, then Priority (none = P1), then number; a blocker inherits the best Release and Priority of what it blocks |
| `Claim ref` | The branch that locks an issue while an agent works on it; `<n>` is the issue number. It is keyed by the number only, so the owner's branches and the agent's share one lock. | unset (no claim step) | not set |
| `Agent ID` | Who this agent is in a claim, as `<tool>@<machine>`; `human` marks the owner's own claims, which never go stale. | the `AGENT_ID` environment variable, else `claude@` plus `hostname -s` | not set |
| `Sub-issue titles` | How a sub-issue is titled. | parent's title plus a letter | task ID plus a letter (`W1a: ...`) |
| `Owner-only paths` | Paths an agent never edits; only the owner unlocks them. | none | globs in `.claude/learner-paths`; only the owner unlocks them, per AGENTS.md "Two tracks" |
| `Spec location` | Where a spec is written. | the body of the issue in `Tracker`; with no tracker, `docs/specs/<slug>.md` | the default |
| `Code review` | The skill that reviews a PR. | `idoud:code-review` | `learner:rust-review` ("Run the checks first", "Read the code against this list") plus `simplify` in review-only mode |
| `Second reviewers` | The reviewers from another model that a PR needs besides `Code review`, each by its app's login or its check's name (the check's, for an app with several reviewers), and the PRs each is due on. `idoud:review-pr` shows one that did not run. | none | not set |
| `Review rules` | The files that hold the repo's own review rules: architecture and dependency rules, the naming rule, performance budgets, PR rules. A review checks them besides its skill's own list. | `REVIEW.md` and `AGENTS.md`, where they exist | the default |
| `Sub-agent model` | The model of the sub-agents a skill starts for narrow work: `simplify`'s angles, the built-in `code-review`'s finders, a fixer whose fixes are spelled out, the implementer of a row whose files and changes are named. A caller's `sub-agent model: <model>` argument overrides it for one run. | `sonnet` | not set |
| `Developer-branch answers` | What an agent does with review comments on a developer's branch. | answer, never change their branch | as `learner:rust-review` and `learner:rust-hint` would: teach, never change their branch |
| `Fix rounds` | How many review-and-fix rounds `idoud:pr-sweep` runs on one PR before it hands the PR to the owner. | 3 | not set |
| `Handoff label` | The label `idoud:pr-sweep` puts on a PR it hands to the owner. | `needs:owner` | not set |
| `Open agent PRs` | How many open agent PRs a repo may have before `idoud:pr-sweep` stops starting new issues. | 2 | not set |
| `Review threads` | Who resolves a review thread. | the agent resolves the threads it acted on | the reviewer resolves them |
| `Comment triage` | How review comments are sorted before editing. | show the numbered triage table and wait before editing; out of scope gets an issue and a resolved thread | fix in-scope comments without stopping; ask the developer before filing any follow-up issue |
| `PR template` | The pull request template to fill in. | none | `.github/pull_request_template.md` |
| `Factory records` | The private repo (`owner/name`, with at least one commit) where the agents record facts about their work that GitHub does not hold, one file per event: today, which thread opened a PR. Nothing is written to a repo that is not private. | none | not set |
| `Glossary location` | Where the repo's glossary lives; a `GLOSSARY-MAP.md` there lists several. | `GLOSSARY.md` at the repo root | the default |
| `ADR location` | The folder of the repo's architecture decision records. | `docs/adr/` | `docs/src/decisions/` |
| `ADR naming` | How an ADR file is named and numbered. | `NNNN-slug.md`, zero-padded, numbers never reused | `dNN-slug.md`, numbered as in the decision log |

## Example section

```markdown
## Agent workflow

| Key | Value |
|---|---|
| `Agent branches` | `claude/<n>-<slug>` or `claude/<slug>` |
| `Verify` | `mise run verify` |
| `Size exclusions` | `Cargo.lock`, `**/snapshots/*.snap` |
| `Agent label` | `track:claude` |
```
