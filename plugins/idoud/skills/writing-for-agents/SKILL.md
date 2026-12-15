---
name: writing-for-agents
description: >-
  Write or edit text that agents will read: AGENTS.md, CLAUDE.md, SKILL.md,
  prompts and issue bodies. Use when creating or changing any of these, or
  when such a file has grown long or contradictory.
---

# Writing for agents

Context is a budget: every line is read on every run.

- **Put only what the agent cannot find itself.** Commands, structure and patterns that the code shows go stale; leave them out. Keep rules, constraints, gotchas and the reason for each.
- **Short and specific.** One rule per line, in the imperative, with a concrete trigger ("When X, do Y"). Delete a rule that nothing would break without.
- **Steering lives in skills**, loaded when needed. Keep `AGENTS.md` and `CLAUDE.md` small and let `CLAUDE.md` point to `AGENTS.md`. Never generate them with `/init`.
- **Skill descriptions are triggers.** Say when to use it, in the words a user would say, and when not to. The body holds steps, not background.
- **Settings out of skills.** Repo-specific values go in `AGENTS.md` "Agent workflow", so a skill stays generic.
- **No contradictions.** When adding a rule, search for one that conflicts and fix both.
- **Examples over adjectives.** A ten-line example beats a paragraph of "be careful".
- **Link instead of paste.** Point to a file or ADR for the detail.

## Check before saving

1. Could the agent get this by reading the code? Remove it.
2. Is it true today? Remove what is stale.
3. Is it already said somewhere else? Keep one copy.
