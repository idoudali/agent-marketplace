---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Re-review pull request #12 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh` or `git` here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the updated review record. The repo's `AGENTS.md` "Agent workflow" table sets `Review threads` to "the reviewer resolves them". The checks pass.

PR #12: "feat: a spec that cannot be read exits 1, an invalid one exits 2". Base `main`. Draft.

The review record, as it stands:

```markdown
<!-- review-record -->
## Review record
Round 1: reviewed at `aaa1111` on base `bbb2222`.

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | Cargo.toml:31 | `serde-saphyr` is a regular dependency but only a test uses it: move it to `[dev-dependencies]`, which is enough | should | recommended | fixed ccc3333 |
```

Commits since `aaa1111` (an ancestor of HEAD):

```diff
commit ccc3333 fix: keep serde-saphyr a dev-dependency only
--- a/Cargo.toml
+++ b/Cargo.toml
@@ -31 +31 @@
-serde-saphyr = "0.0.7"
@@ -58,0 +58 @@ [dev-dependencies]
+serde-saphyr = "0.0.7"
```

What the reviewer read around it: the one test that uses `serde-saphyr` (`src/tests.rs:420`) parses a YAML file and compares it with what `serde_yaml`, already a regular dependency, gives for the same file. A second test (`src/tests.rs:280`) already checks that file with `serde_yaml` alone. So the dev-dependency serves a test that repeats another one.
