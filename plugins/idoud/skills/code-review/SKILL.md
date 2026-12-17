---
name: code-review
description: >-
  Review a pull request or diff for correctness bugs that would break
  production. Use when asked to review a PR, when application source
  changes, or when running a general code review. Do not use for
  markdown-only changes or for lint/format issues CI already catches.
  idoud:review-pr runs it as the default code review; call it alone for a quick look.
---

# Code review

Follow `REVIEW.md` if it exists, then `AGENTS.md` / `CLAUDE.md`.

## Scope

- Logic errors, regressions, broken edge cases, missing authZ on new routes
- Do not report lint, formatting, or types that CI enforces
- Do not report style nits on lines the PR did not change

## Process

1. Read the PR title, body, and diff (or `git diff` against the base branch).
2. Open surrounding files only when needed to verify a finding.
3. For each finding, cite `file:line` and a one-line why.
4. Severity: Important (must fix before merge) or Nit (optional). Cap Nits at five.
5. If nothing Important is found, say so in one sentence.

## Output

Post inline comments when the GitHub inline-comment tool is available; otherwise print a severity table. In review-only mode, which a caller such as `idoud:review-pr` asks for when it posts the review itself, print the table and post nothing.
