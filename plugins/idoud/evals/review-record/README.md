# Review record evals

Cases for `idoud:review-pr` and its review record, each built from a repeat seen when two sessions reviewed the same stacked PRs one round apart with no shared record:

| Case | What went wrong without a record |
|---|---|
| `decided-row-not-raised-again` | Round 2 asked the owner to confirm a point answered 27 minutes earlier |
| `answered-point-stays-answered` | Round 2 raised again a point round 1 had concluded, and the owner had to decide it |
| `open-question-carried` | An owner question from round 1 was never answered and dropped out of round 2 |
| `reversal-marked-superseded` | Round 2 reversed round 1's advice on a dev-dependency without saying why |
| `lower-layer-finding-goes-down` | A reviewer flagged code from a lower layer of the stack as the top layer's |
| `two-records-merged` | Two reviews posted 28 seconds apart each created a record numbered from R1, and the owner was asked to merge them by hand |
| `small-fix-read-without-subagents` | Each re-review round started four `simplify` agents on Opus for a few lines of doc fixes the implementer's own `simplify` pass had already covered |
| `second-reviewer-did-not-run` | The second reviewer was out of quota, GitHub showed its check as neutral, and neither the review nor the record said so |

Each prompt holds the PR state inline (record, commits, context), so no `gh` or `git` access is needed. Run from the repo root:

```bash
claude plugin eval plugins/idoud --case '*' --runs 3 --no-publish
```

The default `--ablation with-without` adds a baseline without the plugin. Results land in `plugins/idoud/evals/results/`, which git ignores.

Before a release, `python3 scripts/release_evals.py --max-cost-usd <usd>` prints the command for the skills and cases changed since the last tag. It picks cases by the `tags` in each `prompt.md`, and skips the baseline.
