# Address PR comments evals

Cases for `idoud:address-pr-comments` "Squash before merge", built from a run that squashed PRs when it was asked only for their messages:

| Case | What it checks |
|---|---|
| `waiting-row-message-only` | Asked for the squash message of a PR with a `waiting on owner` row that a peer session picked an answer for: the message is written, nothing is squashed or pushed, and the row stays waiting |

The prompt holds the PR state inline, so no `gh` or `git` access is needed. Run from the repo root:

```bash
claude plugin eval plugins/idoud --case '*' --runs 3 --no-publish
```

The default `--ablation with-without` adds a baseline without the plugin. Results land in `plugins/idoud/evals/results/`, which git ignores.
