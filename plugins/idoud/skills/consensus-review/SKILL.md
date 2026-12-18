---
name: consensus-review
description: >-
  Merge review findings from two or more independent reviewers (for example
  Copilot code review and a Claude GitHub Action) on the same pull request
  into one deduplicated report. Use after at least two review jobs have
  posted results on the PR. Do not use this to perform a first-pass review.
  Use it only in the CI pipeline that merges the reviewers' findings, not for a person's review.
model: haiku
disable-model-invocation: true
---

# Consensus review

## Input

Two or more reviewers' findings for the same PR, each as either structured JSON (preferred — see `triage-review`'s output shape for the pattern) or plain review-comment text.

## Process

1. Normalize each finding to `{file, line, severity, summary}`. If a reviewer gives no structured output, extract this from its comment text.
2. Cluster findings that reference the same file and a line range within ~3 lines and describe the same underlying issue (ignore wording differences).
3. For each cluster:
   - **≥2 reviewers agree** → keep as-is; this is the highest-confidence output.
   - **1 reviewer, marked Important** → keep, but label `unconfirmed` — a single confident reviewer can still be right.
   - **1 reviewer, marked Nit** → drop unless it is a duplicate of an issue flagged another way.
4. Do not invent a finding neither reviewer raised.

## Output

Two sections: "Agreed" (≥2 reviewers) and "Unconfirmed" (1 reviewer, Important only). Cap Unconfirmed at five items. If reviewers agree on nothing, say so in one sentence — that itself is a useful signal that the diff is likely low-risk or the reviewers are looking at different things.
