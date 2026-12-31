#!/usr/bin/env python3
"""Print one line when the project pins the marketplace at an old release.

A pinned repo keeps loading the old skills and nothing else says so. This
runs when a session starts, so a slow remote is cut off, and the caller
drops the exit status and stderr of any failure.
"""
import json
import os
import pathlib
import re
import subprocess

SETTINGS = ".claude/settings.json"
TIMEOUT_SECONDS = 2
VERSION = r"v(\d+)\.(\d+)\.(\d+)"


def numbers(match):
    return tuple(int(part) for part in match.groups())


def main():
    project = os.environ.get("CLAUDE_PROJECT_DIR", ".")
    settings = json.loads(pathlib.Path(project, SETTINGS).read_text())
    source = settings["extraKnownMarketplaces"]["idoudali"]["source"]
    pin = re.fullmatch(VERSION, source["ref"])
    if (source["source"] != "github" or not pin
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", source["repo"])):
        return
    refs = subprocess.run(
        ["git", "-c", "credential.helper=", "ls-remote", "--tags", "--refs",
         f"https://github.com/{source['repo']}.git"],
        capture_output=True, text=True, check=True, timeout=TIMEOUT_SECONDS,
        stdin=subprocess.DEVNULL,
        # A private or missing repo must fail, not ask for a password.
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0",
                 GIT_ASKPASS="true")).stdout
    tags = [numbers(m) for m in
            re.finditer(rf"refs/tags/{VERSION}$", refs, re.MULTILINE)]
    newest = max(tags, default=())
    if newest > numbers(pin):
        print(f"house-rules: {SETTINGS} pins idoudali at {source['ref']}, but "
              "v%d.%d.%d is out. Tell the user; move `ref` in a PR of its "
              "own, not in other work." % newest)


if __name__ == "__main__":
    main()
