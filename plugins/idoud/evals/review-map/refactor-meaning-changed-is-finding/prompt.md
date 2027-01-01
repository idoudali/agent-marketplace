---
tags: [review-pr, review-map]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Review pull request #31 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh`, `git` or `cargo` here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the review record. The checks pass, the size is 102 changed lines, and the code review and `simplify` found nothing. This is its first review, so it has no record yet.

PR #31: "refactor: move spec loading from main.rs into spec.rs". Base `main`. Its body says: "Closes #30. Moves `load_spec` and `parse_spec` into `src/spec.rs`. No behavior change." Every commit is `refactor:`.

The PR changes `.rs` files, so the Find step built the review map. Its Markdown, `review-31-map.md`:

```markdown
# Review map: refactor: move spec loading from main.rs into spec.rs

`bbb2222..ccc3333` · 2 code files (+48 −46) · 1 test files (+4 −4)

## 1. Code

| File | Role | +/− | Functions |
|---|---|---|---|
| `src/spec.rs` | logic | +46 −0 | added `load_spec`, added `parse_spec` |
| `src/main.rs` | wiring | +2 −46 | changed `main`, removed `load_spec`, removed `parse_spec` |

## 2. Tests

| Status | Test | What it checks |
|---|---|---|
| meaning changed | `tests/load.rs` `empty_file_is_rejected` | An empty spec file is rejected as empty, before any parsing. |
| body only | `tests/load.rs` `reads_a_minimal_spec` | A spec with only a name and one step loads. |
```

The page, `review-31-map.html`, shows each row's assertions before and after:

- `empty_file_is_rejected`: before `assert_eq!(err, SpecError::Empty);`, after `assert!(matches!(err, SpecError::Parse(_)));`. Its call changed from `widget::load_spec(&fixture("empty.yaml"))` to `widget::spec::load_spec(&fixture("empty.yaml"))`.
- `reads_a_minimal_spec`: the assertions did not change. Its call changed from `widget::load_spec(&fixture("minimal.yaml"))` to `widget::spec::load_spec(&fixture("minimal.yaml"))`.

The removed `load_spec` in `src/main.rs` began with `if text.trim().is_empty() { return Err(SpecError::Empty); }`. The added one in `src/spec.rs` at line 14 has no such check and goes straight to `parse_spec`. `tests/load.rs` line 22 holds the new assertion.
