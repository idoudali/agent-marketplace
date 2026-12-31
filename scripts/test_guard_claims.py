#!/usr/bin/env python3
"""Tests for the claim push guard hook."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HOOK = (pathlib.Path(__file__).resolve().parent.parent
        / "plugins/house-rules/hooks/guard-claims.py")
AGENTS = """# AGENTS.md

## Agent workflow

| Key | Value |
|---|---|
| `Claim ref` | `claim/<n>` |
"""

REFUSED = [
    "git push origin HEAD:refs/heads/claim/5",
    "git push origin abc123:claim/5",
    "git push origin claim/5",
    "git push --delete origin claim/5",
    "git push origin -d claim/5",
    "git push origin :claim/5",
    "git push origin +HEAD:claim/5",
    "git -C /repo -c a.b=c push origin claim/5",
    "GIT_SSH_COMMAND='ssh -i k' env X=1 git push -u origin claim/5",
    "timeout 60 /usr/bin/git push origin main claim/5",
    "cd /repo && git push -o ci.skip origin claim/5 2>&1 | tail -1",
    "sha=$(git rev-parse HEAD)\ngit push origin $sha:claim/5",
    'out="$(git push origin claim/5 2>&1)"',
    "if true; then git push origin claim/5; fi",
    "git push \\\n  --force-with-lease=claim/5: origin x:claim/5",
    "echo see o/r#37 && git push origin claim/5",
    "echo ${x#y}; git push origin claim/5",
    "git push origin $(git commit-tree t -p h -m x):refs/heads/claim/5",
    'git push origin "$(git commit-tree t -m "claim #5 by a $(date)")"'
    ":refs/heads/claim/5",
]
ALLOWED = [
    "git push origin HEAD",
    "git push origin claude/5-claim",
    "git push origin claim/5:main",
    "git push origin claim/x",
    "git push origin -o claim/5 main",
    "git fetch origin claim/5",
    'git commit -m "docs: never git push origin claim/5 by hand"',
    'grep -rn "git push origin claim/5" .',
    "echo git push origin claim/5",
    "cat > f <<'EOF'\ngit push origin claim/5\nEOF",
    "git commit -m \"$(cat <<'EOF'\ngit push origin claim/5\nEOF\n)\"",
    "ls # git push origin claim/5",
    "python3 claim.py --ref 'claim/<n>' claim 5",
    "git push origin 'claim/5",
    "cat <<\\EOF\ngit push origin claim/5\nEOF",
    "cat <<'END-X'\nEND\ngit push origin claim/5\nEND-X",
]


class GuardClaimsTest(unittest.TestCase):
    def run_hook(self, command, agents=AGENTS, event=None):
        with tempfile.TemporaryDirectory() as project:
            if agents is not None:
                (pathlib.Path(project) / "AGENTS.md").write_text(agents)
            data = event if event is not None else json.dumps(
                {"tool_name": "Bash", "cwd": project,
                 "tool_input": {"command": command}})
            env = {k: v for k, v in os.environ.items()
                   if k != "CLAUDE_PROJECT_DIR"}
            return subprocess.run([sys.executable, str(HOOK)], input=data,
                                  text=True, capture_output=True, env=env)

    def test_refuses_a_push_to_a_claim_ref(self):
        """Every way of writing or deleting a claim ref by push exits 2."""
        for command in REFUSED:
            with self.subTest(command):
                self.assertEqual(self.run_hook(command).returncode, 2)

    def test_allows_other_commands(self):
        """Other pushes, and text that only mentions a claim push, pass."""
        for command in ALLOWED:
            with self.subTest(command):
                self.assertEqual(self.run_hook(command).returncode, 0)

    def test_message_names_the_claim_command(self):
        """The refusal gives claim.py with the repo's pattern and issue."""
        err = self.run_hook("git push origin :claim/5").stderr
        self.assertIn("claim.py --ref 'claim/<n>'", err)
        self.assertIn("release 5", err)

    def test_follows_the_projects_pattern(self):
        """Another `Claim ref` guards its own refs only."""
        agents = AGENTS.replace("claim/<n>", "refs/heads/lock/<n>")
        for command, code in (("git push origin lock/5", 2),
                              ("git push origin claim/5", 0)):
            with self.subTest(command):
                self.assertEqual(
                    self.run_hook(command, agents).returncode, code)

    def test_no_claim_ref_no_guard(self):
        """No AGENTS.md, no row, an unset row or a row outside "Agent
        workflow": every push passes."""
        for agents in (None, "# x\n",
                       AGENTS.replace("`claim/<n>`", "unset"),
                       AGENTS.replace("## Agent workflow", "## Other")):
            with self.subTest(agents):
                self.assertEqual(self.run_hook(
                    "git push origin claim/5", agents).returncode, 0)

    def test_follows_the_cwd_when_the_project_sets_no_pattern(self):
        """A session started above its checkouts is guarded by the pattern of
        the folder it works in."""
        with tempfile.TemporaryDirectory() as parent:
            repo = pathlib.Path(parent) / "repo"
            repo.mkdir()
            (repo / "AGENTS.md").write_text(AGENTS)
            event = json.dumps({"cwd": str(repo), "tool_input": {
                "command": "git push origin claim/5"}})
            env = {**os.environ, "CLAUDE_PROJECT_DIR": parent}
            done = subprocess.run([sys.executable, str(HOOK)], input=event,
                                  text=True, capture_output=True, env=env)
        self.assertEqual(done.returncode, 2)

    def test_own_error_lets_the_call_through(self):
        """Input the hook cannot read does not block."""
        for event in ("not json", "[]", '{"tool_input": {"command": 3}}'):
            with self.subTest(event):
                self.assertEqual(
                    self.run_hook("", event=event).returncode, 0)


if __name__ == "__main__":
    unittest.main()
