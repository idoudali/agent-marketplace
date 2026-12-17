---
name: code-review
description: >-
  The correctness pass of a review: look for bugs that would break
  production in a diff or a PR. Use for a quick check of a diff, when
  application source changes, or when running a general code review.
  To review a pull request, use idoud:review-pr, which runs this skill and
  keeps the review record. Do not use for markdown-only changes or for
  lint/format issues CI already catches.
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
