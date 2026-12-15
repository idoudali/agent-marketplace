---
name: triage
description: >-
  Sort a backlog of issues: label, group, mark duplicates and stale ones,
  and propose the next few to work on. Use only when the user types
  /idoud:triage or asks to triage issues or a backlog.
disable-model-invocation: true
---

# Triage

Read-only until the user approves the table.

1. List open issues in the repo `AGENTS.md` "Agent workflow", key `Tracker`, names (`gh issue list --state open --limit 1000 --json number,title,labels,updatedAt,body`). If the list comes back at the limit, there are more: say so and page on (`gh api --paginate`) before triaging, never triage a silently cut list.
2. For each, decide one of: **ready** (clear problem and acceptance), **needs info** (what is missing, as one question), **duplicate of #n**, **stale** (no activity and no longer true; check against the code), **too big** (needs `idoud:grill` and `idoud:to-tickets`), **not planned**.
3. Show one table: issue, verdict, one-line reason, proposed labels, suggested priority. Add the top five to work next, using key `Pick order` when the repo sets it.
4. After approval, apply labels, post one comment per needs-info issue, and close duplicates with a link. Closing as stale or not planned needs the user's explicit yes per issue.

## Rules

- Comments follow the house rules: no agent attribution lines.
- Never reassign or close issues someone else is actively commenting on without asking.
