#!/usr/bin/env python3
"""Real GitHub replies for the tests, and a check that they still hold.

    python3 testing/recorded_replies.py record    # read them and store them
    python3 testing/recorded_replies.py compare   # read them and compare

`REPLIES` lists the endpoints and, for each, the fields our scripts read; the
rest of a reply is dropped, and so is the prose of its texts. Each is a merged
pull request or a closed issue of this public repository, so everyday work
does not change it. `compare` looks at the shape: fields, types and paging,
not values. Both only read.

Exit codes: 0 done or the same, 1 a difference (each is printed), 3 GitHub
could not be read.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from typing import Any, Callable

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugins/idoud/lib"))
from fake_github import FakeGitHub  # noqa: E402
from idoud import github  # noqa: E402

FILE = HERE / "recorded_replies.json"
REPO = "idoudali/agent-marketplace"
OK, DIFFERENT, UNREAD = 0, 1, 3
# The lines of a text that the scripts parse; the others are dropped.
PARSED = re.compile(r"<!-- [\w-]+ -->|\|.*\|$|(?:Closes|.*Stacked on) #\d+")


def parsed(text: str) -> str:
    return "\n".join(
        found[0] for line in text.splitlines() if (found := PARSED.match(line)))


def subject(text: str) -> str:
    return text.partition("\n")[0]


def emptied(_: str) -> str:
    return ""


# What is kept of a reply: a dict names the fields, a list holds what is kept
# of each item, a function cuts a value down, and None keeps it.
ISSUE = {"number": None, "state": None, "created_at": None,
         "repository_url": None, "pull_request": {"url": None}}
TEXT = {"html_url": None, "body": parsed}
PULL = {
    "number": None, "title": None, "state": None, "merged": None,
    "merged_at": None, "created_at": None, "changed_files": None,
    "mergeable_state": None, "user": {"login": None},
    "labels": [{"name": None}], **TEXT,
    "head": {"ref": None, "sha": None, "repo": {"full_name": None}},
    "base": {"ref": None,
             "repo": {"full_name": None, "default_branch": None}}}
REPLIES: dict[str, Any] = {f"repos/{REPO}/{path}": kept for path, kept in {
    # 45 sat on 47 in a stack, and a person's app put a label on 33.
    "pulls/33": PULL, "pulls/45": PULL, "pulls/47": PULL,
    "pulls/45/commits": [{"sha": None, "commit": {"message": subject}}],
    "pulls/45/files": [
        {"filename": None, "additions": None, "deletions": None}],
    "pulls/45/reviews": [TEXT], "pulls/45/comments": [TEXT],
    "issues/45/comments": [TEXT],
    "issues/45/timeline": [{"event": None, "created_at": None}],
    "issues/33/events": [{
        "event": None, "label": {"name": None}, "actor": {"type": None},
        "performed_via_github_app": {"slug": None}}],
    # 46 is a sub-issue of 37, which has no parent, and 21 blocks 38.
    "issues/37": ISSUE, "issues/37/parent": ISSUE,
    "issues/45": ISSUE,  # a pull request, which the issues endpoint marks
    "issues/37/sub_issues": [ISSUE],
    "issues/37/dependencies/blocked_by": [ISSUE],
    "issues/46/parent": ISSUE, "issues/46/sub_issues": [ISSUE],
    "issues/46/dependencies/blocked_by": [ISSUE],
    "issues/38/dependencies/blocked_by": [ISSUE],
    "contents/AGENTS.md?ref=main": {"encoding": None, "content": emptied},
}.items()}
# Oldest first, so a new issue does not move the ones before it.
PAGED = f"repos/{REPO}/issues?state=all&direction=asc"


def cut(reply: Any, kept: Any) -> Any:
    """`reply` with only what `kept` names. A value of another type than
    `kept` is for stays as it is, so that `differences` reports it."""
    if callable(kept):
        return kept(reply) if isinstance(reply, str) else reply
    if isinstance(kept, list) and isinstance(reply, list):
        return [cut(item, kept[0]) for item in reply]
    if isinstance(kept, dict) and isinstance(reply, dict):
        return {name: cut(reply[name], inner) for name, inner in kept.items()
                if name in reply}
    return reply


def read(path: str) -> Any:
    """What GitHub has at `path`, cut down; None when it is a 404."""
    kept = REPLIES[path]
    try:
        reply = github.get(path)
        # `get_all` would take an object for a page with no items.
        if isinstance(kept, list) and isinstance(reply, list):
            reply = github.get_all(path)
        return cut(reply, kept)
    except github.ApiError as error:
        if error.status != 404:
            raise
        return None


def recorded() -> dict[str, Any]:
    """The stored replies by path, as `FakeGitHub` takes them."""
    return json.loads(FILE.read_text())


def differences(stored: Any, found: Any, where: str) -> list[str]:
    """How the shape of `found` is not that of `stored`.

    An item of a list is held against the one closest to it, and an event
    against its own kind, so items added or removed since are no difference."""
    if type(stored) is not type(found):
        return [f"{where}: {type(stored).__name__} is now "
                f"{type(found).__name__}"]
    out = []
    if isinstance(stored, dict):
        for name in sorted({*stored, *found}):
            if name not in found:
                out.append(f"{where}.{name}: GitHub no longer sends it")
            elif name not in stored:
                out.append(f"{where}.{name}: it is not in the stored reply")
            else:
                out += differences(stored[name], found[name],
                                   f"{where}.{name}")
    elif isinstance(stored, list):
        for old in stored:
            like = [new for new in found if kind(new) == kind(old)]
            if found and not like:
                out.append(f"{where}: no {kind(old)!r} event any more")
                continue
            tried = [differences(old, new, f"{where}[]") for new in like]
            if tried:
                closest = min(tried, key=len)
                out += closest
            else:
                out.append(f"{where}: the list is now empty")
    return list(dict.fromkeys(out))


def kind(item: Any) -> str | None:
    return item.get("event") if isinstance(item, dict) else None


def paging(get: Callable[[str], Any]) -> dict[str, Any]:
    """How a long list is given out in pages."""
    pages = [get(PAGED + query) for query in (
        "", "&per_page=2&page=2", "&per_page=101", "&per_page=100",
        "&per_page=100&page=2", "&per_page=100&page=99")]
    for page in pages:
        if not isinstance(page, list):
            return {"a page is a": type(page).__name__}
    # By number: a comment made between two reads changes an issue.
    first, second, most, full, after, past = (
        [item.get("number") if isinstance(item, dict) else item
         for item in page] for page in pages)
    return {
        "a page is a": "list",
        "items on a page by default": len(first),
        "page 2 follows page 1": second == first[2:4],
        "at most 100 on a page": len(most) <= 100,
        # `get_all` stops at a short page, so a lower limit would cut a list.
        "a page of less than 100 is the last": len(full) == 100 or not after,
        "items past the end": len(past),
    }


def compare() -> list[str]:
    """What GitHub does now that the stored replies and the fake do not."""
    stored, out = recorded(), []
    for path in sorted({*REPLIES, *stored}):
        if path not in REPLIES or path not in stored:
            out.append(f"{path}: listed or stored, but not both")
        else:
            out += differences(stored[path], read(path), path)
    real = paging(github.get)
    with FakeGitHub({PAGED: [{"number": n} for n in range(200)]}).served():
        fake = paging(github.get)
    return out + [f"paging, {rule}: the fake has {fake[rule]}, GitHub {value}"
                  for rule, value in real.items() if value != fake[rule]]


def record() -> None:
    """Store the replies, each item of a list on its own line."""
    entries = []
    for path in REPLIES:
        reply = read(path)
        text = json.dumps(reply)
        if isinstance(reply, list) and reply:
            text = "[\n  " + ",\n  ".join(map(json.dumps, reply)) + "]"
        entries.append(f"{json.dumps(path)}: {text}")
    FILE.write_text("{\n" + ",\n".join(entries) + "\n}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("command", choices=("record", "compare"))
    command = parser.parse_args(argv).command
    try:
        if command == "record":
            record()
            print(f"recorded {len(REPLIES)} replies")
            return OK
        found = compare()
    except github.ApiError as error:
        print(f"GitHub could not be read: {error}", file=sys.stderr)
        return UNREAD
    if found:
        print(*found, sep="\n")
        print("If our scripts can take this, run `record` and commit the file.")
        return DIFFERENT
    print(f"the {len(REPLIES)} replies and the paging are as recorded")
    return OK


if __name__ == "__main__":
    sys.exit(main())
