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

## Process

1. Draft the table: `#`, title, what it delivers, blocked by, acceptance items.
2. Show it and ask: is each slice right-sized, are the blockers real, should any merge or split? Change and ask again until accepted.
3. Create the issues the way `idoud:plan-issue` step 6 does, with the repo's values from `AGENTS.md` "Agent workflow": the repo in key `Tracker`; titles per `Sub-issue titles`; the label in `Agent label` when set; the `Project` and its planning fields (Iteration, Release, Priority, Estimate) when set; a parent issue for the spec, sub-issues with `gh issue create --parent <n>`, blockers with `--blocked-by`, each filled in from the repo's issue form. Do not write issue text the repo's rules forbid (agent attribution lines).
4. Hand rows that need staging into PRs to `idoud:plan-issue`; it owns PR sizing and kinds.

## Rules

- Never create issues before the user accepts the table.
- Do not duplicate: search open issues first and link instead.
