#!/usr/bin/env python3
"""State of a stack after a PR merged: is it merged, which PR is next and
on what base, and does the remote head tree equal the local tip's tree.

Standard library only. Run it in the stack's checkout:

    land_stack.py --repo owner/repo --pr 12

Read-only: it fetches, and never merges, approves, pushes or rebases.
Exit codes: 0 ready (or no next PR), 1 a gh/git call failed or timed out,
2 bad usage, 3 not merged, 4 next PR missing or ambiguous, 5 not retargeted,
6 conflict, 7 tree differs, 8 mergeable state not computed yet.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time


OK, CALL_FAILED, NOT_MERGED, NEXT_PR, NOT_RETARGETED, CONFLICT, TREE_DIFFERS, \
    UNKNOWN_STATE = (0, 1, 3, 4, 5, 6, 7, 8)
STATE_READS, STATE_WAIT = 4, 2  # GitHub computes `mergeable_state` lazily


def run(cmd: list[str], cwd: str | None = None) -> str:
    """The only place `gh` and `git` are called; tests replace it."""
    limit = 30 if cmd[0] == "gh" else 120 if cmd[1] == "fetch" else None
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True,
                          text=True, timeout=limit).stdout


def gh_json(path: str, paginate: bool = False):
    """One call's JSON; with `paginate`, the pages joined into one list."""
    if not paginate:
        return json.loads(run(["gh", "api", path]))
    pages = json.loads(run(["gh", "api", "--paginate", "--slurp", path]))
    return [item for page in pages for item in page]


def stacked_by_history(repo: str, merged: dict, pr: dict) -> bool:
    """Fallback for a PR with no marker. It holds the merged head commit
    (the layer was not rebased), or GitHub retargeted it at or after the
    merge (`base_ref_changed` in its timeline), which also covers a layer
    the squash merge rebased, whose commits no longer hold that sha."""
    commits = gh_json(f"repos/{repo}/pulls/{pr['number']}/commits", paginate=True)
    if any(c["sha"] == merged["head"]["sha"] for c in commits):
        return True
    events = gh_json(f"repos/{repo}/issues/{pr['number']}/timeline", paginate=True)
    return any(e.get("event") == "base_ref_changed"
               and e["created_at"] >= merged["merged_at"] for e in events)


def find_next(repo: str, merged: dict) -> tuple[list[dict], int]:
    """(matches, number of open PRs). A match is an open PR stacked on the
    merged one: its base is the merged head branch (not retargeted yet), it
    says `Stacked on #<n>` (the `idoud:implement-stack` PR body line), or,
    as a fallback (`stacked_by_history`), it targets the merged PR's base
    and holds the merged head commit or was retargeted at the merge."""
    open_prs = gh_json(f"repos/{repo}/pulls?state=open&per_page=100", paginate=True)
    marker = re.compile(rf"Stacked on #{merged['number']}\b")
    found = [p for p in open_prs
             if p["base"]["ref"] == merged["head"]["ref"]
             or marker.search(p.get("body") or "")]
    if not found:
        for p in open_prs:
            if p["base"]["ref"] == merged["base"]["ref"] and \
                    stacked_by_history(repo, merged, p):
                found.append(p)
    return found, len(open_prs)


def tree_check(nxt: dict, checkout: str, local_ref: str | None):
    """(local tree, remote tree, differing files) of the next PR's head."""
    run(["git", "fetch", "origin", f"pull/{nxt['number']}/head"], cwd=checkout)
    local = local_ref or nxt["head"]["ref"]
    local_tree = run(["git", "rev-parse", f"{local}^{{tree}}"], cwd=checkout).strip()
    remote_tree = run(["git", "rev-parse", "FETCH_HEAD^{tree}"], cwd=checkout).strip()
    files: list[str] = []
    if local_tree != remote_tree:
        files = run(["git", "diff", "--name-only", local, "FETCH_HEAD"],
                    cwd=checkout).split()
    return local_tree, remote_tree, files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", required=True, help="owner/repo")
    ap.add_argument("--pr", type=int, required=True, help="the merged PR")
    ap.add_argument("--checkout", default=".", help="the local stack checkout")
    ap.add_argument("--local-ref", help="local tip of the next layer "
                    "(default: its head branch name)")
    args = ap.parse_args(argv)
    try:
        return land(args)
    except subprocess.CalledProcessError as e:
        cmd = " ".join(e.cmd)
        hint = (" If the local ref is wrong or missing, pass --local-ref."
                if e.cmd[0] == "git" else "")
        print(f"`{cmd}` failed: {(e.stderr or '').strip()}.{hint}",
              file=sys.stderr)
        return CALL_FAILED
    except subprocess.TimeoutExpired as e:
        print(f"`{' '.join(e.cmd)}` timed out after {e.timeout} s.",
              file=sys.stderr)
        return CALL_FAILED


def land(args: argparse.Namespace) -> int:
    merged = gh_json(f"repos/{args.repo}/pulls/{args.pr}")
    if not merged.get("merged"):
        print(f"PR #{args.pr} is not merged yet (state: {merged['state']}).",
              file=sys.stderr)
        return NOT_MERGED
    print(f"PR #{args.pr}: merged ({merged['head']['ref']})")

    found, n_open = find_next(args.repo, merged)
    if not found and n_open == 0:
        print("No next PR: the stack is done.")
        return OK
    if not found:
        print(f"{n_open} open PR(s), but no open PR is stacked on #{args.pr}: "
              "none has its base on the merged branch, says `Stacked on "
              f"#{args.pr}` or holds its head commit.", file=sys.stderr)
        return NEXT_PR
    if len(found) > 1:
        print(f"More than one open PR is stacked on #{args.pr} (a forked "
              "stack); the owner picks:")
        for p in found:
            print(f"  #{p['number']} {p['title']} (base {p['base']['ref']})")
        return NEXT_PR
    nxt = found[0]
    base = nxt["base"]["ref"]
    default = merged["base"]["ref"]
    print(f"Next PR: #{nxt['number']} {nxt['title']}")
    if base != default:
        print(f"Base: {base}")
        print(f"PR #{nxt['number']} is not retargeted: its base is {base}, "
              f"not {default}. Wait for GitHub, or ask the owner.",
              file=sys.stderr)
        return NOT_RETARGETED
    print(f"Base: {base} (retargeted)")
    for read in range(STATE_READS):
        state = gh_json(f"repos/{args.repo}/pulls/{nxt['number']}")["mergeable_state"]
        if state != "unknown":
            break
        if read < STATE_READS - 1:
            time.sleep(STATE_WAIT)
    print(f"Mergeable: {state}")
    if state == "unknown":
        print(f"GitHub has not computed whether PR #{nxt['number']} merges "
              "cleanly yet; run it again in a minute.", file=sys.stderr)
        return UNKNOWN_STATE
    if state == "dirty":
        print(f"PR #{nxt['number']} has a merge conflict with {default}.",
              file=sys.stderr)
        return CONFLICT

    local, remote, files = tree_check(nxt, args.checkout, args.local_ref)
    if local == remote:
        head = nxt["head"]["ref"]
        print(f"Tree: tree matches ({local[:12]})")
        print("To move the local branch to the remote tip (not run): "
              f"git fetch origin {head} && git switch {head} && "
              f"git reset --hard origin/{head}")
        return OK
    print(f"Tree: tree differs (local {local[:12]}, remote {remote[:12]}); "
          "files that differ:")
    for f in files:
        print(f"  {f}")
    print("Fix with idoud:rebase-prs or idoud:implement-stack; do not "
          "force-push from here.", file=sys.stderr)
    return TREE_DIFFERS


if __name__ == "__main__":
    sys.exit(main())
