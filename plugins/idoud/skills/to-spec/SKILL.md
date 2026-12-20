---
name: to-spec
description: >-
  Turn a settled conversation (usually after idoud:grill) into a short written
  spec: problem, scope, behavior, acceptance tests. Use only when the user
  types /idoud:to-spec or asks to write the spec for what was just agreed.
disable-model-invocation: true
---

# To spec

Write down what was agreed, no more. If the session settled nothing, say so and suggest `idoud:grill` first.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first (the marketplace's `shared/agent-workflow.md` is the contract).

- `AGENTS.md` "Agent workflow", key `Spec location`: where the spec is written (an issue, a file path or a folder).
- No `Spec location`: the body of the issue in key `Tracker`, in the repo's issue form (its acceptance list is the acceptance tests below); with no tracker, `docs/specs/<slug>.md`.
- A spec for a design that belongs to a project folder or a design doc the repo already keeps goes there, in that doc's style. Follow the repo's folder rules, frontmatter and checks.
- Never a Superpowers or other local scratch folder; a repo's rule against committing those wins.

## Shape

```markdown
## Problem
Who has it and what goes wrong today, in three sentences.

## Out of scope
What this will not do.

## Behavior
What the user sees or does, in the repo's glossary words. One short paragraph or list per case, including the failure cases.

## Acceptance tests
Each one runs through the entry point the user uses (command, endpoint, screen) and states input and expected result.

## Decisions
Links to ADRs written, and decisions that stay in this spec only.

## Open questions
Anything not settled, in the format of `idoud:plan-issue` "Every issue records its plan or its open questions" (numbered, with the options, a recommended answer and who decides), or `None`. If this list is long, go back to `idoud:grill`.
```

## Rules

- Use the glossary's terms; if you need a new word, stop and settle it with `idoud:domain-modeling`.
- No implementation plan, file names or task list: that is `idoud:plan-issue` and `idoud:to-tickets`.
- Show the spec to the user and wait for approval before anything else reads it as final.
