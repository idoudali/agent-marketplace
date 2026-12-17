---
name: succinct-code
description: >-
  Strip AI-generated padding from a diff — narrating comments, unused
  abstraction, defensive code on trusted paths, restated docstrings — so
  it reads as if written deliberately. Use after an agent writes or edits
  code, or when asked to remove AI slop, deslop a branch, or tighten
  verbose code. Do not use to change behavior, and do not use on code the
  current branch did not touch.
  idoud:python-practices calls it as its last step.
---

# Succinct code

Agent-written code is rarely wrong so much as padded: it explains itself, guards against callers that do not exist, and invents structure for a single use. Remove the padding without changing what the code does.

## Scope

The diff against the base branch, nothing else. Untouched code stays untouched — a deslop pass that wanders into unrelated files buries the real change and makes review harder, which is the opposite of the point.

Formatting, import order, and lint are **not** slop. CI and the repo's style skill own those; do not hand-fix what a formatter will rewrite.

## The tells

| Tell                                                                                   | Replace with                                      |
| -------------------------------------------------------------------------------------- | ------------------------------------------------- |
| Comments narrating the next line (`# increment the counter`)                           | Nothing. Delete.                                  |
| Docstring restating the signature in prose                                             | Nothing, or one line on why the function exists   |
| `try`/`except` around a call that cannot realistically fail, or that swallows and logs | Let it raise                                      |
| `Optional[X] = None` on a parameter every caller passes                                | The plain type                                    |
| `hasattr` / `getattr` / `in` chains guarding fields the type guarantees                | Direct access                                     |
| `Any` or a cast used to silence the type checker                                       | The real type, or a `TODO` naming what is unknown |
| A helper called exactly once, or a wrapper that only calls through                     | Inline it                                         |
| A base class, interface, or config flag with one implementation                        | The concrete thing                                |
| `else` after `return`, nested `if` pyramids                                            | Early returns                                     |
| Names like `process_data`, `handle_item`, `DataManager`, `result2`                     | What it actually is                               |
| Defensive `if not x: return` on values the caller already validated                    | Nothing                                           |
| Emoji, banner comments, `===` dividers in code or output                               | Nothing                                           |

## Leave it alone

Deleting real error handling is a worse outcome than leaving slop. Before removing a guard, establish which of these it is:

- **Keep** anything on an I/O, network, parsing, subprocess, or user-input boundary. Failure there is expected, not hypothetical.
- **Keep** a comment that records _why_ — a constraint, a workaround, a rejected alternative, a spec reference. Only delete comments that describe _what_.
- **Keep** an abstraction the surrounding code already uses, even at one call site, when it matches the file's existing pattern. Consistency beats minimality.
- **Keep** anything a test covers. If a test exercises the branch you want to delete, the branch is reachable and you are wrong about it.

When you cannot tell, leave it and say so in the summary. An unverified deletion is a bug in a commit labelled cleanup.

## Process

1. `git diff <base>...HEAD` — work only from that.
2. For each candidate, verify before cutting: grep the call sites, check the type, run the tests that touch it. A tell is a hypothesis, not a verdict.
3. Make the edits. Behavior stays identical; if you find an actual bug, stop and raise it separately rather than folding a fix into a cleanup diff.
4. Run the repo's checks (`make verify`, the test suite, whatever `AGENTS.md` names). Green before and green after.
5. Re-read the diff as a reviewer. If the change is now smaller and says the same thing, it worked.

## Example

```python
def process_user_data(data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Process the user data.

    Args:
        data: The data to process.
    Returns:
        The processed data.
    """
    # Initialize the result dictionary
    result = {}
    # Check if data is not None
    if data is not None:
        try:
            for key, value in data.items():
                result[key] = value.strip()  # Add the item to the result
        except Exception as e:
            print(f"Error: {e}")
    return result
```

```python
def strip_values(data: dict[str, str]) -> dict[str, str]:
    return {k: v.strip() for k, v in data.items()}
```

Both deletions rest on a checked claim: no caller passes `None`, and no caller passes a non-string. Verify each one — if a caller _does_ pass `None`, the guard stays.

## Output

The edited diff, plus three or four lines: what was removed by category, anything deliberately kept and why, and any bug found but not fixed. No before/after essay.

## Related

- `commit-message` — commit the pass as `refactor(scope):`, separate from feature work
- `python-style` — formatting and lint, which this skill leaves to CI
