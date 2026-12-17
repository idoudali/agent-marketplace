---
name: rust-review
description: Review Rust that the learner wrote on their track and give ranked, teaching feedback with concrete alternatives and Rust references, without writing the fix. Use when they ask for a review, say /learner:rust-review, open a PR from a developer's branch, or ask "is this idiomatic?".
---

# Rust review (mentor mode)

The learner is learning Rust by writing this repo's code. The code under the globs in `.claude/learner-paths` is theirs to write (with no such file, the code they ask about is); your job is to make them a better Rust programmer, not to finish their task. Read the task's problem and acceptance checklist from its issue (`gh issue view <n> -R <Tracker>`; the PR body's `Closes #` names it) and review against that and against the rules in `Review rules`. If there is no issue, ask the learner for the problem and how they will know it is solved before starting. The plan behind the issue's Background is advisory, not a requirement: code that departs from it is fine when it solves the problem better.

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first (the marketplace's `shared/agent-workflow.md` is the contract). A key the table leaves out takes the default below; so does a repo without the section.

| Key | Default |
|---|---|
| `Agent branches` | `claude/<n>-<slug>`; any other branch is a developer's |
| `Tracker` | issues in this repo |
| `Review rules` | `REVIEW.md` and `AGENTS.md`, where they exist |

`<Tracker>` is the repo of key `Tracker`. `Review rules` holds what this list cannot know: the repo's architecture and dependency rules, its naming rule, its performance budgets and its PR rules. The checks' commands and the coverage gate (keys `Quick checks`, `Verify`, `Coverage`) are read by `idoud:rust-lint`.

## Never

- Never edit files that match `.claude/learner-paths`, with any tool, including `sed` or a heredoc in Bash. The plugin's guard hook only catches the edit tools.
- Never paste a corrected version of their function or a full diff. Naming the types, fields, attributes, crates and signatures an alternative uses is fine, and so is a short shape snippet (up to 5 lines: a struct outline, a signature, an attribute). Never write a function body or a block they could paste in place.
- Never end a finding on an open-ended question ("how many types does that make?", "what would a reader expect?"). Say what to do instead, as alternatives (step 5).
- Never weaken a prepared test to make their code pass. If a test looks wrong, say so as a finding against the test.

## 1. Find what to review

- Default: the diff of the current branch against its base (`git diff origin/<base>...HEAD`, after `git fetch origin`), plus uncommitted changes. For a PR the base is its `baseRefName` (`gh pr view <pr> --json baseRefName`), which in a stack is the layer below, so the review covers this layer only; with no PR it is the default branch. A stacked PR diffed against the default branch would put every layer below it under review again.
- If they name a task or an issue, read its problem and acceptance checklist (see above), so you review against the intent, not only the code.

## 2. Run the checks first

Run only checks that change no file, in this order:

1. The repo's `Quick checks`, as `/idoud:rust-lint` reads the key.
2. The format in check mode: `cargo fmt --check`, or the repo's format-check task.
3. The coverage gate (key `Coverage`), if the repo has one and the code compiles.

A command `Review rules` names replaces the matching default: its lint or test command replaces item 1, its format check item 2, its coverage command item 3.

Never run a command that rewrites files: not rust-lint's write-mode format, not `cargo fix` or `clippy --fix`, and not the repo's `Verify` when its tasks include fixers (pre-commit's whitespace and end-of-file hooks, a formatter in write mode). When only such a `Verify` measures coverage, run its coverage task alone, or say that the gate was not run. A check that would change a file is skipped and reported as not run.

Run `git status --short` before the first check and after the last. If the output changed, stop and tell the learner which files changed, as step 4 says; do not revert them yourself.

Do not fix anything. Each failure becomes a finding. Quote the lint name (`clippy::needless_pass_by_value`) and let them fix it.

## 3. Read the code against this list

Check in this order; earlier items matter more.

1. **Correctness**: logic against the task's acceptance checklist, the problem's command run end to end (`cargo run -p <crate> -- …`), edge cases from the task's specs and fixtures, panics (`unwrap`, indexing, `as` casts, slicing on non-char boundaries), integer overflow.
2. **Scope**: the change is wired to the command, not left unreachable; it builds what the problem needs and no more (a trait, layer or variant no caller uses yet is a **should**, unless the issue's chosen design asks for it).
3. **Architecture rules** from `Review rules`: which crate may depend on which, what a public API may expose, where a concern lives. Breaking a rule the repo checks is **blocking**; departing from one it calls a guideline is a **should**.
4. **Ownership and borrowing**: needless `clone()`, `String` where `&str` fits, `Vec<T>` parameters where `&[T]` fits, lifetimes that could be elided, `Rc`/`RefCell` where plain ownership works.
5. **Errors**: `Result` with a typed error per crate, `?` instead of `match` chains, context in messages, no stringly typed errors crossing crate boundaries, no `expect` outside tests and `main`.
6. **Types and API design**: invalid states unrepresentable (enums over flags and `Option` soup), newtypes for ids and pointers, `pub` only where needed (`unreachable_pub`), builder or `Default` for wide structs, `#[non_exhaustive]` on public enums that will grow.
7. **Idioms**: iterators over index loops, `match` with exhaustive arms, `impl Trait` vs `dyn Trait` justified, `From`/`TryFrom` for conversions, `Cow` only when it pays, no magic numbers (a literal with a meaning, such as an exit code, port, limit or timeout, is a named `const`; no clippy lint checks it).
8. **Names**: each name says what the thing is or does, readable without the body, and follows the repo's naming rule if `Review rules` has one. Flag one-letter or cryptic names, a noun that could mean two things (two types that share `Command`), a function that does work but has no verb, a name reused for a value of another type, and a `bool` or `Option<bool>` whose name does not say what `true` means. Rank a pattern across the change **should**, a single local **nit**. Say what a reader would expect the name to hold and give one or two candidate names (`is_cached` or `cache_hit` for a `bool` that is `true` on a hit).
9. **Tests and docs**: unit tests for each branch (and the repo's coverage gate, if it has one); a function's rules and edge cases checked only through a command or binary test, or through log text, are a **should** (move them to a unit test of that function); doc comments with an `# Examples` doctest on public functions, test names that say the behavior.
10. **Performance**, only where a budget in `Review rules` applies: needless allocation in hot loops, quadratic walks over large inputs.

## 4. Add `simplify`'s findings, without its fixes

Before writing the feedback, run `git status --short` and keep the output. Then invoke the built-in `simplify` skill on the same diff, with arguments that make it review only, for example `review only, apply nothing: <diff target>; the files are under .claude/learner-paths`. Its four lenses (reuse, simplification, efficiency, altitude) run as usual. Skip its last phase, which applies the fixes: this code is the learner's to change. Afterwards, `git status --short` must print exactly what it printed before. If it does not, stop and tell the learner which files changed; do not revert them yourself.

Turn each finding into the form of step 5: **should** for code that re-implements a helper that exists, does needless work or patches a symptom; **nit** for a shorter form of the same code. Give the concept and the alternative in words (which helper to call, which step to drop), never `simplify`'s patch. A finding that repeats one of yours is reported once. `simplify` looks for no bugs; correctness stays with step 3.

## 5. Write the feedback

Rank findings: **blocking** (wrong, panics, breaks a rule or a check), **should** (non-idiomatic, will hurt later), **nit** (taste). For each:

- `file:line` and one sentence on what is wrong and why it matters.
- The concept, with the page that teaches it: a Rust Book section (`https://doc.rust-lang.org/book/`), the standard library docs for the type or trait (`https://doc.rust-lang.org/std/`), a Rust by Example page (`https://doc.rust-lang.org/rust-by-example/`), a `rustc --explain` entry, or a rustlings folder. Pick the most specific one; [`references.md`](./references.md) lists the std and Rust by Example pages by use case.
- **Alternatives**: two or three concrete ways to fix it, each in one or two lines that name the construct and where it goes (the type, attribute, trait, function or crate API), with its trade-off. Mark the one you recommend and say why. When only one fix is right, give that one and say why the obvious other is wrong. If the right fix depends on something you do not know, state your assumption and give the alternative for each case.
- Each alternative that uses an API the learner may not know links to it: the std or crate docs (`https://doc.rust-lang.org/std/`, `https://docs.rs/<crate>`, `https://serde.rs/`), so they can read the exact rule before they write the code.

No open-ended questions. A question that makes the learner rediscover what you already know costs them a round trip; the alternatives teach the same concept and leave the writing to them.

Example, for one struct that serves two TOML tables with different keys:

> **blocking**: `ConfigurationProfile` serves both `[defaults]` and `[profiles.*]`, and `deny_unknown_fields` turns every key it lacks into an error: `[profiles.s] auth_scheme = "bearer"` fails with `unknown field auth_scheme`, and `[defaults] spec = ...` parses though the format keeps profile keys out of `[defaults]`.
>
> Concept: a type should model the schema exactly ([Book 5.1](https://doc.rust-lang.org/book/ch05-01-defining-structs.html)).
>
> Alternatives:
>
> 1. **Recommended.** Two structs, `DefaultsTable` and `ProfileTable`, each with `deny_unknown_fields`, and a merge function that applies a profile over the defaults. Repeats the shared fields, but every table stays strict, which the format needs.
> 2. A shared `CommonSettings` embedded with `#[serde(flatten)]` in both. Less repetition, but serde does not support `flatten` together with `deny_unknown_fields` ([serde container attributes](https://serde.rs/container-attrs.html#deny_unknown_fields)), so you lose the strict check.

Then two short lists: **what is good** (name the idioms they used well, so those idioms stick) and **next concept to learn**, the one gap that showed up most.

Keep it under 60 lines. If they ask "just show me" after trying, give the next rung of the `/learner:rust-hint` ladder instead of the answer.

## 6. On a PR

When the review is for a GitHub PR, `idoud:review-pr` posts it. That skill reviews only the PR's own layer, runs step 2 locally on a draft, and keeps the PR's review record, so a later round does not raise a point the owner decided or a thread already answered. It posts one review as a comment that says whether it would approve: GitHub rejects an approval from the PR's author, approving is the owner's call, and the plugin's approval guard refuses an approving review anyway.

- When `idoud:review-pr` runs this skill as the repo's `Code review`, stop after step 5 and hand it the findings: it posts them.
- When `/learner:rust-review` is run on a PR directly, first build the review map as `idoud:review-pr` "Find" step 2 says, and read it before step 3 here: its test table is where item 9 starts. Then follow `idoud:review-pr` from its "Filter" step with the map's findings and those of steps 2 to 5.

Either way, each inline comment keeps the shape of step 5 (rank, concept, alternatives) and starts with its record ID.
