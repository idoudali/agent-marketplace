---
name: rust-style
description: Write Rust that already matches the repo's standard (rustfmt, clippy lints, documented public API). Use when writing or reviewing Rust, naming items, structuring modules, or when the user mentions style.
---

# Rust style

1. Read the repo's `AGENTS.md` "Agent workflow" table if it has one (key `Quick checks` names the fast check; the marketplace's `shared/agent-workflow.md` is the contract). Then read the coding standard in `AGENTS.md` (if any), then `[workspace.lints]` in `Cargo.toml` and `rustfmt.toml`. Together they are the standard.
2. Write code that already matches it. Beyond what those say:
   - Logic in the library crate, thin `main` in the CLI crate.
   - Prefer borrowing (`&str`, `&[T]`) in parameters; take ownership only when stored.
   - Name items by what they are or do (and by the repo's naming rule, if AGENTS.md has one): a verb for a function that does work, a `bool` that says what it means, an alias when two types share a word, and no one-letter or reused names.
3. After edits, use the `rust-lint` skill (it reads `AGENTS.md` "Agent workflow", keys `Quick checks` and `Verify`, or discovers the commands).
4. If a requested style conflicts with clippy or rustfmt, keep the tools and tell the user.
