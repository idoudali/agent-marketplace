"""Git commands. The only place `git` is started."""
from __future__ import annotations

import subprocess

TIMEOUT = 120  # seconds
NETWORKED = ("fetch", "ls-remote", "push")  # the commands with a limit


class GitError(Exception):
    """A git command that failed. `timeout` is the limit in seconds, None when
    the command did not hit it."""

    def __init__(self, reason: str, command: str = "",
                 timeout: float | None = None):
        super().__init__(f"{command}: {reason}" if command else reason)
        self.reason, self.command, self.timeout = reason, command, timeout


class GitTimeout(GitError):
    """A git command over its limit; a push may have reached the server."""


def run(cwd: str, *args: str, check: bool = True,
        timeout: float = TIMEOUT) -> subprocess.CompletedProcess[str]:
    """Run `git <args>` in `cwd`; with `check`, a failure raises.
    `timeout` is the limit of a networked command."""
    cmd = ["git", *args]
    command = " ".join(cmd)
    try:
        done = subprocess.run(
            cmd, cwd=cwd, capture_output=True, check=False,
            encoding="utf-8", errors="replace",  # a diff can hold any bytes
            timeout=timeout if args[0] in NETWORKED else None)
    except subprocess.TimeoutExpired as error:
        raise GitTimeout(f"timed out after {error.timeout} s",
                         command, error.timeout) from error
    if check and done.returncode:
        raise GitError(done.stderr.strip(), command)
    return done
