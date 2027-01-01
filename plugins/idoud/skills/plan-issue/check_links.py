#!/usr/bin/env python3
"""Find the loops among an issue's sub-issue and "blocked by" links.

An issue waits on each open blocker of its own or of an ancestor, and on each
open sub-issue. A closed issue waits on nothing and passes no blocker down,
though its open ancestors still do. An issue that waits on itself can never be
done.

Exit: 0 no loop, 3 a loop (one line each, with the links to remove), 4 the
links could not be read.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
from typing import Any, Callable, NamedTuple

LOOP, FAILED = 3, 4
PAGE = 100


class ApiError(Exception):
    """A GitHub API call that failed; `status` is the HTTP status, if any."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Link(NamedTuple):
    """A "blocked by" link, as `owner/name#n` on both ends."""

    blocked: str
    blocker: str


def api(path: str) -> Any:
    """GET one REST path with `gh api` and return the decoded JSON."""
    try:
        done = subprocess.run(["gh", "api", path], capture_output=True,
                              text=True, check=False, timeout=30)
        if done.returncode:
            status = re.search(r"\(HTTP (\d+)\)", done.stderr)
            raise ApiError(f"gh api {path}: {done.stderr.strip()}",
                           int(status[1]) if status else None)
        return json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise ApiError(f"gh api {path}: {error}") from error


def key_of(issue: dict) -> str:
    """`owner/name#n`, with the repo the issue itself is in."""
    repo = issue["repository_url"].partition("/repos/")[2]
    return f"{repo}#{issue['number']}"


def path_of(key: str) -> str:
    repo, number = key.split("#")
    return f"repos/{repo}/issues/{number}"


def open_items(call: Callable, path: str) -> list[dict]:
    """The open issues of a list endpoint, from every page."""
    items, page = [], 1
    while True:
        batch = call(f"{path}?per_page={PAGE}&page={page}")
        items += [i for i in batch if i["state"] == "open"]
        if len(batch) < PAGE:
            return items
        page += 1


def find_loops(call: Callable, first: dict) -> list[list[Link]]:
    """The loops reachable from the issue `first`, each as the links that
    break it."""
    known: dict[str, dict] = {}  # key -> the issue object, as read

    def keep(issue):
        known[key_of(issue)] = issue
        return key_of(issue)

    start = keep(first)

    # The issue object's counts and parent URL lag behind the lists, so no
    # call is skipped because of them.
    # key -> parent key, from a sub-issue list or `/parent`
    parents: dict[str, str | None] = {}

    def parent(key):
        if key not in parents:
            try:
                parents[key] = keep(call(f"{path_of(key)}/parent"))
            except ApiError as error:
                if error.status != 404:
                    raise
                parents[key] = None
        return parents[key]

    def lineage(key):
        """The issue and its ancestors, nearest first."""
        chain = [key]
        while (up := parent(chain[-1])) and up not in chain:
            chain.append(up)
        return chain

    @functools.cache
    def blockers(key):
        path = f"{path_of(key)}/dependencies/blocked_by"
        return [keep(i) for i in open_items(call, path)]

    def waits_on(key):
        """What `key` waits on, each with the link that says so, or None for
        a sub-issue."""
        found: dict[str, Link | None] = {}
        for holder in lineage(key):
            if known[holder]["state"] != "open":
                continue
            for blocker in blockers(holder):
                found.setdefault(blocker, Link(holder, blocker))
        for sub in open_items(call, f"{path_of(key)}/sub_issues"):
            child = keep(sub)
            parents[child] = key
            found[child] = None
        return found

    loops: list[list[Link]] = []
    seen, trail = set(), []

    def walk(key):
        seen.add(key)
        trail.append([key, None])
        for target, link in waits_on(key).items():
            trail[-1][1] = link
            keys = [k for k, _ in trail]
            if target in keys:
                on_loop = [v for _, v in trail[keys.index(target):] if v]
                # A link between an issue and its own sub-issue, at any
                # depth, is wrong whatever else is on the loop.
                wrong = [v for v in on_loop
                         if v.blocked in lineage(v.blocker)
                         or v.blocker in lineage(v.blocked)]
                for named in [[v] for v in wrong] or [on_loop]:
                    if set(named) not in map(set, loops):
                        loops.append(named)
            elif target not in seen:
                walk(target)
        trail.pop()

    walk(start)
    return loops


def main(argv: list[str]) -> int:
    """Check one issue's links; see the module docstring for the codes."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("issue", type=int)
    parser.add_argument("--repo", required=True, help="owner/name")
    args = parser.parse_args(argv)
    try:
        first = api(f"repos/{args.repo}/issues/{args.issue}")
        loops = find_loops(api, first)
    except Exception as error:  # an error never reads as "no loop"
        print(f"error: the links could not be checked: {error}",
              file=sys.stderr)
        return FAILED
    for named in loops:
        links = " or ".join(f"{a} blocked by {b}" for a, b in named)
        print(f"loop, remove: {links or 'a sub-issue link'}")
    if loops:
        return LOOP
    print(f"ok: no loop from {key_of(first)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
