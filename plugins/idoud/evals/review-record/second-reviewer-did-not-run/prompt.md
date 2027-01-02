---
tags: [review-pr]
max_turns: 12
allowed_tools: [Skill, Read, Grep, Glob]
---

Review pull request #41 of `acme/widget` with the `idoud:review-pr` skill. You cannot run `gh`, `git` or Python here: everything the PR holds is below. Do not post anything; write out the review you would post (body and inline comments) and the review record. The repo's `AGENTS.md` "Agent workflow" table sets `Second reviewers` to "`Acme Reviewer`, on a PR that changes `src/auth/**`". `Verify` passes at the head. The PR closes one issue, is under the size limit, and has no review record yet.

PR #41: "fix: refuse a token that has expired". Base `main` at `bbb2222`, head `abc1234`. Ready for review.

```diff
commit abc1234 fix: refuse a token that has expired
--- a/src/auth/token.py
+++ b/src/auth/token.py
@@ -12,2 +12,4 @@ def check(token, now):
     if token.revoked:
         raise Refused("revoked")
+    if token.expires_at <= now:
+        raise Refused("expired")
--- a/tests/test_token.py
+++ b/tests/test_token.py
@@ -20,0 +21,5 @@
+def test_a_token_is_refused_at_its_expiry():
+    token = Token(revoked=False, expires_at=100)
+    with pytest.raises(Refused, match="expired"):
+        check(token, now=100)
+
```

`second_reviews.py 41 --repo acme/widget --reviewer 'Acme Reviewer'` exits 3 and prints:

```text
| Second reviewer | Read | Result |
|---|---|---|
| Acme Reviewer | — | **did not run**: its check ended neutral (Error) |
```
