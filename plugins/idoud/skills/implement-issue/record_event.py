#!/usr/bin/env python3
"""Write one event to the private repo that keeps the factory's records.

    record_event.py pr-opened --records <owner/name> --repo <owner/name>
                    --pr <n> [--issue <n>] [--agent <id>]

`--records` is the repo's `Factory records` key; empty or `none` writes
nothing. The event gets the link to the thread this session runs in, read from
the environment: it may not stand in a command or a PR. Outside a cloud
session the event has no thread.

Exit: 0 written, or no record repo is set; 1 not written (the message says
why), which never stops the work; 2 wrong usage.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib"))
from claim import default_agent
from idoud import git, github, records


def main(argv: list[str]) -> int:
    """Write the event; see the module docstring for the codes."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n\n")[0])
    parser.add_argument("kind", choices=sorted(records.KINDS))
    parser.add_argument("--records", required=True, help="owner/name")
    parser.add_argument("--repo", required=True, help="the PR's, owner/name")
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--issue", type=int)
    parser.add_argument("--agent", help="default: as claim.py")
    args = parser.parse_args(argv)
    if args.records in ("", "none"):
        print("no record repo is set: nothing written")
        return 0
    event = {"kind": args.kind, "repo": args.repo, "pr": args.pr,
             "agent": args.agent or default_agent()}
    if args.issue is not None:
        event["issue"] = args.issue
    thread = records.current_thread()
    if thread:
        event["thread"] = thread
    try:
        path = records.write(args.records, event)
    except (records.BadEvent, records.NotWritten, github.ApiError,
            git.GitError) as error:
        print(f"error: recording this {args.kind} failed: {error}",
              file=sys.stderr)
        return 1
    print(f"written: {path}" + ("" if thread else " (no thread: this is not "
                                "a cloud session)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
