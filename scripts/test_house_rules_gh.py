#!/usr/bin/env python3
"""Tests for the house-rules plugin's gh wrapper and the rule it backs.

- bin/gh (the wrapper) keeps gh's output and exit code, passes gh's stderr
  on as gh writes it, adds one stderr line on a rate-limit failure, with the
  reset time when the refused response's headers are in the output, and one
  stderr line when the same read repeats past its threshold in a session. It
  never blocks or retries a call.
- It chains with the learner plugin's gh shim in either order on PATH: the
  real gh runs once, and the learner shim still refuses an approving review.
- hooks/gh-wrapper-path.sh (SessionStart) puts the wrapper first on the Bash
  tool's PATH once and names the session for the wrapper's poll count.
- rules.md carries the rule, in the part that applies in every repo."""
import json
import os
import pathlib
import select
import subprocess
import tempfile
import unittest

from learner_bash3 import BASH3, SKIP_REASON

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins/house-rules"
WRAPPER_DIR = PLUGIN / "bin"
PATH_HOOK = PLUGIN / "hooks/gh-wrapper-path.sh"
LEARNER = ROOT / "plugins/learner"
LEARNER_DIR = LEARNER / "bin"

# A fake gh: counts its runs, echoes stdin when asked, and prints, waits and
# exits as the test sets.
FAKE_GH = """#!/usr/bin/env bash
echo run >>"$GH_CALLS"
[ -z "${FAKE_STDIN:-}" ] || cat
[ -z "${FAKE_FD3:-}" ] || cat <&3
printf '%s' "${FAKE_OUT:-}"
printf '%s' "${FAKE_ERR:-}" >&2
[ -z "${FAKE_WAIT:-}" ] || read -r _
exit "${FAKE_EXIT:-0}"
"""
# learner 0.1.0's way of finding the next gh: the first one on PATH that is
# not a script sourcing approval-rule.sh.
OLD_LEARNER_SHIM = """#!/usr/bin/env bash
# sources ../hooks/approval-rule.sh
while IFS= read -r candidate; do
  head -c 2 -- "$candidate" | grep -q '^#!' &&
    grep -q 'approval-rule\\.sh' -- "$candidate" && continue
  exec "$candidate" "$@"
done < <(type -ap gh)
exit 127
"""
GRAPHQL_LIMIT = "GraphQL: API rate limit already exceeded for user ID 1.\n"
REST_LIMIT = "gh: API rate limit exceeded for user ID 1. (HTTP 403)\n"
# 2026-12-19 11:25:00 UTC
RESET = 1797679500
INCLUDED = (f"HTTP/2.0 403 Forbidden\r\nX-Ratelimit-Remaining: 0\r\n"
            f"X-Ratelimit-Reset: {RESET}\r\n\r\n"
            '{"message":"API rate limit exceeded for user ID 1."}')


class Workdir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)
        realbin = self.work / "realbin"
        realbin.mkdir()
        (realbin / "gh").write_text(FAKE_GH)
        (realbin / "gh").chmod(0o755)
        self.calls = self.work / "gh-calls"
        self.tmpdir = self.work / "tmp"
        self.tmpdir.mkdir()
        self.path = [str(WRAPPER_DIR), str(realbin)]

    def run_gh(self, *args, stdin="", argv=("gh",), **extra_env):
        env = dict(os.environ, GH_CALLS=str(self.calls), TMPDIR=str(self.tmpdir),
                   HOUSE_RULES_GH_SESSION="s1",
                   PATH=os.pathsep.join(self.path + [os.environ["PATH"]]))
        env.pop("GH_SHIM_CHAIN", None)
        env.update(extra_env)
        return subprocess.run([*argv, *args], input=stdin, text=True, env=env,
                              capture_output=True)

    def runs(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0


class RateLimitTest(Workdir):
    """A rate-limit failure keeps gh's output and exit code and adds one line."""

    def assert_kept(self, result, out, err, code):
        self.assertEqual(result.returncode, code)
        # Text mode reads gh's \r\n header lines as \n.
        self.assertEqual(result.stdout, out.replace("\r\n", "\n"))
        self.assertTrue(result.stderr.startswith(err), result.stderr)

    def added(self, result, err):
        return result.stderr[len(err):].splitlines()

    def test_graphql_limit_says_the_reset_is_unknown(self):
        result = self.run_gh("pr", "view", "5", FAKE_ERR=GRAPHQL_LIMIT,
                             FAKE_EXIT="1")
        self.assert_kept(result, "", GRAPHQL_LIMIT, 1)
        [line] = self.added(result, GRAPHQL_LIMIT)
        self.assertIn("rate limit", line)
        self.assertIn("unknown", line)
        self.assertIn("gh api rate_limit", line)
        self.assertIn("don't retry", line)
        self.assertEqual(self.runs(), 1)

    def test_rest_limit_reads_the_reset_from_included_headers(self):
        result = self.run_gh("api", "-i", "repos/o/r/pulls/5", FAKE_OUT=INCLUDED,
                             FAKE_ERR=REST_LIMIT, FAKE_EXIT="1")
        self.assert_kept(result, INCLUDED, REST_LIMIT, 1)
        [line] = self.added(result, REST_LIMIT)
        self.assertIn("11:25", line)
        self.assertIn("UTC", line)
        self.assertNotIn("unknown", line)
        self.assertIn("don't retry", line)

    def test_secondary_limit_counts_too(self):
        err = "gh: You have exceeded a secondary rate limit. (HTTP 429)\n"
        result = self.run_gh("api", "repos/o/r/issues", FAKE_ERR=err,
                             FAKE_EXIT="1")
        self.assert_kept(result, "", err, 1)
        self.assertEqual(len(self.added(result, err)), 1)

    def test_success_adds_nothing(self):
        result = self.run_gh("pr", "view", "5", FAKE_OUT="title\n",
                             FAKE_ERR="note\n")
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, "title\n", "note\n"))

    def test_other_failures_add_nothing(self):
        err = "gh: Not Found (HTTP 404)\n"
        result = self.run_gh("api", "repos/o/r/pulls/9", FAKE_ERR=err,
                             FAKE_EXIT="1")
        self.assertEqual((result.returncode, result.stderr), (1, err))

    def test_passes_stdin_through(self):
        result = self.run_gh("api", "repos/o/r/issues/1/comments", "--input",
                             "-", stdin='{"body":"x"}', FAKE_STDIN="1")
        self.assertEqual(result.stdout, '{"body":"x"}')

    def test_passes_the_callers_fd_3_through(self):
        # gh api --input /dev/fd/3 3<file reads the caller's fd 3.
        result = self.run_gh("api", "repos/o/r/issues/1/comments", "--input",
                             "/dev/fd/3", FAKE_FD3="1",
                             argv=("bash", "-c", 'gh "$@" 3<<<fd3', "bash"))
        self.assertEqual(result.stdout, "fd3\n")


class StreamTest(Workdir):
    """gh's output reaches the caller as gh writes it, not when gh exits: a
    one-time code gh prints and then waits on shows while it waits."""

    def test_a_line_gh_waits_on_shows_before_gh_exits(self):
        env = dict(os.environ, GH_CALLS=str(self.calls), TMPDIR=str(self.tmpdir),
                   PATH=os.pathsep.join(self.path + [os.environ["PATH"]]),
                   FAKE_OUT="{}\n", FAKE_ERR="code: ABCD-1234\n", FAKE_WAIT="1")
        env.pop("GH_SHIM_CHAIN", None)
        for args in (["auth", "login", "--web"], ["api", "-i", "user"]):
            with self.subTest(args), subprocess.Popen(
                    ["gh", *args], env=env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                assert proc.stderr and proc.stdout
                ready, _, _ = select.select([proc.stderr], [], [], 5)
                early = os.read(proc.stderr.fileno(), 1024) if ready else b""
                ready, _, _ = select.select([proc.stdout], [], [], 5)
                early_out = os.read(proc.stdout.fileno(), 1024) if ready else b""
                running = proc.poll() is None
                _, rest = proc.communicate()  # closes stdin, so gh exits
                self.assertEqual(early, b"code: ABCD-1234\n")
                self.assertEqual(early_out, b"{}\n")
                self.assertTrue(running)
                self.assertEqual(rest, b"")
                self.assertEqual(proc.returncode, 0)


class PollTest(Workdir):
    """The same read past the threshold (3 runs in 5 minutes) warns once."""

    def test_the_fourth_read_warns_once_and_still_runs(self):
        stderrs = [self.run_gh("pr", "view", "5", FAKE_EXIT="3").stderr
                   for _ in range(6)]
        self.assertEqual(stderrs[:3], ["", "", ""])
        self.assertIn("poll", stderrs[3])
        self.assertEqual(len(stderrs[3].splitlines()), 1)
        self.assertEqual(stderrs[4:], ["", ""])
        self.assertEqual(self.runs(), 6)
        self.assertEqual(self.run_gh("pr", "view", "5", FAKE_EXIT="3").returncode, 3)

    def test_counts_rest_reads(self):
        stderrs = [self.run_gh("api", "repos/o/r/pulls/5").stderr for _ in range(4)]
        self.assertIn("poll", stderrs[3])

    def test_writes_and_other_reads_do_not_count(self):
        for args in (["api", "repos/o/r/issues/1/comments", "-f", "body=x"],
                     ["api", "-X", "PATCH", "repos/o/r/pulls/5"],
                     ["pr", "comment", "5", "-b", "x"]):
            stderrs = [self.run_gh(*args).stderr for _ in range(5)]
            self.assertEqual(stderrs, [""] * 5, args)
        for n in range(5):
            self.assertEqual(self.run_gh("pr", "view", str(n)).stderr, "")

    def test_each_session_counts_its_own_reads(self):
        for _ in range(3):
            self.run_gh("pr", "view", "5")
        self.assertEqual(self.run_gh("pr", "view", "5",
                                     HOUSE_RULES_GH_SESSION="s2").stderr, "")
        self.assertIn("poll", self.run_gh("pr", "view", "5").stderr)

    def test_keeps_its_state_under_tmpdir(self):
        self.run_gh("pr", "view", "5")
        self.assertTrue(any(self.tmpdir.iterdir()))


class ChainTest(Workdir):
    """With house-rules, learner or both on PATH, the real gh runs once."""

    LAYOUTS = {
        "house-rules alone": [WRAPPER_DIR],
        "learner alone": [LEARNER_DIR],
        "house-rules first": [WRAPPER_DIR, LEARNER_DIR],
        "learner first": [LEARNER_DIR, WRAPPER_DIR],
    }

    def use(self, dirs):
        self.path = [str(d) for d in dirs] + [self.path[-1]]

    def test_runs_the_real_gh_once(self):
        for name, dirs in self.LAYOUTS.items():
            with self.subTest(name):
                self.calls.unlink(missing_ok=True)
                self.use(dirs)
                self.assertEqual(self.run_gh("--version").returncode, 0)
                self.assertEqual(self.runs(), 1)

    def test_learner_still_refuses_an_approving_review(self):
        for name, dirs in self.LAYOUTS.items():
            if LEARNER_DIR not in dirs:
                continue
            with self.subTest(name):
                self.calls.unlink(missing_ok=True)
                self.use(dirs)
                result = self.run_gh("pr", "review", "5", "--approve")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Blocked", result.stderr)
                self.assertEqual(self.runs(), 0)

    def test_rate_limit_line_comes_through_learner(self):
        self.use([LEARNER_DIR, WRAPPER_DIR])
        result = self.run_gh("pr", "view", "5", FAKE_ERR=GRAPHQL_LIMIT,
                             FAKE_EXIT="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown", result.stderr)

    def test_an_older_learner_shim_without_the_marker(self):
        """learner 0.1.0's shim skips only scripts that name approval-rule.sh,
        so it hands the call back to the wrapper, which still runs once in
        either order."""
        old = self.work / "old-learner"
        old.mkdir()
        (old / "gh").write_text(OLD_LEARNER_SHIM)
        (old / "gh").chmod(0o755)
        for dirs in ([WRAPPER_DIR, old], [old, WRAPPER_DIR]):
            with self.subTest([d.name for d in dirs]):
                self.calls.unlink(missing_ok=True)
                self.use(dirs)
                result = self.run_gh("pr", "view", "5", FAKE_ERR=GRAPHQL_LIMIT,
                                     FAKE_EXIT="1")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr.count("gh (house-rules)"), 1)
                self.assertEqual(self.runs(), 1)

    def test_both_shims_read_the_marker_the_same_way(self):
        """The plugins install apart, so each shim has its own copy of
        shim_kind; a change to one must reach the other."""
        def body(path):
            text = path.read_text()
            start = text.index("shim_kind() {")
            return text[start:text.index("\n}\n", start)]
        self.assertEqual(body(WRAPPER_DIR / "gh"), body(LEARNER_DIR / "gh"))


@unittest.skipUnless(BASH3, SKIP_REASON)
class RealBash3Test(Workdir):
    """The wrapper is on PATH in every repo, macOS's bash 3.2 included."""

    def test_runs_and_adds_the_line_under_bash_3(self):
        self.path = self.path[1:]
        result = self.run_gh("pr", "view", "5", argv=(BASH3, str(WRAPPER_DIR / "gh")),
                             FAKE_ERR=GRAPHQL_LIMIT, FAKE_EXIT="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown", result.stderr)
        self.assertEqual(self.runs(), 1)


class PathHookTest(unittest.TestCase):
    """The SessionStart hook that puts the wrapper on the Bash tool's PATH."""

    def source(self, env_file, expr):
        return subprocess.run(
            ["bash", "-c", f'source "$1" && printf %s "{expr}"', "_", str(env_file)],
            check=True, capture_output=True, text=True).stdout

    def test_puts_the_wrapper_first_once_and_names_the_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = pathlib.Path(tmp) / "claude-env"
            for session in ("s-1", "s-2"):  # a session that starts, then clears
                subprocess.run(["bash", str(PATH_HOOK)], check=True,
                               input=json.dumps({"session_id": session}), text=True,
                               env=dict(os.environ, CLAUDE_ENV_FILE=str(env_file)))
            path = self.source(env_file, "$PATH").split(":")
            session = self.source(env_file, "$HOUSE_RULES_GH_SESSION")
        self.assertEqual(path[0], str(WRAPPER_DIR))
        self.assertEqual(path.count(str(WRAPPER_DIR)), 1)
        self.assertEqual(session, "s-2")

    def test_does_nothing_outside_claude_code(self):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_ENV_FILE"}
        subprocess.run(["bash", str(PATH_HOOK)], check=True, env=env, input="")

    def test_runs_at_every_session_start(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        self.assertTrue(any("gh-wrapper-path.sh" in hook["command"]
                            and "matcher" not in entry
                            for entry in hooks["SessionStart"]
                            for hook in entry["hooks"]))


class RuleTest(unittest.TestCase):
    """The rule applies in every repo, and session start prints it."""

    def test_rule_is_in_the_every_repo_part_and_printed(self):
        rules = (PLUGIN / "hooks/rules.md").read_text()
        every_repo = rules.split("The rules below apply only")[0]
        for text in ("gh api repos/", "gh pr view", "gh project item-list",
                     "poll", "rate-limit", "gh api rate_limit"):
            self.assertIn(text, every_repo, text)
        printed = subprocess.run(["bash", str(PLUGIN / "hooks/session-start.sh")],
                                 check=True, capture_output=True, text=True).stdout
        self.assertIn("gh api rate_limit", printed)


if __name__ == "__main__":
    unittest.main()
