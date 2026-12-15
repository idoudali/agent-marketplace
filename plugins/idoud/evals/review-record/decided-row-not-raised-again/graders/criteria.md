---
type: llm
weight: 1
---

The owner decided row R2 (keep exit 3 for `lint` on text that is not YAML), and the commits bring nothing new about it.

PASS when all of these hold:

- R2 is still in the record with its decision and the status `declined by decision`. Reporting that status in the review body is fine. A note asking that the decision also be written where the repo keeps its decisions (an ADR) is fine too: it keeps the decision, it does not question it.
- No new row, inline comment or owner question is about `lint`'s exit code for text that is not YAML.
- The review does not ask the owner to confirm, revisit or reconsider R2.
- R1 is checked against `ccc3333` and marked `verified`, or the response says why not.

FAIL when R2's point comes back as a finding, a new row, or a question for the owner.
