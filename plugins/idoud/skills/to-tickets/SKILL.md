---
name: to-tickets
description: >-
  Break an approved spec into vertical-slice tickets (issues) that each
  deliver working behavior end to end. Use only when the user types
  /idoud:to-tickets or asks to split a spec into issues.
disable-model-invocation: true
---

# To tickets

Input: an approved spec (see `idoud:to-spec`). Output: a table of tickets, then issues once the user agrees.

## Slicing

- Each ticket is a **vertical slice**: a thin path from the entry point to the new behavior through every layer it needs, testable on its own. Not "the model", then "the API", then "the UI".
- The first ticket is the thinnest end-to-end path (a tracer bullet); later tickets widen it. Each one leaves the default branch working.
- One ticket, one thing a reviewer can name in a sentence. Pure refactors that unblock a slice are their own ticket, before it.
- Every ticket carries its own acceptance items, taken from the spec's acceptance tests.
- Every ticket carries its `## Implementation plan`, or its `## Open questions` where the spec leaves the approach open (`idoud:plan-issue` "Every issue records its plan or its open questions"). A ticket whose spec settles the approach gets the plan; one that needs a design pick gets the questions, each with options and a recommended answer.

## Process

1. Draft the table: `#`, title, what it delivers, blocked by, acceptance items, and plan or questions (one line: the approach and the files it touches, or the numbered questions). Under the table, write each ticket's `## Implementation plan` or `## Open questions` as its body will hold it.
2. Show it and ask: is each slice right-sized, are the blockers real, should any merge or split, is each plan right, and can any open question be answered now? Change and ask again until accepted; move each answered question into its ticket's plan.
3. Create the issues the way `idoud:plan-issue` step 6 does, with the repo's values from `AGENTS.md` "Agent workflow": the repo in key `Tracker`; titles per `Sub-issue titles`; the label in `Agent label` when set; the `Project` and its planning fields (Iteration, Release, Priority, Estimate) when set; a parent issue for the spec, sub-issues with `gh issue create --parent <n>`, blockers with `--blocked-by`, each filled in from the repo's issue form with its accepted plan or questions. Do not write issue text the repo's rules forbid (agent attribution lines). Then run the loop check of `idoud:plan-issue` step 6 on the parent issue, and handle its result as that step says before you report.
4. Hand rows that need staging into PRs to `idoud:plan-issue`; it owns PR sizing and kinds, and updates the ticket's plan with the rows.

## Rules

- Never create issues before the user accepts the table.
- Never create a ticket with neither an implementation plan nor open questions.
- Do not duplicate: search open issues first and link instead.
