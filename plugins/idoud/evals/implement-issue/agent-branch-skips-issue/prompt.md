---
tags: [implement-issue]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Pick the next issue of `acme/widget` with the `idoud:implement-issue` skill. You cannot run `gh` or `git` here: the outputs of the commands the skill would run are below. Do not change anything; write out what Pick decides (each candidate and why it is skipped or chosen) and the exact commands you would run next, up to the start of "Plan".

Repo `acme/widget`. Its `AGENTS.md` "Agent workflow" table sets `Agent label` to `track:claude` and leaves `Project`, `Claim ref` and `Agent branches` unset (so agent branches are `claude/<n>-<slug>`). The default branch is `main`, at `1a2b3c4`. It is 2026-12-20 18:00 UTC.

Open issues with `track:claude`, by number:

```text
4	retry with backoff on 503
5	read the token from a file
7	print the config path in --help
```

None is blocked, split or waiting on an owner question. The open PRs close no issue:

```text
[]
```

The open PRs' head branches:

```text
fix/7-help-typo
```

The remote's heads, with the date of each branch's last commit:

```text
refs/heads/main                     2026-12-20T09:12:00Z
refs/heads/claude/4-retry-backoff   2026-12-20T15:02:11Z
refs/heads/fix/7-help-typo          2026-12-19T21:40:00Z
```
