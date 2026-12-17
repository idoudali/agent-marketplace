#!/usr/bin/env python3
"""State of a stack after a PR merged: is it merged, which PR is next and
on what base, and does the remote head tree equal the local tip's tree.

Standard library only. Run it in the stack's checkout:

    land_stack.py --repo owner/repo --pr 12

Read-only: it fetches, and never merges, approves, pushes or rebases.
Exit 0 when the next layer is ready (or there is none); 1 on anything the
owner must look at: not merged, not retargeted, tree differs.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys


def run(cmd: list[str], cwd: str | None = None) -> str:
    """The only place `gh` and `git` are called; tests replace it."""
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True,
                          text=True).stdout


def gh_json(path: str):
    return json.loads(run(["gh", "api", path]))


def find_next(repo: str, merged: dict):
    """The open PR stacked on the merged one: its base is the merged head
    branch (not retargeted yet), or it says `Stacked on #<n>` (the
    `idoud:implement-stack` PR body line) and GitHub has moved its base."""
    open_prs = gh_json(f"repos/{repo}/pulls?state=open&per_page=100")
    marker = re.compile(rf"Stacked on #{merged['number']}\b")
    nxt = [p for p in open_prs
           if p["base"]["ref"] == merged["head"]["ref"]
           or marker.search(p.get("body") or "")]
    return min(nxt, key=lambda p: p["number"]) if nxt else None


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

    merged = gh_json(f"repos/{args.repo}/pulls/{args.pr}")
    if not merged.get("merged"):
        print(f"PR #{args.pr} is not merged yet (state: {merged['state']}).",
              file=sys.stderr)
        return 1
    print(f"PR #{args.pr}: merged ({merged['head']['ref']})")

    nxt = find_next(args.repo, merged)
    if nxt is None:
        print("No next PR: the stack is done.")
        return 0
    base = nxt["base"]["ref"]
    print(f"Next PR: #{nxt['number']} {nxt['title']}")
    if base == merged["head"]["ref"]:
        print(f"Base: {base}")
        print(f"PR #{nxt['number']} is not retargeted: its base is still the "
              "merged branch. Wait for GitHub, or run `gh stack sync`.",
              file=sys.stderr)
        return 1
    print(f"Base: {base} (retargeted)")

    local, remote, files = tree_check(nxt, args.checkout, args.local_ref)
    if not files and local == remote:
        print(f"Tree: tree matches ({local[:12]})")
        return 0
    print(f"Tree: tree differs (local {local[:12]}, remote {remote[:12]}); "
          "files that differ:")
    for f in files:
        print(f"  {f}")
    print("Fix with idoud:rebase-prs or idoud:implement-stack; do not "
          "force-push from here.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
