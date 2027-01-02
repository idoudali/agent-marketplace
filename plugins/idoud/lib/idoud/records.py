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
import tempfile
import time
from typing import Any

from idoud import git, github

SCHEMA = 1
TRIES = 8
NAME = r"[\w-][\w.-]*"  # no leading dot, so no `..` in a path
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
    """The event is not in the record repo."""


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
        github.ApiError, git.GitError: the repo could not be reached.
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
        _push(folder, f"https://github.com/{record_repo}.git", path, text)
    return path


def _push(folder: str, url: str, path: str, text: str) -> None:
    """Commit the file on top of the remote's default branch. A push is
    refused when another writer was first; then the file goes on top of
    theirs. Files never clash, since each has its own name."""
    git.run(folder, "init", "-q")
    file = os.path.join(folder, "event.json")
    with open(file, "w", encoding="utf-8") as out:
        out.write(text)
    blob = git.run(folder, "hash-object", "-w", file).stdout.strip()
    heads = git.run(folder, "ls-remote", "--symref", url, "HEAD").stdout
    branch = re.search(r"^ref: (\S+)\tHEAD$", heads, re.M)
    if not branch:
        raise NotWritten("the record repo has no commit yet")
    why = ""
    for attempt in range(TRIES):
        if attempt:  # writers that clashed must not all come back at once
            time.sleep(random.uniform(0, min(2 ** attempt, 10)))
        git.run(folder, "fetch", "-q", "--depth=1", "--no-tags", url,
                branch[1])
        # A push that got no answer can have landed.
        if git.run(folder, "ls-tree", "FETCH_HEAD", path).stdout:
            return
        git.run(folder, "read-tree", "FETCH_HEAD")
        git.run(folder, "update-index", "--add", "--cacheinfo",
                f"100644,{blob},{path}")
        tree = git.run(folder, "write-tree").stdout.strip()
        commit = git.run(folder, "commit-tree", tree, "-p", "FETCH_HEAD",
                         "-m", f"record: {path}").stdout.strip()
        try:
            done = git.run(folder, "push", "--porcelain", url,
                           f"{commit}:{branch[1]}", check=False)
        except git.GitTimeout as error:
            why = str(error)
            continue
        if not done.returncode:
            return
        # A `!` line is the server's answer about the branch. Without one the
        # push never got that far, as with no access: no later try helps.
        refused = re.search(r"^!.*", done.stdout, re.M)
        if not refused:
            raise git.GitError(done.stderr.strip(), f"git push {url}")
        why = refused[0]
    raise NotWritten(f"not written after {TRIES} tries: {why}")
