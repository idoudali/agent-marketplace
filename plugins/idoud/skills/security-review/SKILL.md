---
name: security-review
description: >-
  Security-focused review of auth, crypto, sessions, IAM, payments, and
  secret handling. Use when those paths change, when the PR has a
  security label, or when the user asks for a security review. Do not
  use on docs-only or CSS-only changes.
model: inherit
---

# Security review

## Always check

- New endpoints enforce authentication and authorization
- Queries and commands are parameterized; no string-built SQL or shell
- Secrets come from the environment or a secret manager, never the repo
- Logs omit tokens, passwords, and PII
- Session/cookie flags and CSRF on cookie-based auth
- Multi-tenant data stays scoped to the caller

## Process

1. List changed files under auth, crypto, iam, billing, and any new HTTP/RPC routes.
2. Trace one request from handler to data store for each new route.
3. Report only exploitable or clearly dangerous issues as Important.
4. Skip theoretical hardening that is out of scope for the diff.

## Output

Important findings first, each with `file:line`, impact, and a concrete fix. No nit pile-on.
