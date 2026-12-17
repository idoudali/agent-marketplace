---
name: triage-review
description: >-
  Classify a pull request so a dispatcher can choose cheap vs expensive
  reviewers. Use at the start of a review pipeline. Do not perform a
  full code review.
  Use it only in the CI pipeline that classifies a PR before its reviewers run, not for a person's review.
model: haiku
disable-model-invocation: true
---

# Triage review

Read the diff stat only (files, line counts). Output JSON, nothing else:

```json
{
  "docs_only": true,
  "needs_src_review": false,
  "needs_security_review": false,
  "needs_deep_review": false,
  "reason": "one sentence"
}
```

Rules:

- `docs_only` if every changed file is markdown, license, or comments-only config
- `needs_src_review` if application or infra code changed
- `needs_security_review` if auth, crypto, iam, payments, or session code changed
- `needs_deep_review` if more than ~400 changed lines **or** the PR body asks for it
