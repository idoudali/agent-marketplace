#!/usr/bin/env python3
"""Check one pull request: it closes an issue filed before it, and an
agent's branch stays within the size limit of the repo's AGENTS.md. Then warn
about agent attribution and open boxes, which never fail the check."""
from __future__ import annotations

import base64
import fnmatch
import json
import os
import re
import runpy
import subprocess
import sys
import time
from typing import Any, Callable, NamedTuple

Api = Callable[[str], Any]
Sleep = Callable[[float], None]

# Markdown GitHub does not read for closing words: comments and code fences,
# each running to the end of the text when it is never closed, and code spans,
# which end at a blank line. One pattern, so that the first to open wins.
BLOCKS = (r"<!--.*?(?:-->|\Z)"
          r"|^ {0,3}(`{3,}(?=[^`\n]*$)|~{3,}).*?(?:^ {0,3}\1[`~]*[ \t\r]*$|\Z)")
SPAN = r"|(?<!`)(`+)(?!`)(?:(?!\n[ \t\r]*\n).)*?(?<!`)\2(?!`)"
HIDDEN = re.compile(BLOCKS, re.MULTILINE | re.DOTALL)
HIDDEN_OR_SPAN = re.compile(BLOCKS + SPAN, re.MULTILINE | re.DOTALL)
CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+"
    r"(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/|([\w.-]+/[\w.-]+)?#)"
    r"(\d+)\b", re.IGNORECASE)
ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|(.*)\|\s*$")
TICKED = re.compile(r"`([^`]+)`")
OPEN_BOX = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[ \][ \t]+(.*)$",
                      re.MULTILINE)
# The patterns come from the attribution guard. A remote action is downloaded
# with its whole repository, so the file is there for other repos too.
GUARD = os.path.join(os.path.dirname(__file__), "..", "..", "..", "plugins",
                     "house-rules", "hooks", "guard-attribution.py")
# The guard blocks every co-author trailer and "generated with"; here a person
# or a tool that is no agent is no finding.
NOT_AGENT = re.compile(
    r"(?:co-authored-by\s*:|generated with\b)(?!.*(?:claude|anthropic)).*",
    re.IGNORECASE)


class ApiError(Exception):
    """A GitHub API call that failed; `status` is the HTTP status, if any."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class RuleError(Exception):
    """A rule the PR does not meet; the message says what to do."""


class Settings(NamedTuple):
    """The values of "Agent workflow" the size rule reads."""

    prefixes: list[str]
    limit: int
    exclusions: list[str]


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


def pages(call: Api, path: str) -> list:
    """All items of a list endpoint, read until a short page."""
    items: list = []
    page = 1
    while True:
        batch = call(f"{path}?per_page=100&page={page}")
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def closing_numbers(body: str, repo: str) -> list[int]:
    """The issue numbers of this repo that the body says it closes."""
    return [int(number) for url_repo, name, number
            in CLOSING.findall(HIDDEN_OR_SPAN.sub(" ", body))
            if (url_repo or name or repo).lower() == repo.lower()]


def issue_problem(call: Api, repo: str, pr: dict) -> str | None:
    """Why no issue the PR closes satisfies the rule, or None if one does."""
    reasons = []
    for number in dict.fromkeys(closing_numbers(pr["body"] or "", repo)):
        try:
            issue = call(f"repos/{repo}/issues/{number}")
        except ApiError as error:
            if error.status not in (404, 410):  # 410: a deleted issue
                raise
            issue = None
        if issue is None or "pull_request" in issue:
            reasons.append(f"#{number} is not an issue of this repo")
        elif issue["created_at"] >= pr["created_at"]:
            reasons.append(f"#{number} was filed after the PR")
        else:
            return None
    return "; ".join(reasons) or "the body names no issue it closes"


def added_by_person(events: list[dict], label: str) -> bool | None:
    """Whether a person added the label the last time; None when the events
    do not show the label as added."""
    own = [e for e in events if e["event"] in ("labeled", "unlabeled")
           and e["label"]["name"] == label]
    if not own or own[-1]["event"] != "labeled":
        return None
    actor: Any = own[-1].get("actor")
    return (bool(actor) and actor["type"] != "Bot"
            and not own[-1].get("performed_via_github_app"))


def require_person(call: Api, repo: str, number: int, label: str,
                   sleep: Sleep) -> None:
    """Raise unless a person added the label. An agent that uses a person's
    own token passes as that person."""
    for attempt in range(4):
        if attempt:
            sleep(2)
        person = added_by_person(
            pages(call, f"repos/{repo}/issues/{number}/events"), label)
        if person:
            return
        if person is False:
            raise RuleError(
                f"only the owner adds `{label}`, and an app or bot added it "
                "here. Remove it and meet the rule, or the owner removes it "
                "and adds it again.")
    raise RuleError(f"`{label}` is on the PR but no event shows who added it "
                    "yet: re-run this check.")


def check_issue(call: Api, repo: str, number: int, pr: dict,
                sleep: Sleep) -> str:
    """The issue rule: an older issue, or a person's `no-issue`. An agent's
    `no-issue` fails also beside an issue, since agents never add it."""
    if any(label["name"] == "no-issue" for label in pr["labels"]):
        require_person(call, repo, number, "no-issue", sleep)
        return "`no-issue` was added by a person"
    problem = issue_problem(call, repo, pr)
    if not problem:
        return "the PR closes an issue filed before it"
    raise RuleError(
        f"{problem}. Write `Closes #<n>` in the description, for an issue "
        "filed before the PR, or ask the owner to add `no-issue`.")


def parse_settings(agents_md: str) -> Settings:
    """Read the size rule's values; a key left out or without a value takes
    the default of the workflow contract."""
    values, inside = {}, False
    for line in HIDDEN.sub("", agents_md).splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Agent workflow"
        elif inside and (row := ROW.match(line.strip())):
            values[row[1]] = row[2]
    branches = TICKED.findall(values.get("Agent branches", ""))
    limit = re.search(r"\d[\d,]*", values.get("PR size limit", ""))
    return Settings(
        [p for b in branches if (p := b.partition("<")[0])] or ["claude/"],
        int(limit[0].replace(",", "")) if limit else 1000,
        TICKED.findall(values.get("Size exclusions", "")))


def repo_settings(call: Api, repo: str, branch: str) -> Settings:
    """The settings on the default branch: neither the PR nor a layer below
    it in a stack can raise the limit."""
    try:
        reply = call(f"repos/{repo}/contents/AGENTS.md?ref={branch}")
    except ApiError as error:
        if error.status != 404:
            raise
        return parse_settings("")
    if reply["encoding"] != "base64":
        raise ApiError("AGENTS.md is too large for the contents API")
    return parse_settings(base64.b64decode(reply["content"]).decode())


def is_excluded(path: str, globs: list[str]) -> bool:
    """Match as git's `:(exclude)<glob>`: `*` also matches `/`, and a name
    covers everything under a directory of that name."""
    return any(
        fnmatch.fnmatchcase(path, glob) or path == glob
        or path.startswith(glob.rstrip("/") + "/") for glob in globs)


def check_size(call: Api, repo: str, number: int, pr: dict,
               sleep: Sleep) -> str:
    """The size rule, for agent branches of this repo only."""
    head = pr["head"]
    if (head["repo"] or {}).get("full_name") != pr["base"]["repo"]["full_name"]:
        return "size is not limited for a fork"
    settings = repo_settings(
        call, repo, pr["base"]["repo"]["default_branch"])
    if not head["ref"].startswith(tuple(settings.prefixes)):
        return "size is limited on agent branches only"
    files = pages(call, f"repos/{repo}/pulls/{number}/files")
    if len(files) < pr["changed_files"]:
        raise RuleError(
            f"GitHub lists {len(files)} of {pr['changed_files']} files, so "
            "the size cannot be counted: split the PR.")
    counted = sorted(
        ((f["additions"] + f["deletions"], f["filename"]) for f in files
         if not is_excluded(f["filename"], settings.exclusions)),
        key=lambda item: -item[0])
    total = sum(lines for lines, _ in counted)
    size = f"{total} changed lines, limit is {settings.limit}"
    if total <= settings.limit:
        return size
    if any(label["name"] == "size-ok" for label in pr["labels"]):
        require_person(call, repo, number, "size-ok", sleep)
        return f"{size}; `size-ok` was added by a person"
    largest = ", ".join(f"{name} ({lines})" for lines, name in counted[:3])
    raise RuleError(
        f"{size}. Largest: {largest}. Split the PR, or the owner adds "
        "`size-ok`.")


def check(repo: str, number: int, call: Api,
          sleep: Sleep = time.sleep) -> tuple[list[str], list[str]]:
    """Run every rule and return what passed and what failed."""
    passed, failed = [], []
    try:
        # Read now, not from the event, so that a re-run sees an edited body.
        pr = call(f"repos/{repo}/pulls/{number}")
        if pr["user"]["login"] == "dependabot[bot]":
            return ["Dependabot's PR"], []
    except ApiError as error:
        return [], [str(error)]
    for rule in (check_issue, check_size):
        try:
            passed.append(rule(call, repo, number, pr, sleep))
        except (ApiError, RuleError) as error:
            failed.append(str(error))
    return passed, failed


def attributed(call: Api, repo: str, number: int) -> list[str]:
    """The places on the PR that carry agent attribution."""
    sys.path.append(os.path.dirname(GUARD))  # the guard imports its siblings
    banned = runpy.run_path(GUARD)["BANNED"]
    pr = call(f"repos/{repo}/pulls/{number}")
    if pr["user"]["login"] == "dependabot[bot]":  # it quotes other projects
        return []
    texts = [(pr["html_url"], pr["body"])]
    for path in (f"issues/{number}/comments", f"pulls/{number}/reviews",
                 f"pulls/{number}/comments"):
        texts += [(item["html_url"], item["body"])
                  for item in pages(call, f"repos/{repo}/{path}")]
    texts += [(f"commit {item['sha']}", item["commit"]["message"])
              for item in pages(call, f"repos/{repo}/pulls/{number}/commits")]
    return [place for place, text in texts
            if banned.search(NOT_AGENT.sub("", text or ""))]


def warn_footer(repo: str, number: int, call: Api) -> None:
    """Print each attributed place and one warning; never raise."""
    try:
        places = attributed(call, repo, number)
    except Exception as error:  # this only warns, so nothing here may fail
        print(escape(f"note: could not look for attribution: {error!r}"))
        return
    for place in places:
        print(f"attribution: {place}")
    if places:
        print(f"::warning::Agent attribution in {len(places)} place(s), listed "
              "in this log. The owner deletes it from a body or a comment on "
              "GitHub, where a cloud environment adds it. In a commit "
              "message, the author rewrites the commit.")


def warn_boxes(repo: str, number: int, call: Api) -> None:
    """Warn about the open boxes of a PR that closes an issue; never raise or
    fail, since some can be ticked only after the merge."""
    try:
        body = call(f"repos/{repo}/pulls/{number}")["body"] or ""
        # Drop comments and fences, and keep code spans as part of a box.
        text = HIDDEN_OR_SPAN.sub(lambda m: m[0] if m[2] else " ", body)
        boxes = OPEN_BOX.findall(text)
        if boxes and closing_numbers(body, repo):
            message = (f"This PR closes an issue with {len(boxes)} open "
                       "box(es): " + "\n".join(box.strip() for box in boxes))
            print(f"::warning::{escape(message)}")
    except Exception as error:  # this only warns, so nothing here may fail
        print(escape(f"note: could not look for open boxes: {error!r}"))


def escape(message: str) -> str:
    """Escape a message for a workflow command."""
    return (message.replace("%", "%25").replace("\r", "%0D")
            .replace("\n", "%0A"))


def main() -> int:
    """Check the PR the environment names; 1 unless every rule passed."""
    try:
        passed, failed = check(os.environ["GITHUB_REPOSITORY"],
                               int(os.environ["PR_NUMBER"]), api)
    except Exception as error:  # a required check never passes on a surprise
        passed, failed = [], [f"the check itself failed: {error!r}"]
    for message in passed:
        print(f"ok: {message}")
    for message in failed:
        print(f"::error::{escape(message)}")
    try:
        repo = os.environ["GITHUB_REPOSITORY"]
        warn_footer(repo, int(os.environ["PR_NUMBER"]), api)
        warn_boxes(repo, int(os.environ["PR_NUMBER"]), api)
    except (KeyError, ValueError):
        pass  # the check above has reported it
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
