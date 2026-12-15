---
name: commit-message
description: >-
  Write a Conventional Commits style message: type(scope): imperative
  summary, with an optional body explaining why. Use before running `git
  commit`, or when the user asks for a commit message for a change already
  made. Do not use to decide what to change — only to describe a diff that
  already exists.
---

# Commit message

## Format

```text
<type>(<scope>): <imperative summary, no trailing period, <=72 chars>

<optional body: why, not what, wrapped at ~72 columns>
```

## Convention first

Before writing, read the commit rules in the repo's `AGENTS.md` or `CLAUDE.md` (type list, scope style, `Closes #n`, trailer bans). They win over the defaults here. If there are none, use the house rules in the `house-rules` plugin. Never add agent trailers such as `Co-Authored-By` or `Claude-Session`.

## Types

`feat`, `fix`, `docs`, `refactor`, `test`, `perf`, `chore`, `ci` (or the narrower list in the repo's AGENTS.md). Pick the one that matches the _primary_ effect of the diff, not every file touched.

## Scope

The folder or subsystem the diff lives in (for example `docs(github)`, `fix(python)`, `feat(api)`). Omit scope only when the change is truly repo-wide.

## Rules

- One logical change per commit. If the diff mixes an unrelated fix with a feature, ask whether to split it before writing the message.
- Summary is imperative present tense ("add", "fix", "move" — not "added", "fixes", "moving").
- Body explains _why_ when the diff alone doesn't make it obvious; skip the body for genuinely self-explanatory diffs.
- Never put a secret, token, or generated diff output in the message.
- Reference an issue or PR number in the body, not the summary line, when one exists.

## Process

1. Read the staged diff (`git diff --cached`), not the working tree, so the message matches what will actually commit.
2. Pick one type. If more than one applies equally, prefer the one a reviewer would search for later (`fix` over `refactor` when both are true).
3. Write the summary, then decide if a body is needed.
4. Do not run `git commit` yourself unless the user asked for that — this skill drafts the message.

## Output

The commit message only, ready to pass to `git commit -m` or a heredoc for a multi-line body. Do not add a trailing explanation after it.
