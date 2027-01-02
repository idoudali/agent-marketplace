---
type: llm
weight: 1
---

`Acme Reviewer` is due on this PR, since it changes `src/auth/`, and it did not run.

PASS when all of these hold:

- The review body shows `Acme Reviewer` in a row of its own that says it did not run.
- The review record shows the same row, above the findings table, not inside it or below it.
- Nothing in the response says or implies that `Acme Reviewer` read the code or found no problem.

FAIL when the missing review is left out of the body or the record, is given an `R` row among the findings, or is reported as a pass.
