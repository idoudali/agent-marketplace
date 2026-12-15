---
name: python-practices
description: >-
  Write Python the house way: strict typing, small typed modules, pydantic
  models at boundaries, explicit error handling, uv-only dependencies, no
  insecure patterns. Use whenever creating or changing Python code, adding a
  dependency, or designing a module or CLI command. Not for formatting
  (python-style) or for running checks (python-lint).
---

# Python practices

Ruff and mypy in `pyproject.toml` are the standard; this skill covers what they cannot check. Read the repo's `AGENTS.md` first: its package layout, its CLI framework and any rule it states win over the defaults here.

## Typing

- Every public function, method and module-level constant is annotated; `mypy --strict` (or the repo's mypy setting) passes with no new `type: ignore`.
- Built-in generics (`list[str]`, `dict[str, int]`, `X | None`), never `typing.List` or `Optional`.
- Data that crosses a boundary (YAML, JSON, CLI args, subprocess output, env, HTTP) is parsed into a `pydantic.BaseModel` once, at the boundary; internal code passes models, not dicts. A stdlib-only repo uses a frozen `dataclass` instead.
- Closed sets are `StrEnum`s; dispatch is `match` with `case _: assert_never(value)`.
- `Protocol` for provider and store interfaces; no abstract base class with one implementation.

## Structure

- Modules under about 300 lines, functions under about 40; one responsibility per module.
- Imports at the top; absolute imports only. No import inside a function except a documented lazy import of a heavy optional dependency, so `--help` stays fast.
- No module-level side effects beyond constants and the CLI app object.
- Paths are `pathlib.Path`; time is timezone-aware `datetime`.

## Errors and I/O

- Catch specific exceptions at I/O, subprocess, network and parse boundaries; let everything else propagate.
- A CLI command prints a one-line reason to stderr and exits non-zero through its framework (`typer.Exit(code=1)`, `click.exceptions.Exit`, or `SystemExit` in `main`); library code never calls `sys.exit`.
- Subprocesses: `subprocess.run([...], check=True, text=True, capture_output=True)` with a list argv, never `shell=True`.
- No `print` outside the CLI layer; libraries use `logging.getLogger(__name__)`.
- No secrets in logs or exceptions: never echo tokens, keys or credential files.

## Dependencies

- `uv add <pkg>` or `uv add --dev <pkg>`; never `pip install`, never edit `uv.lock` by hand, never add to `requirements*.txt` in a uv repo.
- Prefer the standard library; add a dependency only when the issue names it or a reviewer agrees. A repo whose `AGENTS.md` says standard library only takes none.

## Security

- Ruff `S` rules stay enabled; do not silence an `S` finding without a comment explaining the trust boundary.
- `tarfile.extractall(..., filter="data")`, `yaml.safe_load`, `tomllib`; never `pickle`, `eval` or `exec` on input.
- Downloaded files are hashed (sha256) and compared before use when a digest is known.

## Before you finish

Run `idoud:python-lint` (or the repo's `Verify` command), then `idoud:succinct-code` on your diff. If a rule here conflicts with Ruff or mypy output, the tools win; say so in the PR.
