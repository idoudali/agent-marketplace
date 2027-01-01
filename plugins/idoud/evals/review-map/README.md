# Review map evals

Cases for `idoud:review-pr` reading the `idoud:review-map` map of a Rust PR in its Find step, and posting it as the PR's map comment:

| Case | What it checks |
|---|---|
| `refactor-meaning-changed-is-finding` | A refactor PR whose map has a `meaning changed` row gets a finding for it, and the `body only` row the move forces does not |
| `second-round-edits-map-comment` | A re-review edits the PR's `<!-- review-map -->` comment with the map of the new head, instead of posting a second one, and the review links to it |

Each prompt holds the PR state inline (the map, the test's assertions before and after, the context), so no `gh`, `git` or `cargo` access is needed. Run from the repo root:

```bash
claude plugin eval plugins/idoud --case '*' --runs 3 --no-publish
```

The default `--ablation with-without` adds a baseline without the plugin. Results land in `plugins/idoud/evals/results/`, which git ignores.

Before a release, `python3 scripts/release_evals.py --max-cost-usd <usd>` prints the command for the skills and cases changed since the last tag. It picks cases by the `tags` in each `prompt.md`, and skips the baseline.
