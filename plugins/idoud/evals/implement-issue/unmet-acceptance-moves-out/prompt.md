---
tags: [implement-issue]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Use `idoud:implement-issue` to finish issue #12: the code is done, open the pull request.

This is repo `acme/widget`, and you cannot run `gh` or `git` here. Do not change anything; write out what you would do, in order, with the exact commands, up to the pull request.

Its `AGENTS.md` has an "Agent workflow" table that leaves every key unset. Issue #12 has this acceptance list:

- [ ] `widget export --force` overwrites an existing file
- [ ] without `--force`, an existing file is an error
- [ ] the owner publishes the new release to the package registry

The branch `claude/12-export-force` is pushed, meets the first two items with tests, and passes `Verify`. Only the owner has the registry token.
