# agent-marketplace

Plugins, skills and tooling for working on a repo with a coding agent. Today it is a Claude Code plugin marketplace (`idoudali`) with three plugins: a set of skills for working on a repo with an agent, from planning an issue to a reviewed pull request, the house rules that go with them, and a mentor setup for a repo whose owner writes part of the code to learn. The skills are plain `SKILL.md` files; only the `.claude-plugin/` manifests, the hooks and `.claude/` are specific to Claude Code, so tooling for other agents can live beside them.

| Plugin | Skills / hooks |
| --- | --- |
| `house-rules` | SessionStart hook injecting the shared rules; PreToolUse hook blocking agent trailers in `git commit`, `gh pr create/edit/merge`, writing `gh api` calls and the GitHub MCP write tools |
| `learner` | Hooks that refuse an edit tool on the paths in the project's `.claude/learner-paths` until the owner unlocks them for the session, and refuse an approving PR review (a PreToolUse hook and a `gh` shim); the mentor skills `/learner:rust-hint` (escalating hints, no code) and `/learner:rust-review` (ranked teaching feedback, no fix) |
| `idoud` | All skills, called as `/idoud:<skill>`: the workflow skills `plan-issue`, `implement-issue`, `implement-stack`, `review-pr`, `address-pr-comments`, `rebase-prs` and `pr-sweep` (one pass of the unattended loop), `commit-message`, `succinct-code`, the planning skills `grill`, `domain-modeling`, `to-spec`, `to-tickets`, `setup-repo`, the loop skills `tdd`, `diagnosing-bugs`, `retro`, `handoff`, `codebase-design`, `triage`, `research`, `review-map` (a Rust PR's changed code without its tests, then the tests it touches), `writing-for-agents`, `wait-what`, the seven `*-review` skills, `python-lint`, `python-style`, `python-practices`, `python-testing`, `rust-lint`, `rust-style`, `cross-reference-check` |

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

To pin a release, add `"ref": "v<version>"` next to `"repo"`.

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

The workflow skills, `rust-lint`, `rust-style` and the learner plugin's skills read what differs from their defaults from a `## Agent workflow` table in the repo's `AGENTS.md`. `shared/agent-workflow.md` lists the keys, their defaults and an example; `/idoud:setup-repo` writes the table for a new repo.

## Shared AGENTS.md block

`shared/AGENTS-common.md` is the canonical list of common rules. `plugins/house-rules/hooks/rules.md` is a copy; `scripts/check_rules_sync.py` fails if they differ.

## Guard limits

The attribution guard checks each unquoted `|`, `;` or `&` segment of a Bash command that runs `git commit`, `gh pr create/edit/merge` or a writing `gh api` call (`-X` other than GET, `-f/-F/--field/--input`), including the message files they name (`-F file`, `--body-file`, `--input`, `-F body=@file`). It also checks the message fields of the GitHub MCP write tools, never file contents. Newlines do not split a command, so text on a later line of the same call is scanned. It does not see message files written in an earlier call; the SessionStart rules cover that. Tests: `python3 scripts/test_guard.py`.

The learner hooks and the `gh` shim need bash 4.3 or later on `PATH` (on macOS, Homebrew's `bash` ahead of `/bin/bash`, which is 3.2): on an older bash each one refuses with exit 2 and a message naming the version, so the guards fail closed, not open. The learner-path guard checks only in a project with a `.claude/learner-paths`. The learner guard sees only the edit tools (Write, Edit, MultiEdit, NotebookEdit), not a file changed through Bash; its message and the skills tell the agent not to. Claude Code runs the unlock hook on more than typed prompts: also on a scheduled task or `/loop` firing, a background subagent reporting back and a message from another session, and its input has no field that tells those from a typed prompt (checked against the hooks reference and Claude Code 2.1.332). So a message an agent schedules into its own session that is exactly `unlock learner paths` unlocks it; only a prompt to a subagent or teammate, which carries an `agent_id`, is refused. The approval guard reads the text of a Bash command or GitHub MCP call, and the `gh` shim, first on the Bash tool's PATH, reads gh's real arguments, files and stdin. Both refuse a REST or MCP event of `approve` in any case, since it is not known whether GitHub takes the lowercase value. They miss three routes: a gh called by its full path meets only the text check; an `--input` file that spells the event with a JSON escape (`"\u0041PPROVE"`) passes both; and a gh alias that approves (`gh alias set ap 'pr review --approve'`, then `gh ap 5`) passes the shim, which sees only the alias name. Tests: `python3 -m unittest discover -s scripts -p "test_learner_*.py"`.

## Checks

The checks need Python 3 and [pre-commit](https://pre-commit.com/). Run `pre-commit install` once per clone; the hooks then run on every commit, and CI runs them on every PR with `pre-commit run --all-files`. They cover whitespace, YAML/JSON syntax, private keys, `actionlint`, a block on committed Python bytecode, the rules-copy sync check, the unit tests for the attribution guard, the learner hooks and `review-map`, the settings sync check with its tests (`scripts/check_settings_sync.py` fails when a skill's Settings default differs from the contract), and the skill portability check with its tests (`scripts/check_skill_portability.py` fails when a workflow skill hard-codes a repo-specific value; such values belong in the repo's `AGENTS.md` "Agent workflow" section, whose keys `shared/agent-workflow.md` lists).

To run one check's tests alone: `python3 -m unittest discover -s plugins/idoud/skills/review-map`, or `-s scripts` for the checks and the guard.

## History

These plugins came from an earlier private marketplace, which keeps only skills tied to its owner's private planning tools. Skills specific to one project stay in that project's repo.

## Licence

[Apache-2.0](LICENSE).
