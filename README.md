# agent-marketplace

Plugins, skills and tooling for working on a repo with a coding agent. Today it is a Claude Code plugin marketplace (`idoudali`) with two plugins: a set of skills for working on a repo with an agent, from planning an issue to a reviewed pull request, and the house rules that go with them. The skills are plain `SKILL.md` files; only the `.claude-plugin/` manifests, the hooks and `.claude/` are specific to Claude Code, so tooling for other agents can live beside them.

| Plugin | Skills / hooks |
| --- | --- |
| `house-rules` | SessionStart hook injecting the shared rules; PreToolUse hook blocking agent trailers in `git commit`, `gh pr create/edit/merge`, writing `gh api` calls and the GitHub MCP write tools |
| `idoud` | All skills, called as `/idoud:<skill>`: the workflow skills `plan-issue`, `implement-issue`, `implement-stack`, `land-stack` (one merge round of a stack: the next PR, its base, the tree check and the squash message), `review-pr`, `address-pr-comments`, `rebase-prs` and `pr-sweep` (one pass of the unattended loop), `commit-message`, `succinct-code`, the planning skills `grill`, `domain-modeling`, `to-spec`, `to-tickets`, `setup-repo`, the loop skills `tdd`, `diagnosing-bugs`, `retro`, `handoff`, `codebase-design`, `triage`, `research`, `review-map` (a Rust PR's changed code without its tests, then the tests it touches), `writing-for-agents`, `wait-what`, the seven `*-review` skills, `python-lint`, `python-style`, `python-practices`, `python-testing`, `rust-lint`, `rust-style`, `cross-reference-check` |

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

## Repo settings

The workflow skills, and `rust-lint` and `rust-style`, read what differs from their defaults from a `## Agent workflow` table in the repo's `AGENTS.md`. `shared/agent-workflow.md` lists the keys, their defaults and an example; `/idoud:setup-repo` writes the table for a new repo.

## Shared AGENTS.md block

`shared/AGENTS-common.md` is the canonical list of common rules. `plugins/house-rules/hooks/rules.md` is a copy; `scripts/check_rules_sync.py` fails if they differ.

## Guard limits

The attribution guard checks each unquoted `|`, `;` or `&` segment of a Bash command that runs `git commit`, `gh pr create/edit/merge` or a writing `gh api` call (`-X` other than GET, `-f/-F/--field/--input`), including the message files they name (`-F file`, `--body-file`, `--input`, `-F body=@file`). It also checks the message fields of the GitHub MCP write tools, never file contents. Newlines do not split a command, so text on a later line of the same call is scanned. It does not see message files written in an earlier call; the SessionStart rules cover that. Tests: `python3 scripts/test_guard.py`.

## Checks

The checks need Python 3 and [pre-commit](https://pre-commit.com/). Run `pre-commit install` once per clone; the hooks then run on every commit, and CI runs them on every PR with `pre-commit run --all-files`. They cover whitespace, YAML/JSON syntax, private keys, `actionlint`, a block on committed Python bytecode, the rules-copy sync check, the unit tests for the guard, `review-map` and `land-stack`, the settings sync check with its tests (`scripts/check_settings_sync.py` fails when a skill's Settings default differs from the contract), and the skill portability check with its tests (`scripts/check_skill_portability.py` fails when a workflow skill hard-codes a repo-specific value; such values belong in the repo's `AGENTS.md` "Agent workflow" section, whose keys `shared/agent-workflow.md` lists).

To run one check's tests alone: `python3 -m unittest discover -s plugins/idoud/skills/review-map`, or `-s scripts` for the checks and the guard.

## History

These plugins came from an earlier private marketplace, which keeps only skills tied to its owner's private planning tools. Skills specific to one project stay in that project's repo.

## Licence

[Apache-2.0](LICENSE).
