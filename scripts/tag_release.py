#!/usr/bin/env python3
"""Tag the `idoud` version on main when it has no tag yet.

Reads `SHA` (main's head) and `REPO`. The tag goes on the commit of main's
first-parent history that last changed the version line, so later commits and
a run that failed earlier do not move or lose it. Of two releases in one push
only the newer is tagged. The tag is only ever created, so an existing one
never moves.
"""
import json
import os
import subprocess
import sys

MANIFEST = "plugins/idoud/.claude-plugin/plugin.json"


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          check=True).stdout.strip()


def main():
    sha, repo = os.environ["SHA"], os.environ["REPO"]
    tag = "v" + json.loads(git("show", f"{sha}:{MANIFEST}"))["version"]

    def tagged():
        return subprocess.run(
            ["gh", "api", f"repos/{repo}/git/ref/tags/{tag}"],
            capture_output=True).returncode == 0

    if tagged():
        print(f"{tag} exists; nothing to do")
        return 0
    # A shallow history shows its oldest commit as adding every line.
    if git("rev-parse", "--is-shallow-repository") == "true":
        print("shallow checkout: cannot find the release commit")
        return 1
    release = git("log", "-1", "--first-parent", "--format=%H",
                  '-G"version"', sha, "--", MANIFEST)
    created = subprocess.run(
        ["gh", "api", "-X", "POST", f"repos/{repo}/git/refs",
         "-f", f"ref=refs/tags/{tag}", "-f", f"sha={release}"])
    if created.returncode == 0:
        print(f"tagged {release} as {tag}")
        return 0
    # Another run, or a person, may have made it first.
    return 0 if tagged() else created.returncode


if __name__ == "__main__":
    sys.exit(main())
