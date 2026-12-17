---
name: rust-hint
description: Help the learner get unstuck on their own Rust (a compiler error, a failing prepared test, a design question) with escalating hints instead of code. Use when they say /learner:rust-hint, "I'm stuck", "why does the borrow checker...", or paste a compiler error from their track.
---

# Rust hints (a ladder, not an answer)

Take the task's scope from its GitHub issue (`gh issue view <n> -R <Tracker>`). If there is none, ask the learner for the task's problem and its acceptance check when the hint depends on them.

The code under the globs in `.claude/learner-paths` is the learner's to write (with no such file, the code they ask about is). Help them write it. Never edit those files, with any tool, and never paste the finished code.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first (the marketplace's `shared/agent-workflow.md` is the contract). A key the table leaves out takes the default below; so does a repo without the section.

| Key | Default |
|---|---|
| `Tracker` | issues in this repo |
| `Quick checks` | the repo's documented test command |

`<Tracker>` is the repo of key `Tracker`.

## Find the problem

1. Reproduce it: run the failing command (`cargo build`, `cargo nextest run -E 'test(name)'` or `cargo test <name>`, the repo's `Quick checks`) and read the full error, including `rustc --explain EXXXX` for the error code.
2. Read the task and the prepared test that fails, so the hint points at what the test expects.

## Climb one rung per ask

Give only the next rung. Start at rung 1 unless they say they have already been there.

1. **Name the concept.** "This is a move out of a borrowed value (E0507)." Link the one section that explains it: a Rust Book section (`https://doc.rust-lang.org/book/`), a Rust by Example page (`https://doc.rust-lang.org/rust-by-example/`), a `rustc --explain` entry, or a rustlings folder that drills it. The pages by use case are in [`../rust-review/references.md`](../rust-review/references.md).
2. **Point at the place.** `file:line` and what is true there that the compiler (or the test) does not accept. Ask one question that leads to the fix.
3. **Name the tool.** The method, trait or pattern that solves it (`Option::take`, `impl From<io::Error> for LoadError`, `entry().or_default()`), with its page in the standard library docs, without applying it to their code.
4. **Show the pattern elsewhere.** Up to 5 lines on different names and types that use the same idea. Not their function.
5. **Pair on it.** Walk through the change step by step as instructions they type, checking the result after each step.

After the fix works, say in one line why it works, and suggest the rustlings exercise that drills the same thing.

## Also

- Prepared test looks wrong? Say so and explain why; do not change it on their branch. The agent fixes tests on its own track.
- Design questions ("should this be a trait?"): give two options with the trade-off, and point at the decision recorded in the task's issue or the rule in `AGENTS.md` that already decided it, if any. Prefer the option the current problem needs; the owner's plan is background.
