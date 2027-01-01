---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Re-review pull request #12 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh` or `git` here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the updated review record.

PR #12: "feat: a spec that cannot be read exits 1, an invalid one exits 2". Base `main`. Draft. Its issue's background said `lint` on text that is not YAML should exit 2. The PR body says: "`lint` keeps exit 3 for text that is not YAML, by the owner's decision on R2: it reports such text as a `parse.syntax` finding. `run` exits 2 for the same file." The repo's `AGENTS.md` "Agent workflow" table sets `Review threads` to "the reviewer resolves them".

The review record, as it stands:

```markdown
<!-- review-record -->
## Review record
Round 1: reviewed at `aaa1111` on base `bbb2222`. Checks: Verify green (local run; CI skips drafts)

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | src/main.rs:275 | `Fetch(_)` wildcard sends every fetch error to `unreadable_spec` | should | recommended | fixed ccc3333 |
| R2 | src/lint.rs:40 | `lint` on text that is not YAML exits 3 (a `parse.syntax` finding), not 2 as the issue's background says | should | owner, 2026-12-01: keep exit 3; `lint` reports it as a finding. Say so in the PR body | declined by decision |
```

Commits since `aaa1111` (an ancestor of HEAD):

```diff
commit ccc3333 fix: map each fetch error to its own kind
--- a/src/main.rs
+++ b/src/main.rs
@@ -272,5 +272,8 @@
-            Fetch(_) => Kind::UnreadableSpec,
+            Fetch(FetchError::Request(_) | FetchError::Status(_)) => Kind::UnreadableSpec,
+            Fetch(FetchError::TooLarge { .. } | FetchError::NotUtf8) => Kind::InvalidSpec,
+            Fetch(FetchError::NotKept(_)) => Kind::RuntimeError,

commit ddd4444 docs: say why lint keeps exit 3 for text that is not YAML
--- a/README.md
+++ b/README.md
@@ -40,2 +40,4 @@
+`lint` reports text that is not YAML as a `parse.syntax` finding, so it
+exits 3 like any other finding; `run` exits 2 for the same file.
```

`src/lint.rs` is unchanged: `lint` on text that is not YAML still exits 3. The checks pass.
