"""Claims: an issue is taken by creating a git ref, which GitHub lets only one
of two pushes do. `skills/implement-issue/claim.py` describes the commands."""
from __future__ import annotations

import datetime
import re
import sys
from typing import NamedTuple

from idoud import git, github

LIMIT, TTL_HOURS = 4, 48
HUMAN_AGENT = "human"  # the owner's claims: never stale, never taken over
MESSAGE = re.compile(r"^claim #(\d+) by (\S+)")


class Place(NamedTuple):
    """Where the claims are, and the checkout the git commands run in."""

    cwd: str
    remote: str
    pattern: str  # the `Claim ref`; `<n>` is the issue number


class Claim(NamedTuple):
    """One claim on the remote."""

    issue: int
    agent: str
    time: str
    sha: str
    state: str  # live or stale


class Taker(NamedTuple):
    """Who takes a claim, and the claims that count against the limit."""

    agent: str
    message: str  # of the claim commit
    repo: str | None  # the tracker; its closed issues do not count
    unlimited: bool


class Refused(Exception):
    """The claim cannot be had; the message says why."""


class Taken(Refused):
    pass


class NotHolder(Refused):
    pass


class HumanClaim(Refused):
    pass


class OverLimit(Refused):
    def __init__(self, agent: str, held: list[Claim]):
        super().__init__(f"{agent} holds {len(held)} live claims "
                         f"(limit {LIMIT})")
        self.held = held


class Unread(Exception):
    """The state of an issue could not be read."""


class PushUnknown(git.GitError):
    """A push of `src` (empty: delete) over `expected` (empty: no claim) for
    `issue` that got no answer."""

    def __init__(self, why: object, issue: int, src: str, expected: str):
        super().__init__(f"{why}; the push may have reached the server, so "
                         "the state is unknown")
        self.issue, self.src, self.expected = issue, src, expected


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


def default_tip(cwd: str, remote: str) -> str:
    """The remote default branch's tip, fetched now."""
    out = git.run(cwd, "ls-remote", "--symref", remote, "HEAD").stdout
    branch = re.search(r"^ref: (\S+)\tHEAD$", out, re.M)
    if not branch:
        raise git.GitError(f"{remote} has no default branch")
    git.run(cwd, "fetch", "-q", "--no-tags", remote, branch.group(1))
    return git.run(cwd, "rev-parse", "FETCH_HEAD").stdout.strip()


def new_commit(cwd: str, parent: str, message: str) -> str:
    """An empty commit on `parent`: same tree, so it changes no file."""
    return git.run(cwd, "commit-tree", f"{parent}^{{tree}}", "-p", parent,
                   "-m", message).stdout.strip()


def push_leased(place: Place, n: int, src: str, expected: str) -> bool:
    """Push `src` (empty: delete) to the claim ref of `n` only if the remote
    ref holds `expected` (empty: does not exist). True when it landed."""
    ref = ref_for(place.pattern, n)
    try:
        done = git.run(place.cwd, "push", "--porcelain",
                       f"--force-with-lease={ref}:{expected}", place.remote,
                       f"{src}:{ref}", check=False)
    except git.GitTimeout as err:
        raise PushUnknown(err, n, src, expected) from err
    # Porcelain lines are `<flag>\t<src>:<dst>\t<summary>`: `*` new, ` `
    # fast-forward, `+` forced, `-` deleted, `!` rejected, `=` up to date.
    # `[remote failure]` is a `!` too: the server never said what it did.
    flags = [line[0] for line in done.stdout.splitlines()
             if line[1:2] == "\t" and line.split("\t")[1].endswith(":" + ref)
             and "\t[remote failure]" not in line]
    if done.returncode and "!" not in flags:
        raise PushUnknown(f"git push {ref}: {done.stderr.strip()}", n, src,
                          expected)
    return not done.returncode and any(f in "*+ -" for f in flags)


def remote_sha(cwd: str, remote: str, ref: str) -> str:
    out = git.run(cwd, "ls-remote", remote, ref).stdout.split()
    return out[0] if out else ""


def record(cwd: str, n: int, sha: str | None) -> None:
    if sha:
        git.run(cwd, "update-ref", f"refs/claims/{n}", sha)
    else:
        git.run(cwd, "update-ref", "-d", f"refs/claims/{n}", check=False)


def recorded(cwd: str, n: int) -> str:
    done = git.run(cwd, "rev-parse", "--verify", "-q", f"refs/claims/{n}",
                   check=False)
    return done.stdout.strip()


def check_limit(place: Place, n: int, taker: Taker) -> None:
    """Raise when the agent may not add a claim on `n`."""
    if taker.agent == HUMAN_AGENT or taker.unlimited:
        return
    live = [c for c in read_claims(place)
            if c.agent == taker.agent and c.state == "live" and c.issue != n]
    if len(live) >= LIMIT and taker.repo:
        live = [c for c in live if not known_closed(taker.repo, c.issue)]
    if len(live) >= LIMIT:
        raise OverLimit(taker.agent, live)


def claim(place: Place, n: int, taker: Taker) -> str:
    """Claim issue `n`; the sha of the claim commit."""
    ref = ref_for(place.pattern, n)
    sha = new_commit(place.cwd, default_tip(place.cwd, place.remote),
                     taker.message)
    check_limit(place, n, taker)
    if not push_leased(place, n, sha, ""):
        raise Taken(f"#{n} is already claimed ({ref})")
    record(place.cwd, n, sha)
    return sha


def heartbeat(place: Place, n: int, message: str,
              held: str | None) -> str:
    """Add a commit to the claim that holds `held` (None: the recorded
    one); its sha."""
    held = held or recorded(place.cwd, n)
    ref = ref_for(place.pattern, n)
    if not held:
        raise NotHolder(f"no claim of #{n} is recorded here")
    git.run(place.cwd, "fetch", "-q", "--no-tags", place.remote, ref,
            check=False)
    sha = new_commit(place.cwd, held, message)
    if not push_leased(place, n, sha, held):
        raise NotHolder(f"{ref} no longer holds {held[:12]}")
    record(place.cwd, n, sha)
    return sha


def release(place: Place, n: int, held: str | None) -> None:
    """Delete the claim if it holds `held` (None: the recorded one)."""
    held = held or recorded(place.cwd, n)
    ref = ref_for(place.pattern, n)
    if not held or remote_sha(place.cwd, place.remote, ref) != held:
        raise NotHolder(f"{ref} does not hold this clone's claim")
    if not push_leased(place, n, "", held):
        raise NotHolder(f"{ref} moved before the release")
    record(place.cwd, n, None)


def takeover(place: Place, n: int, taker: Taker, stale_sha: str) -> str:
    """Replace the claim that holds `stale_sha`; the new commit's sha."""
    cwd, ref = place.cwd, ref_for(place.pattern, n)
    fetched = git.run(cwd, "fetch", "-q", "--no-tags", place.remote, ref,
                      check=False)
    current = "" if fetched.returncode else git.run(
        cwd, "rev-parse", "FETCH_HEAD").stdout.strip()
    if current != stale_sha:
        raise Taken(f"{ref} no longer holds {stale_sha[:12]}")
    text = git.run(cwd, "log", "-1", "--format=%B", current).stdout
    if parse_message(text)[1] == HUMAN_AGENT:
        raise HumanClaim(f"#{n} is claimed by {HUMAN_AGENT}")
    sha = new_commit(cwd, default_tip(cwd, place.remote), taker.message)
    check_limit(place, n, taker)
    if not push_leased(place, n, sha, stale_sha):
        raise Taken(f"another taker won {ref}")
    record(cwd, n, sha)
    return sha


# The second pass returns or raises, which mypy cannot tell.
def fetch_claims(place: Place) -> dict[str, str]:  # type: ignore[return]
    """{ref: sha} of one listing of the claims, with each commit fetched."""
    cwd, remote, pattern = place
    for again in (True, False):
        listed = git.run(cwd, "ls-remote", remote,
                         ref_for(pattern, "*")).stdout
        held = {ref: sha for sha, ref in (
            line.split("\t") for line in listed.splitlines())
            if issue_of(pattern, ref) is not None}
        if not held:
            return held
        # Read by sha, not from FETCH_HEAD: another git process in the same
        # checkout can overwrite it. A claim deleted since the listing fails
        # the fetch, and one replaced leaves its sha unfetched.
        fetched = git.run(cwd, "fetch", "-q", "--no-tags", remote, *held,
                          check=False)
        missing = any(git.run(cwd, "cat-file", "-e", sha,
                              check=False).returncode
                      for sha in held.values())
        if not fetched.returncode and not missing:
            return held
        if not again:
            raise git.GitError(
                f"git fetch of the claims: {fetched.stderr.strip()}")


def read_claims(place: Place, ttl_hours: float = TTL_HOURS) -> list[Claim]:
    """Each claim on the remote, by issue."""
    held = fetch_claims(place)
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = []
    for ref, sha in held.items():
        body, stamp = git.run(place.cwd, "log", "-1", "--format=%B%x00%ct",
                              sha).stdout.rsplit("\0", 1)
        when = datetime.datetime.fromtimestamp(int(stamp),
                                               datetime.timezone.utc)
        agent = parse_message(body)[1]
        state = "stale" if is_stale(agent, when, now, ttl_hours) else "live"
        issue = issue_of(place.pattern, ref)
        assert issue is not None  # `fetch_claims` leaves out other refs
        rows.append(Claim(issue, agent,
                          when.strftime("%Y-%m-%dT%H:%M:%SZ"), sha, state))
    return sorted(rows)


def issue_state(repo: str, n: int) -> str:
    """`open` or `closed`."""
    try:
        state = github.get(f"repos/{repo}/issues/{n}").get("state")
    except github.ApiError as err:
        raise Unread(f"#{n}: cannot read the issue: {err.reason}") from err
    if state not in ("open", "closed"):
        raise Unread(f"#{n}: cannot read the issue: its state is {state}")
    return state


def known_closed(repo: str, n: int) -> bool:
    """Whether the issue is closed; when unread, no, with a note on stderr."""
    try:
        return issue_state(repo, n) == "closed"
    except Unread as err:
        print(err, file=sys.stderr)
        return False


def delete_closed(place: Place, repo: str, claim: Claim) -> str:
    """Delete the claim of a closed issue; why it was kept, or empty."""
    n = claim.issue
    if issue_state(repo, n) != "closed":
        return f"#{n}: reopened, claim kept"
    ref = ref_for(place.pattern, n)
    # The sha is the lease: a claim that moved since the listing survives.
    if push_leased(place, n, "", claim.sha):
        return ""
    if remote_sha(place.cwd, place.remote, ref) == claim.sha:
        raise git.GitError(f"#{n}: the remote refused to delete {ref}")
    return f"#{n}: the claim moved, kept"
