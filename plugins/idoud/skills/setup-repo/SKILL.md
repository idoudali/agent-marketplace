---
name: setup-repo
description: >-
  Set up a repo to use the shared workflow skills: ask the few questions and
  write the "Agent workflow" table in AGENTS.md. Use only when the user
  types /idoud:setup-repo or asks to onboard a repo to the idoud skills.
disable-model-invocation: true
---

# Set up a repo

The contract is `shared/agent-workflow.md` in the marketplace repo, idoudali/agent-marketplace: the keys, their defaults and an example. It is not shipped with the plugin, so fetch it first: `gh api repos/idoudali/agent-marketplace/contents/shared/agent-workflow.md -H 'Accept: application/vnd.github.raw'`.

1. **Look before asking.** Read `AGENTS.md`, `CLAUDE.md`, the CI config and task runner files (`justfile`, `mise.toml`, `Makefile`, `package.json`, `Cargo.toml`). Fill in everything you can find: the test and verify commands, the PR template, the size-limit exclusions (lock files, snapshots).
2. **Ask only what is left**, in one message, with your guess for each: where issues live (`Tracker`), the agent label if any, the GitHub Project and its fields if any, the review skill, the branch pattern for agent branches, where specs go (`Spec location`).
3. **Write** a `## Agent workflow` table to `AGENTS.md` with only the keys that differ from the defaults. If `AGENTS.md` does not exist, create it with that section and nothing else; if it exists, add the section and leave other text alone.
4. **Enable the plugins** in the repo's `.claude/settings.json` (`extraKnownMarketplaces` and `enabledPlugins` for `idoud@idoudali` and `house-rules@idoudali`, marketplace source `idoudali/agent-marketplace`), as the marketplace README shows, merging with what is there.
5. Show the diff and open a PR for it on its own branch.

## Rules

- Do not invent values; a key you cannot confirm stays out and takes its default.
- Do not copy the skills into the repo.
- Never edit a repo's rules that lift or narrow the house rules; ask first.
