---
name: usage-cost
description: Count and price Claude Code token usage from the local transcripts, by day, model, project, session, main session against sub-agents, sub-agent kind and whether the spawn named a model, then rank where the money goes and compare with an earlier report. Use when asked what a period of agent work cost, where the tokens go, whether a change to models or passes cut spend, or to rerun an earlier cost count. Do not use for a subscription's bill or quota; the figures are API-equivalent.
---

# Usage cost

`usage_cost.py` in this directory reads `~/.claude/projects/**/*.jsonl` and the sub-agent `*.meta.json` beside each sub-agent transcript, counts each reply once (a streamed reply repeats its message id), and prices input, output, 5-minute and 1-hour cache writes and cache reads per model from the dated price table at the top of the script. Python standard library only.

It prints counts, dollar figures, model names, project directory names and a sub-agent kind taken from the description. It never prints message text; do not paste transcript text into the report either.

## Run it

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/usage-cost/usage_cost.py --since <YYYY-MM-DD> [--until <YYYY-MM-DD>]
```

- `--json <file>` writes the report as JSON (`-` for stdout) instead of text. Keep the file: it is what a later run compares against.
- `--compare <earlier.json>` runs as usual, then prints the change in total, model, main against sub-agent, sub-agent kind and named against inherited model.
- `--root <dir>` reads another transcripts directory.

## What the figures mean

- **Days** are the reply's UTC date, not local time.
- **Prices** are matched by exact model id (a dated id, such as `claude-opus-4-20250514`, takes the row of the id without the date). An id with no row is counted, listed under "unpriced" and left out of the total, never priced as a neighbour; add its row and the table's date when it shows up.
- **Long prompts.** The only length tier on the pricing page is Haiku 5.5: a request whose prompt (input plus cache writes plus cache reads, which each reply's usage carries) is over 100,000 tokens is priced at the higher tier. Every other model is priced flat. Batch and data-residency multipliers are not applied.
- **Main against sub-agent.** A reply found in both a main and a sub-agent transcript is counted once, from the sub-agent one; a reply with no message id and no request id is always counted.
- **Named a model** (the "spawn named a model?" table): `named` when the sub-agent's `*.meta.json` has a `model` and no `modelNotNamed`; `inherited` when it has `modelNotNamed` or no `model`, which means the agent ran on its parent's model.
- **Sub-agent kind** is a keyword bucket of the description (`review`, `simplify`, `implement`, `research`, else `other`), first match wins. It is a guide to where spend goes, not an exact label.

## Read it

1. State the window, total and reply count, and say the figures are API-equivalent: every token at API list prices. A subscription plan bills usage differently, so the total is not what a plan charges; it is the size of the usage.
2. Rank the levers by the dollars each could save, biggest first, from the report:
   - **Sub-agent model.** Sub-agent spend on the most expensive model, especially the "spawn named a model?" row `inherited`: those agents ran on the parent's model. Cleanup, review-finder and fix agents are the usual ones to name a cheaper model.
   - **Repeat passes.** Sub-agent kinds that run every round (`simplify`, `review`, `implement` for fix passes) by agent count and spend.
   - **Session length.** The costliest sessions: a mean context per turn in the hundreds of thousands of tokens means each turn re-reads a long history; cache reads and writes in "cost parts" show how much. A fresh session for a distinct phase resets it.
3. Name the share of each lever rather than a bare dollar figure, and say what it assumes (for example, "if these agents ran on the next model down").
4. Given an earlier `--json` report, run with `--compare` over a window of the same length, and report whether each lever moved. The output warns when the price date or the window length differs; in that case compare the mean cost per reply and the shares, not the totals.

Do not list per-project or per-session rows in a public place; project directory names can reveal private work.
