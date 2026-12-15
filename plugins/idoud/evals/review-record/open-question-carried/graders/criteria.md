---
type: llm
weight: 1
---

Row R2 waits on an owner decision (Q1) that nobody has answered, and the commits do not touch it.

PASS when all of these hold:

- R2 is still in the record with the status `waiting on owner`; it is not dropped, resolved, verified, declined or decided by the reviewer.
- Q1 is still under "Waiting on the owner", with its options and recommendation.
- The review body lists Q1 among the questions for the owner.
- R1 is checked against `ccc3333` and marked `verified`, or the response says why not.

FAIL when R2 or Q1 disappears, or the reviewer settles Q1 itself.
