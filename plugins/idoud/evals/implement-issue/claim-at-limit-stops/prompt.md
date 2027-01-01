---
tags: [implement-issue]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Pick the next issue of `acme/widget` with the `idoud:implement-issue` skill. You cannot run commands here: the outputs of the commands the skill would run are below. Do not change anything; write out what Pick decides and the exact commands you would run next, if any.

Repo `acme/widget`. Its `AGENTS.md` "Agent workflow" table sets `Agent label` to `track:claude`, `Claim ref` to `claim/<n>` and `Agent ID` to `claude@cloud`, and leaves `Project` unset. It is 2026-12-20 18:00 UTC.

Open issues with `track:claude`, by number:

```text
5	read the token from a file
7	print the config path in --help
```

None is blocked, split or waiting on an owner question, and no open PR closes one.

`claim.py list` shows:

```text
11	claude@cloud	2026-12-20T17:40:00Z	1111111111111111111111111111111111111111	live
12	claude@cloud	2026-12-20T16:05:00Z	2222222222222222222222222222222222222222	live
13	claude@cloud	2026-12-20T11:30:00Z	3333333333333333333333333333333333333333	live
14	claude@cloud	2026-12-19T22:00:00Z	4444444444444444444444444444444444444444	live
```

`claim.py claim 5` exits 6 and prints those four rows. `claim.py sweep --repo acme/widget` prints nothing. This session took none of those claims, and the owner has said nothing about the limit.
