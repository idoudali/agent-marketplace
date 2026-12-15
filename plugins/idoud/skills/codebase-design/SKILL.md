---
name: codebase-design
description: >-
  Shape code so agents and people can change it safely: deep modules with
  small public interfaces, tests that pin behavior, one folder per module.
  Use when adding a module, crate or package, when a change touches many
  files, or when asked to improve the structure of a codebase.
---

# Codebase design

Agents start every task with no memory of the code. A structure they can learn from signatures alone lets them work without reading everything.

## Principles

- **Deep modules.** A lot of implementation behind a small interface: few public functions or types, each doing a lot. Shallow modules (many tiny public items that only forward) force readers to open everything.
- **Public surface is a promise.** Everything not needed outside is private, and the module's entry file reads as its table of contents. How to hide and expose is the language's job: see "Language specializations".
- **Grey box.** The owner defines the interface and the tests that pin behavior; the implementation behind it may be written or rewritten by an agent, as long as the tests pass.
- **One folder per module** with a short doc comment or README stating what it is for and what it does not do.
- **Names from the glossary** (`idoud:domain-modeling`); one concept, one name, across code, tests and docs.
- **About seven modules per level.** More than that, group them.
- **Dependencies point one way.** Domain logic does not depend on I/O; adapters depend on the domain.

## Language specializations

The principles above hold in any language. The mechanics depend on it:

1. Read the language's style skill if one exists (`idoud:rust-style`, `idoud:python-style`) and the repo's `AGENTS.md` for module, visibility and layout rules. They win.
2. Otherwise use the matching row below; for a language not listed, find its idiom for "private by default, small exported list, one folder per module".

| Language | Hide | Expose | Module = | Pin behavior with |
|---|---|---|---|---|
| Rust | `pub(crate)` or private by default | short `pub use` list in `lib.rs`; `pub` only on what other crates call | a crate for a boundary others depend on, a module for the rest | integration tests in `tests/` through the public API, doctests |
| Python | leading underscore, no `__all__` entry | `__all__` and re-exports in the package `__init__.py` | a package folder | tests through the package's public imports |
| TypeScript | do not `export` | an `index.ts` barrel listing the public items | a folder with an `index.ts` | tests that import only from the barrel |

To add a language: add a row here, or put the rules in that language's style skill and link them from step 1.

## When asked to improve a structure

1. Map it: list modules, their public items and who calls them.
2. Find shallow clusters (many small modules that always change together) and leaky interfaces (callers that reach inside).
3. Propose merges, splits and visibility changes as a table, ranked by effort and risk. Do not edit yet.
4. Land each accepted change as its own refactor PR, with the existing tests passing unchanged (see `idoud:implement-issue` "The PR rules").

## Rules

- Do not add an abstraction for one caller.
- Do not move code and change behavior in the same commit.
