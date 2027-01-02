"""Factory records: facts about the agents' work that GitHub does not hold, as
the thread that made a PR. Each event is one JSON file in a private repo,
written once. `skills/implement-issue/record_event.py` describes the command."""
from __future__ import annotations

import datetime
import json
import os
import random
import re
import secrets
import subprocess
import tempfile
import time
from typing import Any

from idoud import git, github

SCHEMA = 1
TRIES = 8
LIMIT, CALL_LIMIT = 90, 30  # seconds: for all tries, for one network command
NAME = r"(?!\.\.?(?:/|$))[\w.-]+"  # never `.` or `..`, since it is in a path
# What git prints when no later try can help.
NO_ACCESS = re.compile(r"error: 40[13]|Authentication failed|not found"
                       r"|could not read Username|Permission denied")
# The pattern of each field. None takes free text: a record holds links,
# numbers and codes, never a title or a prompt.
FIELDS = {
    "repo": re.compile(rf"{NAME}/{NAME}"),
    "pr": re.compile(r"[1-9]\d*"),
    "issue": re.compile(r"[1-9]\d*"),
    "agent": re.compile(r"[\w.@-]+"),
    "thread": re.compile(r"https://claude\.ai/code/session_\w+"),
}
NUMBERS = ("pr", "issue")
# The fields each kind must have; the others of FIELDS are optional.
KINDS = {"pr-opened": ("repo", "pr", "agent")}


class BadEvent(Exception):
    """The event does not fit the schema."""


class NotWritten(Exception):
    """The event is not known to be in the record repo."""


class _NoAnswer(Exception):
    """A network command that timed out or broke off: a later try can help."""


def check(event: dict[str, Any]) -> None:
    """Raise `BadEvent` unless the event fits the schema."""
    fields = {k: v for k, v in event.items() if k != "kind"}
    if event.get("kind") not in KINDS:
        raise BadEvent(f"unknown kind {event.get('kind')!r}")
    missing = [f for f in KINDS[event["kind"]] if f not in fields]
    if missing:
        raise BadEvent(f"{event['kind']} needs {', '.join(missing)}")
    for name, value in fields.items():
        if (name not in FIELDS
                or type(value) is not (int if name in NUMBERS else str)
                or not FIELDS[name].fullmatch(str(value))):
            raise BadEvent(f"{name} cannot be {value!r}")


def current_thread() -> str | None:
    """The link to this cloud session's thread, None outside one."""
    found = re.fullmatch(r"(?:cse|session)_(\w+)",
                         os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID", ""))
    return f"https://claude.ai/code/session_{found[1]}" if found else None


def write(record_repo: str, event: dict[str, Any]) -> str:
    """Add the event to the record repo (`owner/name`); return its path.

    Raises:
        BadEvent: it does not fit the schema.
        NotWritten: the repo is not private, or refused every try.
        github.ApiError, git.GitError: there is no access to the repo.
    """
    check(event)
    if not FIELDS["repo"].fullmatch(record_repo):
        raise NotWritten(f"{record_repo!r} is not `owner/name`")
    if github.get(f"repos/{record_repo}")["private"] is not True:
        raise NotWritten(f"{record_repo} is not private, and a record holds "
                         "thread links")
    now = datetime.datetime.now(datetime.timezone.utc)
    path = (f"events/{event['repo']}/{now:%Y-%m}/{now:%Y%m%dT%H%M%SZ}-"
            f"{event['kind']}-{secrets.token_hex(4)}.json")
    text = json.dumps({"schema": SCHEMA, "at": f"{now:%Y-%m-%dT%H:%M:%SZ}",
                       **event}, indent=2) + "\n"
    with tempfile.TemporaryDirectory() as folder:
        _Push(folder, f"https://github.com/{record_repo}.git", path,
              text).run()
    return path


class _Push:
    """One file on its way to the record repo's default branch.

    A push is refused when another writer was first; then the file goes on top
    of theirs. Files never clash, since each has its own name. A push with no
    clear answer can have landed, so each try first looks for the file."""

    def __init__(self, folder: str, url: str, path: str, text: str):
        self.folder, self.url, self.path = folder, url, path
        self.deadline = time.monotonic() + LIMIT
        self.branch = ""
        self.unsure = False  # whether the last push got no clear answer
        git.run(folder, "init", "-q")
        # The machine's own identity can be missing, or someone else's.
        git.run(folder, "config", "user.name", "factory-records")
        git.run(folder, "config", "user.email", "factory-records@localhost")
        file = os.path.join(folder, "event.json")
        with open(file, "w", encoding="utf-8") as out:
            out.write(text)
        self.blob = self.local("hash-object", "-w", file)

    def local(self, *args: str) -> str:
        return git.run(self.folder, *args).stdout.strip()

    def remote(self, *args: str, check: bool = True,
               least: float = 1) -> subprocess.CompletedProcess[str]:
        """A network command, for the time that is left but `least` seconds."""
        left = max(least, min(CALL_LIMIT, self.deadline - time.monotonic()))
        try:
            return git.run(self.folder, *args, check=check, timeout=left)
        except git.GitError as error:
            if NO_ACCESS.search(str(error)):
                raise
            raise _NoAnswer(str(error)) from error

    def landed(self, least: float = 1) -> bool:
        """Whether the file is on the remote branch, which is fetched now."""
        self.remote("fetch", "-q", "--depth=1", "--no-tags", self.url,
                    self.branch, least=least)
        return bool(self.local("ls-tree", "FETCH_HEAD", self.path))

    def try_once(self) -> str:
        """Why the server refused the push, empty when the file is there."""
        if not self.branch:
            heads = self.remote("ls-remote", "--symref", self.url, "HEAD")
            found = re.search(r"^ref: (\S+)\tHEAD$", heads.stdout, re.M)
            if not found:
                raise NotWritten("the record repo has no commit yet")
            self.branch = found[1]
        if self.landed():
            return ""
        self.local("read-tree", "FETCH_HEAD")
        self.local("update-index", "--add", "--cacheinfo",
                   f"100644,{self.blob},{self.path}")
        commit = self.local("commit-tree", self.local("write-tree"), "-p",
                            "FETCH_HEAD", "-m", f"record: {self.path}")
        self.unsure = True
        done = self.remote("push", "--porcelain", self.url,
                           f"{commit}:{self.branch}", check=False)
        refused = re.search(r"^!.*", done.stdout, re.M)
        no_access = NO_ACCESS.search(done.stderr)
        self.unsure = bool(done.returncode and not refused and not no_access)
        if not done.returncode:
            return ""
        # A `!` line is the server's answer about the branch.
        if refused:
            return refused[0]
        if no_access:
            raise git.GitError(done.stderr.strip(), f"git push {self.url}")
        raise _NoAnswer(done.stderr.strip())

    def run(self) -> None:
        """Try until the file is there, `TRIES` times or to the deadline."""
        why, tries = "", 0
        while tries < TRIES and time.monotonic() <= self.deadline:
            if tries:  # writers that clashed must not all come back at once
                time.sleep(random.uniform(0, min(2 ** tries, 10)))
            tries += 1
            try:
                why = self.try_once()
            except _NoAnswer as error:
                why = str(error)
            except git.GitError as error:
                if not self.unsure:
                    raise
                why = str(error)
                break
            else:
                if not why:
                    return
        if self.unsure:
            try:
                if self.landed(least=10):
                    return
            except (_NoAnswer, git.GitError) as error:
                why = str(error)
            raise NotWritten(f"{self.path} may have been written: a push got "
                             f"no answer, after {tries} tries: {why}")
        raise NotWritten(f"not written after {tries} tries: {why}")
