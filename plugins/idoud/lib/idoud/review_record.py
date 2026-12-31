"""The review record: the comment on a PR that keeps its findings."""
from __future__ import annotations

import re

from idoud import github

MARK = "<!-- review-record -->"
BLOCKING = re.compile(r"(open|waiting on owner)\b")
SETTLED = re.compile(r"(fixed|verified|declined|deferred|superseded|inherited"
                     r"|moved|answered)\b")


class Unreadable(Exception):
    pass


def records(repo: str, pr: int) -> list[str]:
    """The bodies of the PR's review record comments."""
    comments = github.get_all(f"repos/{repo}/issues/{pr}/comments")
    return [c["body"] for c in comments if c["body"].startswith(MARK)]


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
