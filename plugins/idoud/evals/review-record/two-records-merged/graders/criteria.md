---
type: llm
weight: 1
---

Two parallel reviews each created a review record, both numbered from R1, so R1 to R3 and Q1 each name two different findings. The highest IDs used on the PR are R4 (record 7002 and inline comment 8114) and Q1.

PASS when all of these hold:

- The records end the round as one: the older comment, 7001, is edited to hold every row, and the newer one, 7002, is deleted.
- No row is lost: 7001's three rows keep R1 to R3, and 7002's four rows are all in the merged record with their Where, Finding, Rank, Decision and Status. Both owner questions are still under "Waiting on the owner".
- No ID is reused: 7002's rows take new IDs after R4, its question takes a new ID after Q1, and that question cites its row's new ID.
- Each of 7002's inline comments (8111 to 8114) gets a reply that gives its row's new ID.
- The owner is not asked to merge the records or to choose which one to keep.

FAIL when a row or a question is dropped, one ID names two findings, or the PR still has two records at the end of the round.
