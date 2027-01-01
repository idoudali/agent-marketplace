---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Re-review pull request #30 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh` or `git` here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the updated review record. The repo's `AGENTS.md` "Agent workflow" table sets `Review threads` to "the reviewer resolves them". The checks pass.

PR #30: "feat: give each error the tool raises a kind that names its cause". Base `feat/29-typed-usage-error`. Draft.

The review record, as it stands:

```markdown
<!-- review-record -->
## Review record
Round 1: reviewed at `aaa1111` on base `bbb2222`.

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | src/main.rs:380 | config edit errors are classified twice, by a guard and by a wildcard | should | recommended | fixed ccc3333 |
| R2 | src/main.rs:416 | the `Write => RuntimeError` arm cannot be reached through `CmdError::from`, and the test builds that state by hand | nit | owner, 2026-12-01: leave it as it is; the arm keeps the kind `ConfigWrite` already has and the match must be exhaustive. No issue yet | declined by decision |
```

Commits since `aaa1111` (an ancestor of HEAD):

```diff
commit ccc3333 fix: classify config edit errors in one place
--- a/src/main.rs
+++ b/src/main.rs
@@ -378,9 +378,14 @@
-            CmdError::ConfigEdit(e) if e.is_bad_file() => Kind::BadConfigFile,
-            CmdError::ConfigEdit(_) => Kind::BadConfigValue,
+            CmdError::ConfigEdit(e) => Kind::from(e),
+impl From<&ConfigEditError> for Kind {
+    fn from(error: &ConfigEditError) -> Self {
+        match error {
+            E::NoConfigFile => Self::NoConfigFile,
+            E::WrongType { .. } => Self::BadConfigValue,
+            E::Read { .. } | E::NotToml { .. } => Self::BadConfigFile,
+            E::Write { .. } => Self::RuntimeError,
+        }

commit ddd4444 test: check each config edit error's kind in one table
--- a/src/tests.rs
+++ b/src/tests.rs
@@ -500,3 +500,12 @@
+    for (error, kind) in [
+        (E::NoConfigFile, Kind::NoConfigFile),
+        (E::Write { path: dir.join("c.toml"), error: io_error() }, Kind::RuntimeError),
+    ] {
+        assert_eq!(Kind::from(&error), kind, "{error:?}");
+    }
```
