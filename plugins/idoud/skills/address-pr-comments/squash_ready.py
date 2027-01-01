#!/usr/bin/env python3
"""May this PR be squashed? Reads its review record comment(s) and stops
on any row still `open` or `waiting on owner`.

Standard library only; reads over REST through `gh api`:

    squash_ready.py --repo owner/repo --pr 12

Exit codes: 0 ready, 1 the `gh` call failed or timed out, 2 bad usage, 3 a
row is open or waiting on the owner (each is printed), 4 no record, or one
that cannot be read.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib"))
from idoud import github, review_record

READY, CALL_FAILED, NOT_SETTLED, UNREADABLE = 0, 1, 3, 4


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", required=True, help="owner/repo")
    ap.add_argument("--pr", type=int, required=True)
    args = ap.parse_args(argv)
    try:
        bodies = review_record.records(args.repo, args.pr)
        if not bodies:
            raise review_record.Unreadable("there is no review record")
        blocked = [f"{i}: {status}" for body in bodies
                   for i, status in review_record.rows(body)
                   if review_record.BLOCKING.match(status)]
    except github.ApiError as e:
        if e.timeout is not None:
            why = f"timed out after {e.timeout} s"
        else:
            why = f"failed: {e.reason}"
        print(f"`{e.command}` {why}", file=sys.stderr)
        return CALL_FAILED
    except review_record.Unreadable as e:
        print(f"PR #{args.pr}: do not squash, {e}.", file=sys.stderr)
        return UNREADABLE
    if blocked:
        print(f"PR #{args.pr}: do not squash, these rows are not settled:",
              *blocked, sep="\n")
        return NOT_SETTLED
    print(f"PR #{args.pr}: the review record allows a squash.")
    return READY


if __name__ == "__main__":
    sys.exit(main())
