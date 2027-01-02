#!/usr/bin/env python3
"""Print one row per second reviewer of a pull request: the commit it read,
and whether it ran on the head.

    second_reviews.py <pr> --repo <owner/name> --reviewer <name> ...

A name is the login of an app (`acme[bot]`) or the name of its check. A login
counts every review the app posts, so name an app that runs several reviewers
by the check. Only proof of a finished review counts: a check of that name that
succeeded, a review by that login, or a review that gives the name by the app
the check belongs to. Anything else is "did not run", as a check that ended
neutral, which GitHub shows as if nothing were wrong.

Exit: 0 all ran on the head, 3 one did not or is not finished, 4 GitHub could not be read.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
from urllib import parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib"))
from idoud import github

MISSING, FAILED = 3, 4
# Some apps post a refusal as a review, or end its check green. In a review it
# is in the opening lines; further down the words can be part of a finding. The
# list is wide on purpose: a false match shows a gap, a missed one hides it.
REFUSED = re.compile(
    r"\b(?:can(?:no|['’])t|(?:could|was|is|did)(?:n['’]t| not)"
    r"|(?:unable|not able) to|skipp(?:ed|ing)|quota|credits|out of usage"
    r"|limits?\b.{0,20}\b(?:reached|exceeded)"
    r"|(?:reached|exceeded|hit)\b.{0,40}\blimits?|an error|timed out"
    r"|too (?:large|many)|paused|aborted|expired|not reviewed"
    r"|review failed|failed to review)\b", re.I | re.S)
OPENING = 300


def opening_of(review: dict) -> str:
    """The first words a reader sees."""
    body = re.sub(r"<!--.*?-->", "", review["body"] or "", flags=re.S)
    return body.strip()[:OPENING]


def is_review_by(name: str, review: dict, apps: set[str]) -> bool:
    """Whether the reviewer posted this review. `apps` are the logins of the
    apps that have a check of this name on its commit."""
    login = (review["user"] or {}).get("login")  # null: a deleted account
    opening = opening_of(review)
    # A reply in a thread is a review too: `COMMENTED`, with no body.
    if not opening and review["state"] not in ("APPROVED",
                                               "CHANGES_REQUESTED"):
        return False
    named = login in apps and re.search(
        rf"(?<!\w){re.escape(name)}(?!\w)", opening)
    return bool(login == name or named)


def cell(text: str) -> str:
    """The text on one line, fit for a table cell."""
    return " ".join(text.split()).replace("|", "\\|")


def refusal(text: str) -> str:
    """The words that say the review did not finish, or nothing. They are
    shown, since a real review can hold them too."""
    found = REFUSED.search(text)
    return cell(found[0]) if found else ""


def said(check: dict) -> str:
    output = check["output"] or {}
    return (f"{output.get('title') or ''}\n"
            f"{(output.get('summary') or '')[:OPENING]}")


def passed(check: dict) -> bool:
    """Whether the check proves a finished review."""
    return check["conclusion"] == "success" and not refusal(said(check))


def checks_of(repo: str, sha: str, name: str) -> list[dict]:
    """The latest check run of each app that has this name."""
    query = parse.urlencode({"check_name": name})
    found = github.get(f"repos/{repo}/commits/{sha}/check-runs?{query}")
    return found["check_runs"]


def older_checks(repo: str, sha: str, name: str) -> list[dict]:
    """The same for a commit that GitHub may no longer hold."""
    try:
        return checks_of(repo, sha, name)
    except github.ApiError as error:
        if error.status in (404, 422):
            return []
        raise


def reviews_by(name: str, sha: str, checks: list[dict],
               reviews: list[dict]) -> list[dict]:
    """The reviewer's reviews of the commit, refusals included."""
    apps = {f"{c['app']['slug']}[bot]" for c in checks if c["app"]}
    return [r for r in reviews
            if r["commit_id"] == sha and is_review_by(name, r, apps)]


def has_read(name: str, sha: str, checks: list[dict],
             reviews: list[dict]) -> bool:
    """Whether a check or a review proves a finished review of the commit."""
    return any(passed(c) for c in checks) or any(
        not refusal(opening_of(r))
        for r in reviews_by(name, sha, checks, reviews))


def outcome(checks: list[dict], refusals: list[dict]) -> tuple[str, str]:
    """The result, and why, for a head that the reviewer has not read."""
    going = [c["status"] for c in checks if c["status"] != "completed"]
    if going:
        return "not finished", f"its check is {going[0]}"
    if refusals:
        words = refusal(opening_of(refusals[-1]))
        return "did not run", f'its review says "{words}"'
    if not checks:
        return "did not run", "no check or review of it"
    last = checks[0]
    words = refusal(said(last))
    title = cell((last["output"] or {}).get("title") or "")
    note = f'says "{words}"' if words else title
    return "did not run", f"its check ended {last['conclusion']}" + (
        f" ({note})" if note else "")


def row(repo: str, name: str, head: str, commits: list[str],
        reviews: list[dict]) -> tuple[bool, str]:
    """Whether the reviewer read the head, and its table row."""
    on_head = checks_of(repo, head, name)
    if has_read(name, head, on_head, reviews):
        return True, f"| {name} | `{head[:7]}` | ran |"
    result, why = outcome(on_head, reviews_by(name, head, on_head, reviews))
    # The newest commit it did read. A review can also be of a commit that a
    # rebase has replaced.
    replaced = [r["commit_id"] for r in reviews
                if r["commit_id"] and r["commit_id"] not in commits]
    for sha in dict.fromkeys(reversed(replaced + commits)):
        if sha != head and has_read(
                name, sha, older_checks(repo, sha, name), reviews):
            return False, (f"| {name} | `{sha[:7]}` | **{result}** on the "
                           f"head `{head[:7]}`: {why} |")
    return False, f"| {name} | — | **{result}**: {why} |"


def main(argv: list[str]) -> int:
    """Print the table; see the module docstring for the codes."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n\n")[0])
    parser.add_argument("pr", type=int)
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--reviewer", required=True, action="append",
                        help="a login or a check's name; repeat for more")
    args = parser.parse_args(argv)
    pull = f"repos/{args.repo}/pulls/{args.pr}"
    try:
        head = github.get(pull)["head"]["sha"]
        commits = [c["sha"] for c in github.get_all(f"{pull}/commits")]
        reviews = github.get_all(f"{pull}/reviews")
        rows = [row(args.repo, name, head, commits, reviews)
                for name in args.reviewer]
    except Exception as error:  # an error never reads as "ran"
        print(f"error: the second reviews could not be read: {error}",
              file=sys.stderr)
        return FAILED
    print("| Second reviewer | Read | Result |\n|---|---|---|")
    for _, line in rows:
        print(line)
    return 0 if all(ran for ran, _ in rows) else MISSING


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
