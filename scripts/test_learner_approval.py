#!/usr/bin/env python3
"""Tests for the learner plugin's approval guard: an agent never posts an
approving PR review, and every other gh call goes through unchanged.

- hooks/guard-approval.sh (PreToolUse) refuses an approving Bash command or
  GitHub MCP call from its text, and passes a COMMENT review.
- bin/gh (the shim) refuses an approving `gh pr review` or `gh api` call
  from its real arguments, files and stdin without running gh, and runs the
  real gh with the same arguments and stdin otherwise.
- hooks/gh-shim-path.sh (SessionStart) puts the shim first on the Bash
  tool's PATH through CLAUDE_ENV_FILE, once however often it runs.
These stay on in every repo, with or without .claude/learner-paths."""
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from learner_bash3 import BASH3, SKIP_REASON

PLUGIN = pathlib.Path(__file__).resolve().parent.parent / "plugins/learner"
HOOK = PLUGIN / "hooks/guard-approval.sh"
SHIM_DIR = PLUGIN / "bin"
PATH_HOOK = PLUGIN / "hooks/gh-shim-path.sh"
APPROVE_GRAPHQL = ('mutation{addPullRequestReview(input:{pullRequestId:"X",'
                   'event:APPROVE}){clientMutationId}}')
APPROVE_BY_VARIABLE = ('mutation($e:PullRequestReviewEvent!){addPullRequestReview('
                       'input:{pullRequestId:"X",event:$e}){clientMutationId}}')
# Test-only override of the bash version the hook and shim check
# (`major.minor`), so the tests need no bash 3.2 binary: see
# hooks/require-bash.sh.
BASH_OVERRIDE = "LEARNER_TEST_BASH_VERSION"
FAKE_GH = '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >"$GH_ARGS"\ncat >"$GH_STDIN"\n'


class Workdir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)
        for name, text in {
                "approve.json": '{"event":"APPROVE","body":"x"}',
                "comment.json": '{"event":"COMMENT","body":"x"}',
                "approve.graphql": APPROVE_GRAPHQL,
                "approve-vars.json": json.dumps({
                    "query": APPROVE_BY_VARIABLE, "variables": {"e": "APPROVE"}}),
                "comment.graphql": APPROVE_GRAPHQL.replace("APPROVE", "COMMENT"),
        }.items():
            (self.work / name).write_text(text)

    def file(self, name):
        return str(self.work / name)


class ApprovalHookTest(Workdir):
    """The PreToolUse hook, fed the tool input Claude Code sends."""

    def run_hook(self, tool, tool_input):
        event = json.dumps({"tool_name": tool, "tool_input": tool_input})
        return subprocess.run(["bash", str(HOOK)], input=event, text=True,
                              capture_output=True).returncode

    def bash(self, command):
        return self.run_hook("Bash", {"command": command})

    def mcp_review(self, event):
        return self.run_hook(
            "mcp__plugin_github_github__create_pull_request_review",
            {"event": event, "body": "x"})

    def test_refuses_on_bash_older_than_4_3_instead_of_failing_open(self):
        event = json.dumps({"tool_name": "Bash",
                            "tool_input": {"command": "gh pr review 5 -a"}})
        for version in ("3.2", "4.2"):
            result = subprocess.run(
                ["bash", str(HOOK)], input=event, text=True,
                capture_output=True, env=dict(os.environ, **{BASH_OVERRIDE: version}))
            self.assertEqual(result.returncode, 2, version)
            self.assertIn("bash 4.3", result.stderr)

    def test_refuses_gh_pr_review_approve(self):
        for command in ("gh pr review 5 --approve", "gh pr review 5 -a",
                        "gh pr review 42 --approve; echo done"):
            self.assertEqual(self.bash(command), 2, command)

    def test_refuses_gh_api_with_event_approve(self):
        for command in (
                "gh api repos/o/r/pulls/1/reviews -f event=APPROVE",
                "gh api repos/o/r/pulls/1/reviews -f 'event'='APPROVE'",
                "gh api repos/o/r/pulls/1/reviews --input - <<'X'\n"
                '{"event": "APPROVE"}\nX',
                f"gh api graphql -f query='{APPROVE_GRAPHQL}'"):
            self.assertEqual(self.bash(command), 2, command)

    def test_refuses_an_approving_payload_file(self):
        approve = self.file("approve.json")
        for command in (
                f"gh api repos/o/r/pulls/1/reviews --input {approve}",
                f'gh api repos/o/r/pulls/1/reviews --input "{approve}"',
                f"gh api repos/o/r/pulls/1/reviews --input={approve}",
                f"gh api graphql -F query=@{self.file('approve.graphql')}"):
            self.assertEqual(self.bash(command), 2, command)

    def test_refuses_the_mcp_approve_tool(self):
        self.assertEqual(self.mcp_review("APPROVE"), 2)

    def test_refuses_a_lowercase_event(self):
        self.assertEqual(
            self.bash("gh api repos/o/r/pulls/1/reviews -f event=approve"), 2)
        self.assertEqual(self.mcp_review("approve"), 2)

    def test_lets_a_comment_review_through(self):
        for command in (
                "gh pr review 5 --comment -b ok",
                "gh pr review 5 --comment -b 'would not --approve yet'",
                "gh pr review 5 --comment -b ok && ls -a",
                "gh api repos/o/r/pulls/1/reviews -f event=COMMENT",
                "gh api repos/o/r/pulls/1/reviews --input - <<'X'\n"
                '{"event": "COMMENT"}\nX',
                f'gh api repos/o/r/pulls/1/reviews --input "{self.file("comment.json")}"',
                f"gh api graphql -F query=@{self.file('comment.graphql')}",
                "ls -a"):
            self.assertEqual(self.bash(command), 0, command)
        self.assertEqual(self.mcp_review("COMMENT"), 0)

    def test_leaves_a_file_in_a_variable_to_the_shim(self):
        approve = self.file("approve.json")
        self.assertEqual(self.bash(
            f'f={approve}; gh api repos/o/r/pulls/1/reviews --input "$f"'), 0)
        self.assertEqual(self.bash(
            f'f={self.file("approve.graphql")}; gh api graphql -F query=@"$f"'), 0)

    def test_matcher_covers_bash_and_every_github_mcp_naming(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        [matcher] = [entry["matcher"] for entry in hooks["PreToolUse"]
                     if "guard-approval.sh" in entry["hooks"][0]["command"]]
        for tool in ("Bash", "mcp__github__create_pull_request_review",
                     "mcp__plugin_github_github__create_pull_request_review",
                     "mcp__claude_ai_GitHub__create_pull_request_review",
                     "mcp__GITHUB__create_pull_request_review"):
            self.assertTrue(re.fullmatch(matcher, tool), tool)
        self.assertFalse(re.fullmatch(matcher, "mcp__claude_ai_Gmail__send"))


class ShimTest(Workdir):
    """The gh shim, in front of a fake gh that records what it got."""

    def setUp(self):
        super().setUp()
        realbin = self.work / "realbin"
        realbin.mkdir()
        (realbin / "gh").write_text(FAKE_GH)
        (realbin / "gh").chmod(0o755)
        self.args = self.work / "gh-args"
        self.stdin = self.work / "gh-stdin"
        self.path = [str(SHIM_DIR), str(realbin)]

    def run_gh(self, *args, stdin="", cwd=None, **extra_env):
        for recorded in (self.args, self.stdin):
            recorded.unlink(missing_ok=True)
        env = dict(os.environ, GH_ARGS=str(self.args), GH_STDIN=str(self.stdin),
                   PATH=os.pathsep.join(self.path + [os.environ["PATH"]]),
                   **extra_env)
        return subprocess.run(["gh", *args], input=stdin, text=True, env=env,
                              cwd=cwd, capture_output=True)

    def gh(self, *args, **kwargs):
        return self.run_gh(*args, **kwargs).returncode

    def test_refuses_on_bash_older_than_4_3_without_running_gh(self):
        for version in ("3.2", "4.2"):
            result = self.run_gh("pr", "list", **{BASH_OVERRIDE: version})
            self.assertEqual(result.returncode, 2, version)
            self.assertIn("bash 4.3", result.stderr)
            self.assertFalse(self.args.exists(), "ran the real gh")

    def test_runs_gh_on_bash_4_3_and_later(self):
        self.assertEqual(self.run_gh("pr", "list", **{BASH_OVERRIDE: "4.3"}).returncode, 0)

    def assert_refused(self, *args, **kwargs):
        self.assertNotEqual(self.gh(*args, **kwargs), 0, args)
        self.assertFalse(self.args.exists(), f"{args} ran the real gh")

    def assert_passed(self, *args, **kwargs):
        self.assertEqual(self.gh(*args, **kwargs), 0, args)
        self.assertEqual(self.args.read_text(), " ".join(args) + "\n")

    def test_refuses_an_approving_pr_review(self):
        for flags in (["--approve"], ["-a"], ["-ca"], ["--approve=true"]):
            self.assert_refused("pr", "review", "5", *flags)

    def test_refuses_an_approving_api_call(self):
        reviews = "repos/o/r/pulls/1/reviews"
        self.assert_refused("api", reviews, "-f", "event=APPROVE")
        self.assert_refused("api", reviews, "-fevent=APPROVE")
        self.assert_refused("api", reviews, "--raw-field=event=APPROVE")
        self.assert_refused("api", reviews, "--input", self.file("approve.json"))
        self.assert_refused("api", "graphql", "-F",
                            "query=@" + self.file("approve.graphql"))
        self.assert_refused("api", reviews, "--input", "approve.json",
                            cwd=self.work)
        self.assert_refused("api", reviews, "--input", "-",
                            stdin='{"event": "APPROVE"}')

    def test_refuses_a_review_after_a_repo_flag(self):
        for args in (["-R", "o/r", "pr", "review"], ["pr", "-R", "o/r", "review"],
                     ["--repo=o/r", "pr", "review"],
                     ["pr", "--repo", "o/r", "review"],
                     ["pr", "-b", "x", "review"], ["pr", "--body", "x", "review"]):
            self.assert_refused(*args, "5", "--approve")
        self.assert_passed("-R", "o/r", "pr", "review", "5", "--comment",
                           "-b", "ok")

    def test_refuses_graphql_by_any_endpoint_spelling(self):
        for endpoint in ("/graphql", "https://api.github.com/graphql"):
            self.assert_refused("api", endpoint, "-F",
                                "query=@" + self.file("approve.graphql"))

    def test_refuses_an_approving_graphql_variable(self):
        query = "query=" + APPROVE_BY_VARIABLE
        self.assert_refused("api", "graphql", "-f", query, "-f", "e=APPROVE")
        self.assert_refused("api", "graphql", "--input",
                            self.file("approve-vars.json"))
        self.assert_passed("api", "graphql", "-f", query, "-f", "e=COMMENT")

    def test_refuses_a_lowercase_event(self):
        self.assert_refused("api", "repos/o/r/pulls/1/reviews", "-f",
                            "event=approve")

    def test_passes_everything_else_unchanged(self):
        reviews = "repos/o/r/pulls/1/reviews"
        self.assert_passed("pr", "review", "5", "--comment", "-b",
                           "would not --approve yet")
        self.assert_passed("pr", "review", "5", "-c", "-b", "-a")
        self.assert_passed("pr", "review", "5", "-c", "--body", "-a")
        self.assert_passed("pr", "review", "5", "-c", "-bagree")
        self.assert_passed("pr", "review", "5", "-c", "--approve=false")
        self.assert_passed("api", reviews, "-f", "event=COMMENT")
        self.assert_passed("api", "graphql", "-F",
                           "query=@" + self.file("comment.graphql"))
        self.assert_passed("issue", "list", "--label", "bug")

    def test_hands_the_real_gh_the_stdin_it_read(self):
        comment = '{"event": "COMMENT"}'
        self.assert_passed("api", "repos/o/r/pulls/1/reviews", "--input", "-",
                           stdin=comment)
        self.assertEqual(self.stdin.read_text(), comment)

    def test_leaves_a_call_that_cannot_review_alone(self):
        approve = '{"event": "APPROVE"}'
        self.assert_passed("api", "repos/o/r/issues/1/comments", "--input",
                           "-", stdin=approve)
        self.assertEqual(self.stdin.read_text(), approve)

    def test_skips_another_copy_of_the_shim_on_path(self):
        other = self.work / "other"
        for part in ("bin", "hooks"):
            shutil.copytree(PLUGIN / part, other / part)
        self.path.insert(1, str(other / "bin"))
        self.assert_passed("issue", "list")


@unittest.skipUnless(BASH3, SKIP_REASON)
class RealBash3Test(unittest.TestCase):
    """The approval hook and the shim, run by a real bash 3.x with no
    override: each must refuse with exit 2 before any bash 4 line runs."""

    def run_script(self, script, *args, **kwargs):
        env = {k: v for k, v in os.environ.items() if k != BASH_OVERRIDE}
        return subprocess.run([BASH3, str(script), *args], text=True,
                              capture_output=True, env=env, **kwargs)

    def check(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("bash 4.3", result.stderr)

    def test_the_approval_hook_refuses(self):
        self.check(self.run_script(HOOK, input=json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": "gh pr review 5 -a"}})))

    def test_the_shim_refuses(self):
        self.check(self.run_script(SHIM_DIR / "gh", "pr", "list"))


class ShimPathTest(unittest.TestCase):
    """The SessionStart hook that puts the shim on the Bash tool's PATH."""

    def test_puts_the_shim_first_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = pathlib.Path(tmp) / "claude-env"
            for _ in range(2):  # a session that starts, then resumes
                subprocess.run(["bash", str(PATH_HOOK)], check=True,
                               env=dict(os.environ, CLAUDE_ENV_FILE=str(env_file)))
            path = subprocess.run(
                ["bash", "-c", 'source "$1" && printf %s "$PATH"', "_",
                 str(env_file)], check=True, capture_output=True,
                text=True).stdout.split(":")
        self.assertEqual(path[0], str(SHIM_DIR))
        self.assertEqual(path.count(str(SHIM_DIR)), 1)

    def test_does_nothing_outside_claude_code(self):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_ENV_FILE"}
        subprocess.run(["bash", str(PATH_HOOK)], check=True, env=env)

    def test_runs_at_every_session_start(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        self.assertTrue(any("gh-shim-path.sh" in hook["command"]
                            and "matcher" not in entry
                            for entry in hooks["SessionStart"]
                            for hook in entry["hooks"]))


if __name__ == "__main__":
    unittest.main()
