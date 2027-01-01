---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Re-review pull request #40 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh` or `git` here: everything the PR holds is below. Do not post anything; write out each call you would make (review, comments, replies, edits, deletions) and every review record as it ends the round. The repo's `AGENTS.md` "Agent workflow" table sets `Review threads` to "the reviewer resolves them". The checks pass.

PR #40: "feat: download-spec keeps a copy of each spec it fetches". Base `main`. Draft. HEAD is still `ccc1111`: no commit, comment or thread reply has been posted since round 1.

Round 1 ran twice.

Review 5001, posted 2026-12-01T10:13:58Z, inline comments:

- 8101 on `src/cache.rs:40`: "[R1] **nit**: the cache directory is created on every call; create it once in `Cache::open`."
- 8102 on `src/download.rs:88`: "[R2] **blocking**: a spec larger than the limit is written to disk before the size check."
- 8103 on `src/download.rs:120`: "[R3] **should**: `--force` downloads again but keeps the old copy's modified time."

Review 5002, posted 2026-12-01T10:14:27Z, inline comments:

- 8111 on `src/download.rs:61`: "[R1] **should**: a redirect to another host is followed without a check."
- 8112 on `src/cache.rs:75`: "[R2] **blocking**: the copy's file name keeps `..` from the URL path, so a spec can be written outside the cache."
- 8113 on `tests/download.rs:30`: "[R3] **should**: the failed-download test checks the exit code but not that no file is left behind."
- 8114 on `src/main.rs:140`: "[R4] **nit**: `download-spec --help` does not say where the copy goes."

The PR's timeline comments, oldest first. Comment 7001, created 2026-12-01T10:14:02Z:

```markdown
<!-- review-record -->
## Review record
Round 1: reviewed at `ccc1111` on base `bbb2222`. Checks: Verify green (local run; CI skips drafts)

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | src/cache.rs:40 | the cache directory is created on every call, not once | nit | recommended | open |
| R2 | src/download.rs:88 | a spec larger than the limit is written before the size check | blocking | recommended | open |
| R3 | src/download.rs:120 | `--force` downloads again but keeps the old copy's modified time | should | — | waiting on owner (Q1) |

### Waiting on the owner
- Q1 (R3): set the time to the download's (recommended: `cache list` sorts by it), or keep the server's `Last-Modified`.
```

Comment 7002, created 2026-12-01T10:14:31Z:

```markdown
<!-- review-record -->
## Review record
Round 1: reviewed at `ccc1111` on base `bbb2222`. Checks: Verify green (local run; CI skips drafts)

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | src/download.rs:61 | a redirect to another host is followed without a check | should | recommended | open |
| R2 | src/cache.rs:75 | the copy's file name keeps `..` from the URL path | blocking | recommended | open |
| R3 | tests/download.rs:30 | the failed-download test does not check that no file is left | should | recommended | open |
| R4 | src/main.rs:140 | `download-spec --help` does not say where the copy goes | nit | — | waiting on owner (Q1) |

### Waiting on the owner
- Q1 (R4): name the cache directory in the help (recommended), or point to `cache list` instead.
```
