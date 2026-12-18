---
name: rust-lint
description: Run rustfmt, clippy, cargo-deny, the tests and, where the repo has one, the coverage gate the project way. Use after Rust edits, before a commit or PR, or when the user mentions lint, format, clippy, deny, or failing checks. idoud:rust-style calls it as its last step.
---

# Rust lint and checks

## Settings

Read the repo's `AGENTS.md` "Agent workflow" table first (the marketplace's `shared/agent-workflow.md` is the contract). These keys name the commands:

- `AGENTS.md` "Agent workflow", key `Quick checks`: run it after a small change and before handing back.
- `AGENTS.md` "Agent workflow", key `Verify`: run it before a commit or PR, as its value says, including any condition it states (for example a fuller command when the change touches packaging or the minimum toolchain version).
- `AGENTS.md` "Agent workflow", key `Coverage`: the coverage the checks must reach, if any, and the command that measures it when `Verify` does not.

A key the table leaves out:

- no `Quick checks`: discover the repo's documented test command (below);
- no `Verify`: use `Quick checks`, as set or discovered;
- no `Coverage`: there is no coverage gate.

Discovery, also used when the repo has no `Agent workflow` section: `mise tasks` if there is a `mise.toml`, else the commands in `AGENTS.md` or `CONTRIBUTING.md`, else `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings` and `cargo test`. Use the repo's own tasks where they exist, so the pinned tool versions are used.

Format first, in write mode (the repo's format task, else `cargo fmt`), then run the checks.

Run from the repo root.

## Rules

- A non-zero exit means the task is not finished. Fix the code; do not remove the check.
- To start several mise tasks in one call, put `:::` between their names (`fmt-check ::: lint ::: test`): mise passes every other word after a task name to that task as an argument, so two task names with only a space between them run just the first. When a `Quick checks` or `Verify` value chains mise tasks that way, run them with `:::` and tell the user the value needs the same fix.
- Do not install tools with `cargo install`; they come from the repo's tool pins (for example `mise.toml`).
- Do not add `#[allow(...)]` without a comment saying why, on the smallest item possible.
- Where the repo has a coverage gate (key `Coverage`) and it drops, add tests for the uncovered lines (the coverage report shows them). When `Coverage` sets a target but neither `Verify` nor the `Coverage` value names a command that measures it, say so; do not report the gate as passed.

## Output

Report which commands ran and whether each passed. Quote the first failing lint name (for example `clippy::needless_pass_by_value`) when asking the user about a waiver.
