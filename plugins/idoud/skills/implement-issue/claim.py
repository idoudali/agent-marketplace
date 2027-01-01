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
import re
import shlex
import socket
import subprocess
import sys

OK, GIT_FAILED, TAKEN, NOT_HOLDER, HUMAN, OVER_LIMIT = 0, 1, 3, 4, 5, 6
LIMIT, TTL_HOURS = 4, 48
GH_TIMEOUT, GIT_TIMEOUT = 30, 120  # seconds
NETWORKED = ("fetch", "ls-remote", "push")  # the git commands with a limit
HUMAN_AGENT = "human"  # the owner's claims: never stale, never taken over
MESSAGE = re.compile(r"^claim #(\d+) by (\S+)")


class GitError(Exception):
    pass


class GitTimeout(GitError):
    pass


def git(cwd: str, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """The only place `git` is called."""
    try:
        done = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True,
            timeout=GIT_TIMEOUT if args[0] in NETWORKED else None)
    except subprocess.TimeoutExpired as err:
        raise GitTimeout(f"git {' '.join(args)}: timed out after "
                         f"{err.timeout} s") from err
    if check and done.returncode:
        raise GitError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done


def ref_for(pattern: str, n: int | str) -> str:
    """The branch ref the `Claim ref` pattern gives issue `n`; a claim is a
    branch, so the server's ref rules and the owner's tools see it."""
    name = pattern.removeprefix("refs/heads/").replace("<n>", str(n))
    return f"refs/heads/{name}"


def issue_of(pattern: str, ref: str) -> int | None:
    """The issue number in a ref the pattern made, or None."""
    head, tail = ref_for(pattern, "\0").split("\0", 1)
    match = re.fullmatch(re.escape(head) + r"(\d+)" + re.escape(tail), ref)
    return int(match.group(1)) if match else None


def claim_message(n: int, agent: str, when: datetime.datetime,
                  where: str) -> str:
    """Microseconds keep two claims by one agent ID apart: an identical
    commit would make the second push "up to date" instead of rejected."""
    stamp = when.astimezone(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ")
    return f"claim #{n} by {agent} {stamp} {where}".rstrip()


def parse_message(text: str) -> tuple[int | None, str]:
    """(issue, agent) of a claim commit message; agent `?` if not one."""
    match = MESSAGE.match(text.strip())
    return (int(match.group(1)), match.group(2)) if match else (None, "?")


def is_stale(agent: str, when: datetime.datetime, now: datetime.datetime,
             ttl_hours: float) -> bool:
    return agent != HUMAN_AGENT and now - when >= datetime.timedelta(
        hours=ttl_hours)


def default_agent() -> str:
    return os.environ.get("AGENT_ID") or \
        "claude@" + socket.gethostname().split(".")[0]


def default_where(cwd: str) -> str:
    top = git(cwd, "rev-parse", "--show-toplevel").stdout.strip()
    return os.path.basename(top)


def default_tip(cwd: str, remote: str) -> str:
    """The remote default branch's tip, fetched now."""
    out = git(cwd, "ls-remote", "--symref", remote, "HEAD").stdout
    branch = re.search(r"^ref: (\S+)\tHEAD$", out, re.M)
    if not branch:
        raise GitError(f"{remote} has no default branch")
    git(cwd, "fetch", "-q", "--no-tags", remote, branch.group(1))
    return git(cwd, "rev-parse", "FETCH_HEAD").stdout.strip()


def new_commit(cwd: str, parent: str, message: str) -> str:
    """An empty commit on `parent`: same tree, so it changes no file."""
    return git(cwd, "commit-tree", f"{parent}^{{tree}}", "-p", parent,
               "-m", message).stdout.strip()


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


def unknown(a: argparse.Namespace, n: int, src: str, expected: str,
            why: object) -> GitError:
    return GitError(f"{why}; the push may have reached the server, so the "
                    f"state is unknown: {next_step(a, n, src, expected)}")


def push_leased(a: argparse.Namespace, n: int, src: str,
                expected: str) -> bool:
    """Push `src` (empty: delete) to the claim ref of `n` only if the remote
    ref holds `expected` (empty: does not exist). True when it landed."""
    ref = ref_for(a.ref, n)
    try:
        done = git(a.C, "push", "--porcelain",
                   f"--force-with-lease={ref}:{expected}", a.remote,
                   f"{src}:{ref}", check=False)
    except GitTimeout as err:
        raise unknown(a, n, src, expected, err) from err
    # Porcelain lines are `<flag>\t<src>:<dst>\t<summary>`: `*` new, ` `
    # fast-forward, `+` forced, `-` deleted, `!` rejected, `=` up to date.
    # `[remote failure]` is a `!` too: the server never said what it did.
    flags = [line[0] for line in done.stdout.splitlines()
             if line[1:2] == "\t" and line.split("\t")[1].endswith(":" + ref)
             and "\t[remote failure]" not in line]
    if done.returncode and "!" not in flags:
        raise unknown(a, n, src, expected,
                      f"git push {ref}: {done.stderr.strip()}")
    return not done.returncode and any(f in "*+ -" for f in flags)


def remote_sha(cwd: str, remote: str, ref: str) -> str:
    out = git(cwd, "ls-remote", remote, ref).stdout.split()
    return out[0] if out else ""


def record(cwd: str, n: int, sha: str | None) -> None:
    if sha:
        git(cwd, "update-ref", f"refs/claims/{n}", sha)
    else:
        git(cwd, "update-ref", "-d", f"refs/claims/{n}", check=False)


def recorded(cwd: str, n: int) -> str:
    done = git(cwd, "rev-parse", "--verify", "-q", f"refs/claims/{n}",
               check=False)
    return done.stdout.strip()


def at_limit(a: argparse.Namespace) -> bool:
    """Whether the agent may not add a claim on `a.issue`; says why."""
    if a.agent == HUMAN_AGENT or a.over_limit is not None:
        return False
    live = [row for row in read_claims(a)
            if row[1] == a.agent and row[4] == "live" and row[0] != a.issue]
    if len(live) >= LIMIT and a.repo:
        live = [row for row in live
                if issue_state(a.C, a.repo, row[0]) != "closed"]
    if len(live) < LIMIT:
        return False
    print(f"{a.agent} holds {len(live)} live claims (limit {LIMIT}):",
          file=sys.stderr)
    for row in live:
        show(row, sys.stderr)
    print("finish or release a claim this session took, never another "
          "session's under the same ID, or ask the owner; --over-limit only "
          "on the owner's word", file=sys.stderr)
    return True


def cmd_claim(a: argparse.Namespace) -> int:
    ref = ref_for(a.ref, a.issue)
    sha = new_commit(a.C, default_tip(a.C, a.remote), a.message)
    if at_limit(a):
        return OVER_LIMIT
    if not push_leased(a, a.issue, sha, ""):
        print(f"#{a.issue} is already claimed ({ref})", file=sys.stderr)
        return TAKEN
    record(a.C, a.issue, sha)
    print(sha)
    return OK


def cmd_heartbeat(a: argparse.Namespace) -> int:
    held = a.sha or recorded(a.C, a.issue)
    ref = ref_for(a.ref, a.issue)
    if not held:
        print(f"no claim of #{a.issue} is recorded here", file=sys.stderr)
        return NOT_HOLDER
    git(a.C, "fetch", "-q", "--no-tags", a.remote, ref, check=False)
    sha = new_commit(a.C, held, a.message)
    if not push_leased(a, a.issue, sha, held):
        print(f"{ref} no longer holds {held[:12]}", file=sys.stderr)
        return NOT_HOLDER
    record(a.C, a.issue, sha)
    print(sha)
    return OK


def cmd_release(a: argparse.Namespace) -> int:
    held = a.sha or recorded(a.C, a.issue)
    ref = ref_for(a.ref, a.issue)
    if not held or remote_sha(a.C, a.remote, ref) != held:
        print(f"{ref} does not hold this clone's claim", file=sys.stderr)
        return NOT_HOLDER
    if not push_leased(a, a.issue, "", held):
        print(f"{ref} moved before the release", file=sys.stderr)
        return NOT_HOLDER
    record(a.C, a.issue, None)
    return OK


def cmd_takeover(a: argparse.Namespace) -> int:
    ref = ref_for(a.ref, a.issue)
    fetched = git(a.C, "fetch", "-q", "--no-tags", a.remote, ref, check=False)
    current = "" if fetched.returncode else git(
        a.C, "rev-parse", "FETCH_HEAD").stdout.strip()
    if current != a.stale_sha:
        print(f"{ref} no longer holds {a.stale_sha[:12]}", file=sys.stderr)
        return TAKEN
    text = git(a.C, "log", "-1", "--format=%B", current).stdout
    if parse_message(text)[1] == HUMAN_AGENT:
        print(f"#{a.issue} is claimed by {HUMAN_AGENT}", file=sys.stderr)
        return HUMAN
    sha = new_commit(a.C, default_tip(a.C, a.remote), a.message)
    if at_limit(a):
        return OVER_LIMIT
    if not push_leased(a, a.issue, sha, a.stale_sha):
        print(f"another taker won {ref}", file=sys.stderr)
        return TAKEN
    record(a.C, a.issue, sha)
    print(sha)
    return OK


# The second pass returns or raises, which mypy cannot tell.
def fetch_claims(a: argparse.Namespace) -> dict[str, str]:  # type: ignore[return]
    """{ref: sha} of one listing of the claims, with each commit fetched."""
    for again in (True, False):
        listed = git(a.C, "ls-remote", a.remote, ref_for(a.ref, "*")).stdout
        held = {ref: sha for sha, ref in (
            line.split("\t") for line in listed.splitlines())
            if issue_of(a.ref, ref) is not None}
        if not held:
            return held
        # Read by sha, not from FETCH_HEAD: another git process in the same
        # checkout can overwrite it. A claim deleted since the listing fails
        # the fetch, and one replaced leaves its sha unfetched.
        fetched = git(a.C, "fetch", "-q", "--no-tags", a.remote, *held,
                      check=False)
        missing = any(git(a.C, "cat-file", "-e", sha, check=False).returncode
                      for sha in held.values())
        if not fetched.returncode and not missing:
            return held
        if not again:
            raise GitError(f"git fetch of the claims: {fetched.stderr.strip()}")


def read_claims(a: argparse.Namespace) -> list[tuple]:
    """(issue, agent, time, sha, live|stale) of each claim on the remote."""
    held = fetch_claims(a)
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = []
    for ref, sha in held.items():
        body, stamp = git(a.C, "log", "-1", "--format=%B%x00%ct",
                          sha).stdout.rsplit("\0", 1)
        when = datetime.datetime.fromtimestamp(int(stamp),
                                               datetime.timezone.utc)
        agent = parse_message(body)[1]
        state = "stale" if is_stale(agent, when, now, a.ttl_hours) else "live"
        rows.append((issue_of(a.ref, ref), agent,
                     when.strftime("%Y-%m-%dT%H:%M:%SZ"), sha, state))
    return sorted(rows)


def show(row: tuple, file=None) -> None:
    print("\t".join(map(str, row)), file=file)


def cmd_list(a: argparse.Namespace) -> int:
    for row in read_claims(a):
        show(row)
    return OK


def issue_state(cwd: str, repo: str, n: int) -> str:
    """`open` or `closed`; empty, with the reason printed, when unreadable."""
    try:
        done = subprocess.run(
            ["gh", "api", f"repos/{repo}/issues/{n}", "--jq", ".state"],
            cwd=cwd, capture_output=True, text=True, errors="replace",
            timeout=GH_TIMEOUT)
        state, why = done.stdout.strip(), done.stderr.strip()
        if not done.returncode and state in ("open", "closed"):
            return state
    except (OSError, subprocess.TimeoutExpired) as err:
        why = str(err)
    print(f"#{n}: cannot read the issue: {why}", file=sys.stderr)
    return ""


def sweep_one(a: argparse.Namespace, row: tuple) -> bool:
    """Delete the claim of a closed issue; False when that failed."""
    n, sha = row[0], row[3]
    state = issue_state(a.C, a.repo, n)
    if state != "closed":
        if state:
            print(f"#{n}: reopened, claim kept", file=sys.stderr)
        return bool(state)
    ref = ref_for(a.ref, n)
    # The sha is the lease: a claim that moved since the listing survives.
    if push_leased(a, n, "", sha):
        show((*row[:4], "deleted"))
        return True
    if remote_sha(a.C, a.remote, ref) == sha:
        print(f"#{n}: the remote refused to delete {ref}", file=sys.stderr)
        return False
    print(f"#{n}: the claim moved, kept", file=sys.stderr)
    return True


def cmd_sweep(a: argparse.Namespace) -> int:
    failed, closed = False, []
    for row in read_claims(a):
        state = issue_state(a.C, a.repo, row[0])
        failed |= not state
        if state == "closed":
            closed.append(row)
    for row in closed:
        if not a.apply:
            show((*row[:4], "closed"))
            continue
        try:
            failed |= not sweep_one(a, row)
        except GitError as err:
            print(err, file=sys.stderr)
            failed = True
    return GIT_FAILED if failed else OK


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
            p.set_defaults(ttl_hours=TTL_HOURS)
            p.add_argument("--repo", help="owner/name of the tracker; its "
                           "closed issues do not count")
            p.add_argument("--over-limit", metavar="REASON",
                           help="claim past the limit, and record why")
    p = sub.add_parser("list")
    p.set_defaults(func=cmd_list)
    p.add_argument("--ttl-hours", type=float, default=TTL_HOURS)
    p = sub.add_parser("sweep")
    p.set_defaults(func=cmd_sweep, ttl_hours=TTL_HOURS)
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
            a.message = claim_message(
                a.issue, a.agent, datetime.datetime.now(datetime.timezone.utc),
                where)
            reason = getattr(a, "over_limit", None)
            if reason is not None:
                if not reason.strip():
                    ap.error("--over-limit needs a reason")
                a.message += f"\n\nover limit: {reason.strip()}"
        return a.func(a)
    except GitError as err:
        print(err, file=sys.stderr)
        return GIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
