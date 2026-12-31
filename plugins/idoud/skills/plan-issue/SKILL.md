---
name: plan-issue
description: Use when an issue or epic has to be planned, staged, split or broken up into pull requests or sub-issues before any code is written, in a repo whose AGENTS.md has an "Agent workflow" section, including the plan step of idoud:implement-issue and idoud:implement-stack, and a review that asks to split a PR.
---

# Plan an issue into PRs

The order is fixed: acceptance test first, then one or two design options, and the owner picks. Every issue then gets a written plan that stages the work into PRs, however small the issue looks: no code is written before the owner accepts the plan (the one exception: an ask that already accepts it, `idoud:implement-issue` "Pick").

Repo values come from `AGENTS.md` "Agent workflow"; a key it leaves out takes the default `idoud:implement-issue` "Settings" lists. If AGENTS.md has no `Agent workflow` section, the shared house rules say this workflow does not apply to the repo: say so, and ask the user whether to go on with the defaults anyway. Go on only on a yes; in a session nobody is watching, stop there.

## Every issue records its plan or its open questions

No issue is filed without one of these in its body: a sub-issue of a plan, a ticket from `idoud:to-tickets`, a follow-up issue from a review or from `idoud:address-pr-comments`, or any other issue an agent opens. Write it before `gh issue create`, in the field the repo's issue form has for it, or as its own section after the form's fields:

- **`## Implementation plan`**, once the work is understood: the kind (refactor or change), what it adds or changes (types, functions, commands, keys), the files, the acceptance test (for a refactor, "the base's tests pass with no change to what they assert"), the commits in order, what it relies on from the issues that block it, and what it leaves to later issues. An implementer starts from it without planning again. It is step 3's plan without its `## Plan for` heading: the acceptance test, the table and the `### PR <n>` sections. A sub-issue's plan is its row and that row's `### PR <n>` section of the accepted plan.
- **`## Open questions`**, while the plan cannot be written yet: each question numbered, answerable on its own, with the options, their trade-off, your recommended answer and who decides (the owner, unless the repo's `AGENTS.md` names someone else), followed by what is already known (the problem, the acceptance items so far). "TBD" or "needs design" is not a question.

What is left of an epic is always a sub-issue, and so is a step that only the owner can do: a line in the body is not enough, since an epic whose sub-issues are all closed looks done.

A spec issue from `idoud:to-spec` carries `## Open questions` only, since a spec holds no plan; once every question is settled, it says `None`. An issue may hold both, when a question changes no step of the plan. An issue with an unanswered question that changes the plan is not ready: `idoud:implement-issue` "Pick" skips it. Once the owner answers, edit the issue: write each answer under its question, and write or update the `## Implementation plan`. The plan lives on the issue, not only in the session or the parent's `<!-- stack-plan -->` comment, so a later session, or a reviewer, reads it there.

## Steps

When `idoud:implement-stack` runs this skill for several issues, do steps 1, 2, 3 and 5 for each and hand the plans back: the stack skill asks the owner about all of them at once, has step 6 create the sub-issues, and orders the rows itself.

1. Read the code the issue touches, and write down the acceptance test: the issue's first acceptance item (its `Acceptance` list, or whatever its form calls the definition of done), as a test through the same entry point the user runs (the command, endpoint or screen the issue names). An issue with no acceptance list gets one from its problem and the owner's comments; say where it came from.
2. If the issue already fixes the design, or the change is mechanical (the files and the edit are named), go on. Otherwise give the owner one or two options with the trade-off, and wait for the pick.
3. Write the plan in this shape:

   ```markdown
   ## Plan for #<n>: <title>

   Acceptance test: <test name>, in <file>, through <command>

   | PR | Kind | What it does, in one sentence | Files | Lines (code, tests, docs) |
   |---|---|---|---|---|
   | 1 | refactor | Rename `Context::new` to `Context::from_files` | context/mod.rs, 4 callers | ~120 |
   | 2 | change | `config path` prints the config and cache paths | cmd/config/path.rs, cli_tests/config_path.rs | ~350 |
   | 3 | change | `config schema-list` lists every key | cmd/config/schema_list.rs, its tests | ~600 |

   ### PR 1
   Types and functions it adds or changes, its tests, its commits in order.
   ```

   Build the rows so that each one:
   - is one kind (`idoud:implement-issue` "The PR rules", rule 2): every rename, move or type change of code on the base gets a refactor row of its own, before the rows that use it;
   - stands alone: it builds, passes the command in `AGENTS.md` "Agent workflow", key `Verify`, at the coverage in `AGENTS.md` "Agent workflow", key `Coverage` (none by default), and leaves the default branch working if no later row lands; its tests are in the same row. A change row is led by an acceptance test of its own (the issue's acceptance test lands in the row that makes it pass); a refactor row adds no test: the base's tests, passing unchanged, are its check;
   - reaches the entry point: each row wires its behavior to what the user runs (the command, endpoint or screen), even as a stub, so the first change row is the thinnest path from the entry point to the new behavior, and later rows widen it. The one exception: when that path alone would break the size limit, an engine row lands before its wiring row; it marks the new items the toolchain reports as unused, the way the repo's `AGENTS.md` says, so the checks pass, and the wiring row removes the mark;
   - does one thing a reviewer can name in one sentence: one command, one setting or key, one error case;
   - stays under about 70% of `AGENTS.md` "Agent workflow", key `PR size limit` (about 700 lines of the default 1000), leaving room under rule 3, because estimates run low.

   A row that does two things is two rows, unless the second half guards the first: a limit or error check that only the first half makes reachable ships with it, so the coverage in `AGENTS.md` "Agent workflow", key `Coverage`, holds and the default branch is never unguarded.

   A refactor too wide for one PR (a rename or type change with callers across modules or packages) lands as expand–contract, every step a refactor row under the limit: one row adds the new form beside the old and makes the old form call it, so the base's tests cover it with no new test and nothing is dead; the next rows move the callers over in batches (by module or package), and a last row deletes the old form once nothing calls it.

   A task that needs a new decision (one the repo records as binding, or a hard-to-reverse choice: a public format, a dependency, a package boundary, an interface contract) stops at the plan: raise it as the repo's `AGENTS.md` says, or ask the owner when it says nothing; the decision lands before any row that depends on it.
4. Show the owner the plan, with any design question still open, and ask:
   - Is each row the right size, or too coarse or too fine?
   - Are the blockers right: does each row wait only for rows that truly gate it?
   - Should any rows merge or split?

   Change the plan from the answers and ask again, until the owner accepts it. In a session nobody is watching, record the plan and its open questions on the issue (`## Implementation plan`, `## Open questions`) and stop there: file no sub-issue before the owner accepts. If the plan makes another open issue redundant, or replaces an open PR, name it, and leave closing it to the owner.
5. Choose each row's implementer:

   | The row | Implementer |
   |---|---|
   | Its files and changes are named (every refactor row, most small change rows) | `model: "<sub-agent model>"` (`idoud:implement-issue` "Settings") |
   | It spans packages or leaves implementation choices | `model: "opus"` |

6. Record the accepted plan on the issue ("Every issue records its plan or its open questions"): edit its body's `## Implementation plan`, or add one. A plan of one row then goes on to `idoud:implement-issue` "Delegate". A plan of more rows becomes one sub-issue per row before any code, each body carrying its row's `## Implementation plan`: `gh issue create --parent <n>` in the repo that `AGENTS.md` "Agent workflow", key `Tracker`, names, titled as `AGENTS.md` "Agent workflow", key `Sub-issue titles`, says (the parent's title plus a letter by default), and filled in from the parent's issue form with the labels the repo's `AGENTS.md` requires; labelled with `AGENTS.md` "Agent workflow", key `Agent label`, when it is set; and, when `AGENTS.md` "Agent workflow", key `Project`, is set, added to that project with the parent's planning fields (`gh project item-add <number> --owner <owner> --url <issue>`, then the fields it has, such as Iteration, Release, Estimate and Priority), so "Pick" finds it; the parent's Estimate, when the project has one, moves to its sub-issues. Each gets its own acceptance items (for a refactor row: "the base's tests pass with no change to what they assert") and its Estimate when the project has one, and `--blocked-by` each row that gates it. A parent never lists its sub-issues as blockers: the sub-issue link already says it, and a sub-issue inherits its parent's blockers, so it would wait on itself. After creating the links, run `python3 ${CLAUDE_PLUGIN_ROOT}/skills/plan-issue/check_links.py <n> --repo <Tracker repo>` on the parent, fix what it finds, and run it again until it exits 0, before you report. Exit 3 names the links to remove; where a line joins links with `or`, remove the one that is not a real dependency, and ask the owner when all of them are. Any other non-zero exit means nothing was checked. Then run the rows by their blockers, not as one line: rows that build on each other form a chain, and a plan can hold several chains that share no blocker. A chain of more rows is a stack (`idoud:implement-stack`); a row on its own goes through `idoud:implement-issue` "Delegate" on the default branch.

   Then post the plan, with its reasons, as one comment on the parent issue whose first line is `<!-- stack-plan -->`. Per row: its sub-issue, its kind, what it owns, what it relies on from the rows below, what it leaves to the rows above, and why it sits where it does ("refactor below the change row, so the change row adds behavior only"). Each sub-issue holds its own row's plan; this comment keeps the reasons that tie the rows together. Reviewers check each layer against it (`idoud:review-pr` "Stacks"), so a layer is not faulted for work a later row owns, and a decision that moves work between rows edits it (`idoud:address-pr-comments`). Independent chains run side by side, each in its own worktree, and a row starts once every row that gates it has merged or sits below it in its stack.
