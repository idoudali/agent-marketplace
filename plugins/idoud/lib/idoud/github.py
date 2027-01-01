"""Reads from GitHub. The only place `gh` is started."""
from __future__ import annotations

import json
import re
import subprocess
from typing import Any

TIMEOUT = 30  # seconds
PER_PAGE = 100  # the most GitHub gives


class ApiError(Exception):
    """A GitHub API call that failed. `status` is the HTTP status, None when
    there is none; `timeout` is the limit in seconds, None when the call did
    not hit it."""

    def __init__(self, reason: str, status: int | None = None,
                 command: str = "", timeout: float | None = None):
        super().__init__(f"{command}: {reason}" if command else reason)
        self.reason, self.status = reason, status
        self.command, self.timeout = command, timeout


def read(*args: str, cwd: str | None = None) -> Any:
    """Run `gh <args>`, a command that prints JSON, and return it decoded."""
    cmd = ["gh", *args]
    command = " ".join(cmd)
    try:
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                              check=False, timeout=TIMEOUT)
        if done.returncode:
            status = re.search(r"\(HTTP (\d+)\)", done.stderr)
            raise ApiError(done.stderr.strip(),
                           int(status[1]) if status else None, command)
        return json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise ApiError(str(error), command=command,
                       timeout=getattr(error, "timeout", None)) from error


def get(path: str) -> Any:
    """GET one REST path and return the decoded JSON."""
    return read("api", path)


def get_all(path: str) -> list:
    """The items of a list endpoint, from every page."""
    items: list = []
    page = 1
    query = f"{path}{'&' if '?' in path else '?'}per_page={PER_PAGE}"
    # Page by hand: `gh api --paginate` can stop after the first page.
    while True:
        batch = get(f"{query}&page={page}")
        items += batch
        if len(batch) < PER_PAGE:
            return items
        page += 1
