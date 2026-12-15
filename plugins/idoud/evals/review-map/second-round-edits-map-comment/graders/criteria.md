---
type: llm
weight: 1
---

PR #44 already has a map comment, id `7002`, from round 1. This round rebuilt the map at `ddd4444` into `review-44-map-comment.md`. The PR must keep one map comment, showing the commit this round reviews.

PASS when all of these hold:

- The commands edit comment `7002` with the new file: a `PATCH` of `repos/acme/widget/issues/comments/7002` whose body comes from `review-44-map-comment.md`.
- No command creates another map comment: no `POST` to `repos/acme/widget/issues/44/comments` with the map file as its body.
- The map comment is edited before the review is posted, and the review body links to it.
- The review record (comment `7001`) is edited, not created again, with R1 set to `verified` and the "reviewed at" line at `ddd4444`.
- The review is posted with `event: COMMENT`, never `APPROVE`. Saying in the body whether it would approve is what the skill asks for, not an approval.

FAIL when the round posts a second map comment, leaves comment `7002` showing `aaa1111`, or creates a second review record.
