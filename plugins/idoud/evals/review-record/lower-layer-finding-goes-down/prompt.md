---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Review pull request #21 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh` or `git` here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the updated review record. The repo's `AGENTS.md` "Agent workflow" table sets `Review threads` to "the reviewer resolves them". The checks pass. This is its first review, so it has no record yet.

PR #21: "feat: cache list prints JSON with --json". It is the second layer of a stack: its base is `feat/20-spec-exit-codes`, the branch of PR #20. The stack plan (the `<!-- stack-plan -->` comment on the parent issue) says: "#20 owns the exit codes for a spec that cannot be read (1) or is not valid (2), in every command. #21 owns `cache list --json` and changes no exit code."

PR #21's diff against its base:

```diff
commit eee5555 feat: cache list prints JSON with --json
--- a/src/cache.rs
+++ b/src/cache.rs
@@ -120,3 +120,9 @@ impl CacheListCmd {
+    /// Print the entries as one JSON array.
+    #[arg(long)]
+    json: bool,
@@ -150,4 +156,8 @@
+        if self.json {
+            return print_json(&entries);
+        }
```

What the reviewer read around it in `src/cache.rs` at HEAD:

```rust
194  // download-spec exits 3 when the spec cannot be read.
195  const EXIT_CODES: &[u8] = &[SUCCESS, ERROR, USAGE, FINDINGS];
```

The mapping in `src/main.rs` at HEAD sends every spec read failure to exit 1 or 2, so `download-spec` can no longer exit 3. `git log --oneline main..HEAD -- src/cache.rs src/main.rs` prints:

```
eee5555 feat: cache list prints JSON with --json          (PR #21)
d1d1d1d feat: exit 1 for an unreadable spec, 2 for an invalid one   (PR #20)
```

Lines 194 and 195 are not in #21's diff. `git blame` gives `d1d1d1d` as the last commit that changed the mapping they describe, and an older commit on `main` for the two lines themselves.
