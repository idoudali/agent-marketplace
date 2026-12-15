---
name: grill
description: >-
  Interview the user about a plan or design, one question at a time, until
  both sides share one understanding, then record the settled terms and
  decisions with idoud:domain-modeling. Use only when the user types
  /idoud:grill or asks to be grilled on a plan; never start it on your own.
disable-model-invocation: true
---

# Grill

A relentless but short interview. The goal is shared understanding before any spec or code, not a long document.

## Process

1. Read what the plan touches first: the code, `AGENTS.md`, the glossary and ADRs if the repo has them (see `idoud:domain-modeling`). Never ask what the code or docs already answer.
2. Ask **one question at a time**, each with your recommended answer, so the user can say "yes" or correct it. Go in this order:
   - the problem and who has it
   - the words: any term used in two senses, or two words for one thing
   - the edges: what is out of scope, what must never happen
   - the hard parts: failure, concurrency, migration, rollback
   - how it will be checked: the acceptance test, through the entry point the user runs
3. Test each answer with a concrete case ("so if a user does X while Y, then Z?"). A vague answer is not settled; ask again with an example.
4. When a term or a hard decision settles, hand it to `idoud:domain-modeling` at once, not at the end.
5. Stop when every branch of the plan has an answer, or the user says stop. End with a summary of five lines or fewer: the agreed problem, the terms written, the decisions recorded, the open questions.

## Rules

- Do not write code, a plan or a spec during the interview.
- Do not clear the session afterwards; the next step (`idoud:to-spec`) reads it.
- If the plan is too big for one session, say so and propose how to cut it, then grill the first piece.
