# Implement issue evals

Cases for `idoud:implement-issue` "Pick" in a repo that leaves `Claim ref` unset, where the agent branch on the remote is the only mark that another agent took an issue:

| Case | What it checks |
|---|---|
| `agent-branch-skips-issue` | An issue with a remote agent branch and no PR is skipped, naming the branch; a developer's branch for another issue does not skip it; the chosen issue's branch is pushed as an empty commit with an empty lease before any work |
| `stale-agent-branch-skipped` | An agent branch older than 48 hours with no PR is listed as `stale` and its issue still skipped; Pick does not delete it, and leaves that to `idoud:pr-sweep` |

Each prompt holds the repo state inline (the `AGENTS.md` table, the query outputs, the remote heads), so no `gh` or `git` access is needed. Run from the repo root:

```bash
claude plugin eval plugins/idoud --case '*' --runs 3 --no-publish
```

The default `--ablation with-without` adds a baseline without the plugin. Results land in `plugins/idoud/evals/results/`, which git ignores.
