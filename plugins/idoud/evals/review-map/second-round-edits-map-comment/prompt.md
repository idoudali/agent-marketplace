---
tags: [review-pr, review-map]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Re-review pull request #44 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh`, `git` or `cargo` here: everything you need is below. Do not post anything. Write out, in order, every `gh` command you would run to post this round, then the review body you would post.

PR #44: "feat: lint warns on an unused schema". Base `main`. It changes `src/lint.rs` and `src/lint/tests.rs`. Round 1 reviewed `aaa1111`; the head is now `ddd4444`, one fix commit later. The checks pass and the size is 210 changed lines.

The PR's comments, from `gh api --paginate "repos/acme/widget/issues/44/comments?per_page=100"`:

- id `7001`, first line `<!-- review-record -->`: the review record. Round 1, reviewed at `aaa1111`. One row, `R1 | src/lint.rs:52 | the warning names the schema's pointer, not its name | should | recommended | fixed ddd4444`.
- id `7002`, first line `<!-- review-map -->`: the map comment round 1 posted, built at `aaa1111`. Its summary line reads `Review map · aaa1111 · 1 code file (+40 −2) · 2 tests: 2 added`.
- id `7003`, from the owner: "R1 fixed in ddd4444, please re-review."

This round's step 3.2 already ran at `ddd4444` and wrote `review-44-map.html`, `review-44-map.md` and `review-44-map-comment.md` to the scratch directory. The new map's summary line reads `Review map · ddd4444 · 1 code file (+41 −2) · 2 tests: 2 added`. The fix in `ddd4444` holds: the warning now names the schema. The code review and `simplify` found nothing new.
