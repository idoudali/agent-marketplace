"""A fake GitHub for the script tests: it answers `gh api <path>` from data.

It is outside `plugins/`, so no installed script can import it; a suite adds
this folder to `sys.path`. It stands in for `subprocess.run`, so the suites
run the real code that starts `gh` and reads what it prints.
"""
from __future__ import annotations

import contextlib
import json
import subprocess
from typing import Any, Callable, Iterator
from unittest import mock
from urllib import parse


class FakeGitHub:
    """`replies` maps a path, with its query but without the paging, to what
    GitHub holds there: a list is given out in pages, a function is called for
    its reply at each read, and None is a 404. A path that is not there is a
    404 too, and fails the test at the end, since a script can take a 404 for
    an answer. Commands other than `gh` go to `other`, by default the real
    `subprocess.run`."""

    def __init__(self, replies: dict[str, Any] | None = None,
                 other: Callable[..., Any] | None = None) -> None:
        self.replies = replies or {}
        self.other = other or subprocess.run
        # Part of a path -> the HTTP status the calls holding it fail with.
        self.failing: dict[str, int] = {}
        # The calls whose path holds this run over their limit.
        self.hanging: str | None = None
        self.calls: list[str] = []
        self.unknown: list[str] = []  # the calls for a path not in `replies`
        self.limits: list[float] = []  # of the calls that hung
        self._stale: dict[str, list] = {}

    def lag(self, path: str, *stale: Any) -> None:
        """Give these replies to the first reads of `path`, one each, before
        the one in `replies`, as GitHub does after a change.

        This was seen by hand on an issue: after a link changed, its
        dependency counts and the URL of its parent stayed old while the lists
        were current. It takes a write to see, so the weekly comparison of
        `recorded_replies.py` does not cover it."""
        self._stale[path] = list(stale)

    @contextlib.contextmanager
    def served(self) -> Iterator[None]:
        """Context in which this fake answers every `gh` call."""
        with mock.patch("subprocess.run", self.run):
            try:
                yield
            finally:  # also when the test expects the error of a 404
                if self.unknown:
                    raise AssertionError(
                        f"no reply declared for {self.unknown}")

    def run(self, cmd: list[str], **kwargs: Any) -> Any:
        if cmd[0] != "gh":
            return self.other(cmd, **kwargs)
        if cmd[1] != "api" or len(cmd) != 3:
            raise AssertionError(f"the fake GitHub cannot answer {cmd}")
        path = cmd[2]
        self.calls.append(path)
        if self.hanging is not None and self.hanging in path:
            self.limits.append(kwargs["timeout"])
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        for part, status in self.failing.items():
            if part in path:
                return self._failed(cmd, "boom", status)
        reply = self._reply(path)
        if reply is None:
            return self._failed(cmd, "Not Found", 404)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(reply), "")

    def _failed(self, cmd: list[str], reason: str, status: int) -> Any:
        return subprocess.CompletedProcess(
            cmd, 1, "", f"gh: {reason} (HTTP {status})\n")

    def _reply(self, path: str) -> Any:
        route, _, query = path.partition("?")
        asked = dict(parse.parse_qsl(query))
        size = min(int(asked.pop("per_page", 30)), 100)
        page = int(asked.pop("page", 1))
        key = route + ("?" + parse.urlencode(asked) if asked else "")
        stale = self._stale.get(key)
        if not stale and key not in self.replies:
            self.unknown.append(path)
            return None
        reply = stale.pop(0) if stale else self.replies[key]
        if callable(reply):
            reply = reply()
        if isinstance(reply, list):
            return reply[(page - 1) * size:page * size]
        return reply
