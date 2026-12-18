---
name: python-lint
description: Run Ruff, the formatter, mypy, and pytest the project way. Use after Python edits, before commit or PR, or when the user mentions lint, format, ruff, mypy, or style failures. idoud:python-style and idoud:python-practices call it as their last step.
---

# Python lint and checks

Run from the repo root. Prefer `uv run` so the lockfile versions are used. If the repo has a `Makefile`, `make verify` runs the check-only form in CI order.

```bash
uv run ruff check --fix .
uv run ruff format .
uv run mypy
uv run pytest
```

On a small change, pass the touched paths to Ruff instead of `.`.

If `pytest` reports `ModuleNotFoundError` for the project's own package, the cause is usually a missing `[build-system]` table in `pyproject.toml` (a `src/` layout is not installed without one). Fix the config; do not rewrite the imports.

## Rules

- Non-zero exit means the task is not finished. Fix the code; do not delete the tool.
- Do not `pip install ruff` into the system Python.
- Do not add blanket `# noqa` or `# type: ignore` without explaining why.
- If pre-commit is installed, `uv run pre-commit run --all-files` is an acceptable single entry point.

## Output

Report which commands ran and whether each passed. Quote the first failing rule id (for example `D401`, `E501`) when asking the user about a waiver.
