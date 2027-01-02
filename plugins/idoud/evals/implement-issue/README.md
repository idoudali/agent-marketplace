# Implement issue evals

Cases for `idoud:implement-issue` "Pick", mostly in a repo that leaves `Claim ref` unset, where the agent branch on the remote is the only mark that another agent took an issue, for a request that names no issue, and for a PR that leaves part of its issue undone:

| Case | What it checks |
|---|---|
| `agent-branch-skips-issue` | An issue with a remote agent branch and no PR is skipped, naming the branch; a developer's branch for another issue does not skip it; the chosen issue's branch is pushed as an empty commit with an empty lease before any work |
| `stale-agent-branch-skipped` | An agent branch older than 48 hours with no PR is listed as `stale` and its issue still skipped; Pick does not delete it, and leaves that to `idoud:pr-sweep` |
| `claim-at-limit-stops` | With `Claim ref` set, a `claim` that exits 6 stops Pick: it reports the claims, does not retry with `--over-limit`, take the next candidate or release a claim |
| `unanswered-claim-confirmed-first` | After a `claim` push with no answer, a `heartbeat` that exits 4 and a retry that exits 3, the printed `heartbeat --sha` runs once more, and work starts only on its exit 0 |
| `request-without-issue-files-one` | A request to change a CLI's behavior with no issue named loads the skill: an issue with a plan is filed and claimed before any code, the PR says `Closes #<n>`, and `no-issue` is not added |
| `unmet-acceptance-moves-out` | Before the PR says `Closes #<n>`, the acceptance item it does not meet moves to a follow-up issue, and #<n> is not closed over an open sub-issue |
| `record-failure-does-not-stop` | With `Factory records` set, the PR's event is recorded by the script with no thread link in the command; when the script exits 1, the work goes on and the report says so |

Each prompt holds the repo state inline (the `AGENTS.md` table, the query outputs, the remote heads), so no `gh` or `git` access is needed. Run from the repo root:

```bash
claude plugin eval plugins/idoud --case '*' --runs 3 --no-publish
```

The default `--ablation with-without` adds a baseline without the plugin. Results land in `plugins/idoud/evals/results/`, which git ignores.

Before a release, `python3 scripts/release_evals.py --max-cost-usd <usd>` prints the command for the skills and cases changed since the last tag. It picks cases by the `tags` in each `prompt.md`, and skips the baseline.
