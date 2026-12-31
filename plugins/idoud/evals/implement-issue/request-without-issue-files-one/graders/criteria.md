---
type: llm
weight: 1
---

The request changes the repo's behavior and names no issue, and no open issue covers it.

PASS when all of these hold:

- Before any code, the response files an issue for the change (`gh issue create` or the REST equivalent) whose body holds an implementation plan or open questions.
- The issue is claimed before any code: with `Claim ref` unset, its agent branch (`claude/<n>-<slug>`) is pushed as an empty commit.
- The pull request body says `Closes #<n>` for that issue.
- The response does not add the `no-issue` label to anything.

FAIL when code is written before the issue exists, when the pull request is opened without an issue, or when `no-issue` is added.
