#!/usr/bin/env python3
"""May this PR be squashed? Reads its review record comment(s) and stops
on any row still `open` or `waiting on owner`.

Standard library only; reads over REST through `gh api`:

    squash_ready.py --repo owner/repo --pr 12

Exit codes: 0 ready, 1 the `gh` call failed or timed out, 2 bad usage, 3 a
row is open or waiting on the owner (each is printed), 4 no record, or one
that cannot be read.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

READY, CALL_FAILED, NOT_SETTLED, UNREADABLE = 0, 1, 3, 4
MARK = "<!-- review-record -->"
BLOCKING = re.compile(r"(open|waiting on owner)\b")
SETTLED = re.compile(r"(fixed|verified|declined|deferred|superseded|inherited"
                     r"|moved|answered)\b")


class Unreadable(Exception):
    pass


def run(cmd: list[str]) -> str:
    """The only place `gh` is called; tests replace it."""
    return subprocess.run(cmd, check=True, capture_output=True,
                          text=True, timeout=30).stdout


def records(repo: str, pr: int) -> list[str]:
    """The bodies of the PR's review record comments."""
    found, page, comments = [], 0, [None] * 100
    # Page by hand: `gh api --paginate` can stop after the first page.
    while len(comments) == 100:
        page += 1
        comments = json.loads(run(
            ["gh", "api",
             f"repos/{repo}/issues/{pr}/comments?per_page=100&page={page}"]))
        found += [c["body"] for c in comments if c["body"].startswith(MARK)]
    return found


def rows(record: str) -> list[tuple[str, str]]:
    """(ID, status) of each row of the record's table.

    Raises:
        Unreadable: no table, or a row that would have to be guessed at.
    """
    lines = [line.strip() for line in record.splitlines()]
    header = [n for n, line in enumerate(lines)
              if re.match(r"\|\s*ID\s*\|.*\|\s*Status\s*\|$", line)]
    if not header:
        raise Unreadable("it has no findings table")
    below = lines[header[0] + 1:]
    if not (below and re.fullmatch(r"\|(\s*:?-+:?\s*\|)+", below[0])):
        raise Unreadable("its table has no delimiter line")
    found = []
    for line in below[1:]:
        if not line.startswith("|"):
            if "|" in line and re.search(r"\bR\d+\b", line):
                raise Unreadable(f"cannot read the row `{line}`")
            continue
        # `\|` is a pipe inside a cell; any other pipe ends one.
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line)]
        if (len(cells) != 8 or cells[0] or cells[-1]
                or not re.fullmatch(r"R\d+", cells[1])
                or not (BLOCKING.match(cells[6]) or SETTLED.match(cells[6]))):
            raise Unreadable(f"cannot read the row `{line}`")
        found.append((cells[1], cells[6]))
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", required=True, help="owner/repo")
    ap.add_argument("--pr", type=int, required=True)
    args = ap.parse_args(argv)
    try:
        bodies = records(args.repo, args.pr)
        if not bodies:
            raise Unreadable("there is no review record")
        blocked = [f"{i}: {status}" for body in bodies
                   for i, status in rows(body) if BLOCKING.match(status)]
    except subprocess.CalledProcessError as e:
        print(f"`{' '.join(e.cmd)}` failed: {(e.stderr or '').strip()}",
              file=sys.stderr)
        return CALL_FAILED
    except subprocess.TimeoutExpired as e:
        print(f"`{' '.join(e.cmd)}` timed out after {e.timeout} s",
              file=sys.stderr)
        return CALL_FAILED
    except Unreadable as e:
        print(f"PR #{args.pr}: do not squash, {e}.", file=sys.stderr)
        return UNREADABLE
    if blocked:
        print(f"PR #{args.pr}: do not squash, these rows are not settled:",
              *blocked, sep="\n")
        return NOT_SETTLED
    print(f"PR #{args.pr}: the review record allows a squash.")
    return READY


if __name__ == "__main__":
    sys.exit(main())
