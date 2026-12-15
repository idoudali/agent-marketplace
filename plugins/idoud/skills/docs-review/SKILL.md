---
name: docs-review
description: >-
  Review documentation and markdown changes for accuracy, broken
  internal links, and contradictions with AGENTS.md. Use on
  markdown-only PRs or when docs change. Do not run a full security
  or architecture review.
model: haiku
---

# Docs review

- Flag instructions that do not match commands in `Makefile` / CI
- Flag broken in-repo links
- Flag secrets or tokens accidentally added to docs
- Do not rewrite the author's voice
- Cap comments at five; prefer a single summary if the change is a typo batch
