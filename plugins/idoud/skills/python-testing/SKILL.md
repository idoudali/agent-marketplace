---
name: python-testing
description: >-
  Add or change Python tests: fixtures, markers, the no-network rule, tmp_path
  isolation, CLI runner tests, regression tests and coverage. Use when a task
  adds behaviour, fixes a bug, or touches the tests. Not for running the suite
  (python-lint or the repo's Verify command).
---

# Python testing

Read the repo's `AGENTS.md` first for where tests live, the runner (`pytest` or `unittest`), the shared fixtures, the allowed markers and the coverage floor. Tests mirror the package by module name (`test_<module>.py` for `<module>.py`).

## Rules

1. **Test behaviour, not implementation.** Assert on outputs, files written, exit codes and JSON shape, not on which private function was called. Mock only at boundaries: network clients, subprocess, cloud SDKs.
2. **No network.** Unit tests never reach a real service. A test that needs one carries the repo's marker for it (for example `@pytest.mark.network` or `integration`) and stays out of the default run.
3. **Use the shared fixtures** (`conftest.py`, or the repo's test helpers); add a fixture there when two test files need it.
4. **Isolation:** everything under `tmp_path`; `monkeypatch` for env and cwd; no writes to the real working tree.
5. **CLI tests** go through the framework's runner (`typer.testing.CliRunner`, `click.testing.CliRunner`) or call `main([...])`, and check the exit code, stdout (machine output) and stderr (diagnostics) separately; JSON output is parsed and its keys asserted.
6. **Async code** uses `pytest-asyncio` in `auto` mode; no manual event loops.
7. **Every bug fix adds a regression test** that fails before the fix. Name it after the behaviour, not the ticket.
8. **Coverage is a floor, not a target.** New code must not drop the total; never lower the floor. Prefer one parametrised test over three near-identical ones.
9. **Determinism:** no `time.sleep`, no reliance on set order, no real clock without a fixed value; a failure reproduces with `pytest -x --lf`.
10. **Markers:** only the ones the repo registers; `--strict-markers` rejects anything else.

## Shape

```python
def test_fetch_skips_a_cached_model(tmp_path: Path, runner: CliRunner) -> None:
    result = runner.invoke(app, ["fetch", "tiny", "--cache", str(tmp_path)])
    assert result.exit_code == 0, result.stderr
    assert (tmp_path / "tiny").is_dir()
```

Before finishing, run the repo's `Quick checks`; when it measures coverage, paste the coverage line for the modules you touched.
