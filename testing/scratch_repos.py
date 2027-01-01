"""Runs a skill's shell script, or its commands, in scratch repositories.

`ScratchRepoTest` gives a test a clone with a local bare `origin` and a fake
`gh`. Run as a script, this file is that `gh`.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from typing import Callable

from fake_github import FakeGitHub

SKILLS = pathlib.Path(__file__).resolve().parent.parent / "plugins/idoud/skills"
RECORD = """<!-- review-record -->
| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
| R1 | a.py:1 | a finding | should | recommended | {} |
"""


class ScratchRepoTest(unittest.TestCase):
    """A clone in `self.work` of the bare `self.origin`, with `main` pushed.

    `script` is the path of the script under test, from the folder of the
    skills."""

    script: str
    args: list[str]

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = pathlib.Path(folder.name).resolve()
        self.skills = SKILLS
        self.work, self.origin = self.top / "work", self.top / "origin.git"
        for name in ("home", "bin", "work"):
            (self.top / name).mkdir()
        self.program("gh", sys.executable, __file__)
        self.program("python3", sys.executable)
        # Nothing of this session's but PATH: not its HOME, and not the GIT_*
        # pre-commit sets for the commit being made.
        self.env = {
            "PATH": f"{self.top / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.top / "home"), "TMPDIR": str(self.top),
            "GH_STATE": str(self.top), "GIT_ALLOW_PROTOCOL": "file",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@b",
            "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@b"}
        self.review({})
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(self.origin))
        self.commit("base")
        self.git("push", "-q", "origin", "main")

    def program(self, name: str, *command: str) -> None:
        path = self.top / "bin" / name
        path.write_text(f'#!/bin/sh\nexec {shlex.join(command)} "$@"\n')
        path.chmod(0o755)

    def git(self, *args: str, cwd: pathlib.Path | None = None) -> str:
        return subprocess.run(
            ["git", *args], cwd=cwd or self.work, env=self.env, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True).stdout.strip()

    def commit(self, name: str) -> None:
        (self.work / name).write_text(f"{name}\n")
        self.git("add", name)
        self.git("commit", "-qm", f"feat: {name}")

    def tip(self, ref: str) -> str:
        return self.git("rev-parse", ref)

    def pushed(self, branch: str) -> str:
        """The commit `branch` has on the remote."""
        return self.git("rev-parse", f"refs/heads/{branch}", cwd=self.origin)

    def log(self, commits: str, form: str = "%s") -> list[str]:
        """These commits of the clone, the newest first."""
        return self.git("log", f"--format={form}", commits).splitlines()

    def others_commit(self, branch: str) -> str:
        """A commit of someone else on top of `branch`, not yet pushed."""
        return self.git("commit-tree", f"{branch}^{{tree}}", "-p", branch,
                        "-m", "fix: theirs", cwd=self.origin)

    def others_push(self, branch: str) -> str:
        sha = self.others_commit(branch)
        self.git("update-ref", f"refs/heads/{branch}", sha, cwd=self.origin)
        return sha

    def review(self, statuses: dict[str, str]) -> None:
        """Give each PR a review record with one row of this status."""
        (self.top / "replies.json").write_text(json.dumps({
            f"repos/o/r/issues/{pr}/comments": [
                {"body": RECORD.format(status)}]
            for pr, status in statuses.items()}))

    def comments(self) -> list[list[str]]:
        """[PR, body] of each comment posted."""
        posted = self.top / "comments"
        lines = posted.read_text().splitlines() if posted.exists() else []
        return [json.loads(line) for line in lines]

    def run_script(self) -> subprocess.CompletedProcess[str]:
        """Run `script` with `args`."""
        return self.run_command(
            "bash", str(self.skills / self.script), *self.args)

    def run_command(self, *command: str) -> subprocess.CompletedProcess[str]:
        """Run a command in the clone. A `gh` call with no reply fails the
        test, whatever the command makes of it."""
        done = subprocess.run(
            command, cwd=self.work, env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            timeout=60)
        unknown = self.top / "unknown"
        if unknown.exists():
            raise AssertionError(f"no reply declared for {unknown.read_text()}")
        return done

    def assert_kept(self, sha: str, ref: str,
                    cwd: pathlib.Path | None = None) -> None:
        """`ref`, in the clone or in the repository `cwd`, holds `sha`."""
        found = subprocess.run(
            ["git", "merge-base", "--is-ancestor", sha, ref],
            cwd=cwd or self.work, env=self.env, stderr=subprocess.DEVNULL)
        self.assertEqual(found.returncode, 0, f"work lost from {ref}")

    def assert_guards(self, scenario: Callable[[], None], part: str,
                      weaker: str = "") -> None:
        """`scenario` loses work once `part` of the script is `weaker`."""
        # A copy of all the skills, where the script finds the others.
        self.skills = self.top / "plugin/skills"
        shutil.copytree(SKILLS.parent, self.skills.parent,
                        ignore=shutil.ignore_patterns("__pycache__", "evals"))
        script = self.skills / self.script
        text = script.read_text()
        self.assertEqual(text.count(part), 1, part)
        script.write_text(text.replace(part, weaker))
        with self.assertRaisesRegex(AssertionError, "work lost"):
            scenario()


def gh(args: list[str]) -> int:
    """The fake `gh`: comments are kept, `gh stack push` pushes the branches
    listed in the file `stack`, and `FakeGitHub` answers the rest."""
    state = pathlib.Path(os.environ["GH_STATE"])
    if args == ["stack", "push"]:
        stack = (state / "stack").read_text().split()
        head = subprocess.run(["git", "branch", "--show-current"],
                              stdout=subprocess.PIPE, text=True).stdout
        if head.strip() not in stack:
            print("not on a branch of a stack", file=sys.stderr)
            return 1
        # With no lease: the script has to keep others' commits safe itself.
        return subprocess.run(["git", "push", "-q", "--force", "origin",
                               *stack]).returncode
    posts = re.fullmatch(r"api repos/o/r/issues/(\d+)/comments (-[fF]) body=(.*)",
                         " ".join(args), re.S)
    if posts:
        pr, flag, body = posts.groups()
        if flag == "-F" and body.startswith("@"):
            body = pathlib.Path(body[1:]).read_text()
        with (state / "comments").open("a") as file:
            file.write(json.dumps([pr, body.strip()]) + "\n")
        return 0
    replies = json.loads((state / "replies.json").read_text())
    fake, answered = FakeGitHub(replies), False
    try:
        done = fake.run(["gh", *args])
        answered = not fake.unknown
    finally:
        if not answered:
            with (state / "unknown").open("a") as file:
                file.write(f"gh {shlex.join(args)}\n")
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


if __name__ == "__main__":
    sys.exit(gh(sys.argv[1:]))
