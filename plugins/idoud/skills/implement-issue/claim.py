#!/usr/bin/env python3
"""Claim an issue with a git ref before an agent starts it, so two agents
on different machines never work on the same issue.

GitHub refuses one write on a race: creating a ref that already exists.
`claim` pushes a new, unique, empty commit to `refs/heads/claim/<n>` with
an empty lease (`--force-with-lease=<ref>:`), so of two claimants exactly
one wins. The commit sits on the default branch's tip, changes nothing,
and never merges: the agent ID lives only in its message,
`claim #<n> by <agent-id> <UTC time> <worktree or session>`.

Standard library only; run it in a checkout of the repo:

    claim.py claim 42 [--agent claude@box] [--where wt-42]
    claim.py heartbeat 42          # child commit: the claim is still live
    claim.py release 42 [--sha S]  # delete the ref if it still holds S
    claim.py takeover 42 --stale-sha S
    claim.py list [--ttl-hours 48] # issue, agent, time, sha, live|stale
    claim.py sweep --repo o/r [--apply]  # claims on closed issues

`claim` and `takeover` record the winning commit in the local ref
`refs/claims/<n>`, which `heartbeat` and `release` read when no `--sha`
is given.

`claim` and `takeover` refuse an agent that holds four live claims;
`--over-limit "<reason>"` goes on and writes the reason into the claim
commit. At four, the issues of those claims are read in `--repo` and a
closed one does not count; without `--repo`, or unread, it counts.
`human` has no limit. The count is taken before the push, with no lock, so
two sessions of one agent ID can still race past it, and a heartbeat that
revives a stale claim is not counted.

`sweep` reads each claimed issue of `--repo` (the tracker) with `gh api`
and lists the claims whose issue is closed; `--apply` deletes them after
reading the issue again. It never deletes a claim on an issue it cannot
read.

Exit codes: 0 done, 1 a git or gh call failed or timed out, 2 bad usage, 3
the issue is already claimed (or another taker won), 4 not the holder (the
ref moved or no claim is recorded here), 5 a `human` claim is never taken
over, 6 the agent is at its limit. A push with no answer (timed out, or
failed with no result for the ref) may have reached the server, so it exits
1 as neither won nor lost, and says what to run.
"""
from __future__ import annotations

import argparse
import datetime
import os
import pathlib
import re
import shlex
import socket
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib"))
from idoud import claims, git

OK, GIT_FAILED, TAKEN, NOT_HOLDER, HUMAN, OVER_LIMIT = 0, 1, 3, 4, 5, 6
REFUSED = {claims.Taken: TAKEN, claims.NotHolder: NOT_HOLDER,
           claims.HumanClaim: HUMAN}


def default_agent() -> str:
    return os.environ.get("AGENT_ID") or \
        "claude@" + socket.gethostname().split(".")[0]


def default_where(cwd: str) -> str:
    top = git.run(cwd, "rev-parse", "--show-toplevel").stdout.strip()
    return os.path.basename(top)


def command_line(a: argparse.Namespace, *args: str) -> str:
    """This script's command for `args` on the same checkout, remote and
    pattern as this run, ready to paste."""
    return shlex.join(["python3", os.path.abspath(__file__), "-C",
                       os.path.abspath(a.C), "--remote", a.remote,
                       "--ref", a.ref, *args])


def next_step(a: argparse.Namespace, n: int, src: str, expected: str) -> str:
    """What to run after a push of `src` (empty: delete) over `expected` got
    no answer."""
    listed = command_line(a, "list")
    # `--sha` names this session's commit: a clone's worktrees share the
    # record, which may hold another session's claim.
    again = "run the failed command again"
    if a.command == "release":
        again = f"run `{command_line(a, 'release', str(n), '--sha', expected)}`"
    if not src:
        return (f"run `{listed}`. If it no longer shows the claim, the delete "
                f"landed; otherwise {again}")
    where = ["--where", a.where] if a.where else []
    beat = ["heartbeat", str(n), "--agent", a.agent, *where, "--sha"]
    if a.command == "heartbeat":
        again = f"run `{command_line(a, *beat, expected)}`"
    return (f"`{listed}` shows the claims; run `{command_line(a, *beat, src)}`: "
            "exit 0 means the push landed and this session holds the claim. "
            f"If it exits 4, {again}, and if that exits 3 or 4, run the first "
            "`heartbeat` once more before treating the claim as another's")


def describe(a: argparse.Namespace, err: Exception) -> str:
    """The error's message, with the next command after an unknown push."""
    if isinstance(err, claims.PushUnknown):
        return f"{err}: {next_step(a, err.issue, err.src, err.expected)}"
    return str(err)


def place(a: argparse.Namespace) -> claims.Place:
    return claims.Place(a.C, a.remote, a.ref)


def taker(a: argparse.Namespace) -> claims.Taker:
    return claims.Taker(a.agent, a.message, a.repo, a.over_limit is not None)


def show(row: tuple, file=None) -> None:
    print("\t".join(map(str, row)), file=file)


def cmd_claim(a: argparse.Namespace) -> int:
    print(claims.claim(place(a), a.issue, taker(a)))
    return OK


def cmd_heartbeat(a: argparse.Namespace) -> int:
    print(claims.heartbeat(place(a), a.issue, a.message, a.sha))
    return OK


def cmd_release(a: argparse.Namespace) -> int:
    claims.release(place(a), a.issue, a.sha)
    return OK


def cmd_takeover(a: argparse.Namespace) -> int:
    print(claims.takeover(place(a), a.issue, taker(a), a.stale_sha))
    return OK


def cmd_list(a: argparse.Namespace) -> int:
    for row in claims.read_claims(place(a), a.ttl_hours):
        show(row)
    return OK


def cmd_sweep(a: argparse.Namespace) -> int:
    failed, closed = False, []
    for row in claims.read_claims(place(a)):
        try:
            if claims.issue_state(a.repo, row.issue) == "closed":
                closed.append(row)
        except claims.Unread as err:
            print(err, file=sys.stderr)
            failed = True
    for row in closed:
        if not a.apply:
            show((*row[:4], "closed"))
            continue
        try:
            kept = claims.delete_closed(place(a), a.repo, row)
        except (claims.Unread, git.GitError) as err:
            print(describe(a, err), file=sys.stderr)
            failed = True
            continue
        if kept:
            print(kept, file=sys.stderr)
        else:
            show((*row[:4], "deleted"))
    return GIT_FAILED if failed else OK


def report_limit(err: claims.OverLimit) -> None:
    """The claims the agent holds, and what it may do about them."""
    print(f"{err}:", file=sys.stderr)
    for row in err.held:
        show(row, sys.stderr)
    print("finish or release a claim this session took, never another "
          "session's under the same ID, or ask the owner; --over-limit only "
          "on the owner's word", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-C", default=".", help="the checkout (default: here)")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--ref", default="claim/<n>",
                    help="the Claim ref pattern; <n> is the issue number")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, func in (("claim", cmd_claim), ("heartbeat", cmd_heartbeat),
                       ("release", cmd_release), ("takeover", cmd_takeover)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("issue", type=int)
        if name != "release":
            p.add_argument("--agent", default=default_agent(),
                           help="<tool>@<machine>, or human")
            p.add_argument("--where", help="worktree or session "
                           "(default: the checkout's directory name)")
        if name in ("heartbeat", "release"):
            p.add_argument("--sha", help="the claim commit held "
                           "(default: refs/claims/<n> in this clone)")
        if name == "takeover":
            p.add_argument("--stale-sha", required=True)
        if name in ("claim", "takeover"):
            p.add_argument("--repo", help="owner/name of the tracker; its "
                           "closed issues do not count")
            p.add_argument("--over-limit", metavar="REASON",
                           help="claim past the limit, and record why")
    p = sub.add_parser("list")
    p.set_defaults(func=cmd_list)
    p.add_argument("--ttl-hours", type=float, default=claims.TTL_HOURS)
    p = sub.add_parser("sweep")
    p.set_defaults(func=cmd_sweep)
    p.add_argument("--repo", required=True,
                   help="owner/name of the repo that holds the issues")
    p.add_argument("--apply", action="store_true", help="delete them")
    a = ap.parse_args(argv)
    if "<n>" not in a.ref:
        ap.error("--ref must contain <n>")
    try:
        if a.func not in (cmd_release, cmd_list, cmd_sweep):
            if not re.fullmatch(r"\S+", a.agent):
                ap.error("--agent must not contain spaces")
            where = a.where or default_where(a.C)
            a.message = claims.claim_message(
                a.issue, a.agent, datetime.datetime.now(datetime.timezone.utc),
                where)
            reason = getattr(a, "over_limit", None)
            if reason is not None:
                if not reason.strip():
                    ap.error("--over-limit needs a reason")
                a.message += f"\n\nover limit: {reason.strip()}"
        return a.func(a)
    except claims.OverLimit as err:
        report_limit(err)
        return OVER_LIMIT
    except claims.Refused as err:
        print(err, file=sys.stderr)
        return REFUSED[type(err)]
    except git.GitError as err:
        print(describe(a, err), file=sys.stderr)
        return GIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
