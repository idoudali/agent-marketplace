---
name: domain-modeling
description: >-
  Keep a repo's domain language and hard decisions on disk: write terms to
  the glossary and architecture decisions to the repo's ADR folder (default docs/adr/). Use when a term is
  ambiguous or has just been settled, when a hard-to-reverse decision is made,
  when writing or editing a glossary or ADR, or when idoud:grill hands over
  a settled term.
  idoud:grill, idoud:to-spec, idoud:codebase-design and idoud:review-pr call it.
---

# Domain modeling

The repo's words and its few hard decisions live in files, so every session and every agent uses the same vocabulary (the ubiquitous language of domain-driven design).

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first (the marketplace's `shared/agent-workflow.md` is the contract). These keys name the files:

- `AGENTS.md` "Agent workflow", key `Glossary location`: where the glossary lives.
- `AGENTS.md` "Agent workflow", key `ADR location`: the folder of the ADRs.
- `AGENTS.md` "Agent workflow", key `ADR naming`: how an ADR file is named and numbered.

A key the table leaves out:

- no `Glossary location`: `GLOSSARY.md` at the repo root;
- no `ADR location`: `docs/adr/`;
- no `ADR naming`: `NNNN-slug.md`, zero-padded, numbers never reused (for example `0001-event-sourced-orders.md`).

## Files

- Look for existing records first: the `ADR location` folder, and any decision log or index the repo's `AGENTS.md` or `CLAUDE.md` names. Follow their numbering, format and rules; they win over the defaults below.
- Several bounded contexts: a `GLOSSARY-MAP.md` next to the glossary lists the contexts and the folder of each. Each context has its own glossary and ADR folder (same names, under the context's folder); decisions that span contexts go in the repo-level ADR folder.
- If the repo keeps a decision log, add a row for each ADR and link both ways.
- Create each file or folder only when its first entry exists.

## Glossary

- Terms only: one canonical name, one or two sentences, and the words it replaces ("not: ..."). No implementation details, no specs, no notes.
- Write an entry the moment a term is settled, not in a batch at the end.
- When the user or the code uses a word that conflicts with an entry, say so and settle which one wins before going on. When a word is vague, propose one canonical term and test it on a concrete case.
- Check claims against the code. If the code says otherwise, report it; do not silently change either side.

## ADR

Offer an ADR only when all three hold:

1. It is hard to reverse.
2. It would surprise a reader who lacks the context.
3. It is the result of a real trade-off between options.

Most sessions produce none; that is correct. Everything else stays in the conversation or the PR.

Write it in the repo's format if it has one. Otherwise: title, status (proposed, accepted, superseded by the new ADR's number), context, options considered with the trade-off, decision, consequences. Keep it to one page. Never edit an accepted ADR's decision: supersede it with a new one.

You draft an ADR as `proposed`. It becomes `accepted` only when the user says so (and where the repo says only the owner decides, only then).

## Rules

- Never invent a term to sound precise; a name the user already uses beats a better one.
- Show the user each new entry or ADR before the commit that adds it.
