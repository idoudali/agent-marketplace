---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Re-review pull request #30 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh` or `git` here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the updated review record. The repo's `AGENTS.md` "Agent workflow" table sets `Review threads` to "the reviewer resolves them". The checks pass.

PR #30: "feat: give each error the tool raises a kind that names its cause". Base `feat/29-typed-usage-error`. Draft. No comment or thread reply has been posted since round 1.

The review record, as it stands:

```markdown
<!-- review-record -->
## Review record
Round 1: reviewed at `aaa1111` on base `bbb2222`.

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | src/main.rs:220 | the `no_spec` description names only the flag, not the environment variable | nit | recommended | fixed ccc3333 |
| R2 | src/main.rs:268 | `UnsupportedCommand` is listed in every schema, but only tests build it: no command raises it | nit | — | waiting on owner (Q1) |

### Waiting on the owner
- Q1 (R2): keep the kind and say in its description that no command raises it yet (recommended while the command that needs it is planned), or drop it until one does.
```

Commits since `aaa1111` (an ancestor of HEAD):

```diff
commit ccc3333 docs: name the flag and the variable in the no_spec description
--- a/src/main.rs
+++ b/src/main.rs
@@ -219,2 +219,3 @@
-    /// The command needs a spec and none was given with --spec
+    /// The command needs a spec and none was given, with --spec or
+    /// WIDGET_SPEC
```
