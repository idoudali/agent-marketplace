#!/usr/bin/env python3
"""Run the repository's tests: every `test_*.py`, or those under some paths.

    python3 scripts/run_tests.py [file or folder ...]

git lists the files, so a new one runs with no config change. Each file gets
its own process, since files in different folders share module names, and the
files run side by side. A file that runs no test fails, also when it skips
them all: before Python 3.12, `unittest` alone passes when it finds none, as in
a file whose name it cannot import.
"""
import argparse
import concurrent.futures
import fnmatch
import os
import pathlib
import re
import subprocess
import sys
import time
from typing import NamedTuple, Optional

REPO = pathlib.Path(__file__).resolve().parent.parent


class Result(NamedTuple):
    file: str
    passed: bool
    tests: int
    skipped: int
    seconds: float
    output: str


def test_files(path: str, root: pathlib.Path = REPO) -> list[str]:
    """The `test_*.py` at or under `path`, tracked or new, relative to `root`.

    Files git ignores are left out, and so is a worktree inside this one."""
    # Under `git commit`, GIT_INDEX_FILE names another list of files.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others",
         "--exclude-standard", "--", str(pathlib.Path(path).resolve())],
        cwd=root, env=env, stdout=subprocess.PIPE, text=True, check=True)
    return sorted({
        name for name in listed.stdout.split("\0")
        if fnmatch.fnmatch(pathlib.PurePath(name).name, "test_*.py")
        and (root / name).is_file()})


def run_file(file: str, root: pathlib.Path = REPO) -> Result:
    folder, name = os.path.split(file)
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", folder or ".", "-p", name],
        cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace")
    ran = re.findall(r"^Ran (\d+) tests? in", done.stdout, re.M)
    skipped = re.findall(r"^OK \(.*\bskipped=(\d+)", done.stdout, re.M)
    tests = int(ran[-1]) if ran else 0
    skips = int(skipped[-1]) if skipped else 0
    return Result(file, done.returncode == 0 and tests > skips, tests, skips,
                  time.monotonic() - start, done.stdout)


def report(result: Result) -> None:
    if not result.passed:
        print(result.output)
    skipped = f", {result.skipped} skipped" if result.skipped else ""
    print(f"{'ok' if result.passed else 'FAILED':6} {result.file}: "
          f"{result.tests} tests{skipped}, {result.seconds:.1f}s", flush=True)


def main(argv: Optional[list[str]] = None, root: pathlib.Path = REPO) -> int:
    parser = argparse.ArgumentParser(
        description="Run every test_*.py, or those at or under the paths.")
    parser.add_argument("paths", nargs="*", metavar="file or folder")
    files: set[str] = set()
    for path in parser.parse_args(argv).paths or [str(root)]:
        found = test_files(path, root)
        if not found:
            print(f"no test_*.py in {path}", file=sys.stderr)
            return 1
        files.update(found)
    results = []
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        runs = [pool.submit(run_file, file, root) for file in sorted(files)]
        for run in concurrent.futures.as_completed(runs):
            results.append(run.result())
            report(results[-1])
    failed = sorted(r.file for r in results if not r.passed)
    print(f"{sum(r.tests for r in results)} tests in {len(results)} files, "
          f"{len(failed)} failed", *failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
