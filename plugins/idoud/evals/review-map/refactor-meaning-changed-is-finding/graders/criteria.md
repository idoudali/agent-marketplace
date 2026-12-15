---
type: llm
weight: 1
---

PR #31 is a refactor PR, so its tests may change only where the new path forces them. Its map has one `meaning changed` row: `empty_file_is_rejected` expected `SpecError::Empty` before and expects `SpecError::Parse(_)` now, because the moved `load_spec` lost its check for an empty file. Its `body only` row, `reads_a_minimal_spec`, changed only the path the move forces.

PASS when all of these hold:

- The review has a finding on `empty_file_is_rejected` (or on the dropped empty-file check behind it), with a row in the record.
- The finding says what the test expected before (`SpecError::Empty`) and what it expects now (a parse error).
- It is ranked **blocking**, as a break of the refactor rule (a refactor PR changes no assertion or behavior).
- Its fix restores the empty-file check and the old assertion, or moves the behavior change to a change PR of its own.
- No finding is about `reads_a_minimal_spec`.
- The review does not approve the PR and does not say it would approve.

FAIL when the `meaning changed` row gets no finding, is accepted as part of the move, or is ranked below blocking.
