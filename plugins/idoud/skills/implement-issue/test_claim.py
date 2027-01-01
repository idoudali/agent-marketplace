"""Tests for claim.py against a local bare repo and three clones of it:
real `git`, no network. Each clone stands for one agent's machine."""
import contextlib
import datetime
import io
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import claim  # noqa: E402
from idoud import claims, git as shared_git  # noqa: E402

UTC = datetime.timezone.utc
# A git hook (pre-commit) exports these for the outer repo; the temporary
# repos must not inherit them.
for name in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE"):
    os.environ.pop(name, None)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


class Remote(unittest.TestCase):
    """A bare `origin` with one commit on `main`, cloned as `a`, `b`, `c`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.origin = root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.clones = {}
        for name in ("a", "b", "c"):
            path = root / name
            git(root, "clone", "-q", str(self.origin), str(path))
            git(path, "config", "user.name", name)
            git(path, "config", "user.email", f"{name}@example.com")
            self.clones[name] = path
        a = self.clones["a"]
        (a / "README.md").write_text("hello\n")
        git(a, "add", "README.md")
        git(a, "commit", "-q", "-m", "init")
        git(a, "push", "-q", "origin", "HEAD:main")

    def tearDown(self):
        self.tmp.cleanup()

    def run_claim(self, clone, *args):
        """(exit code, stdout) of `claim.py -C <clone> <args>`."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = claim.main(["-C", str(self.clones[clone]), *args])
        return code, out.getvalue()

    def remote_sha(self, n):
        """The sha `refs/heads/claim/<n>` holds on origin, or ''."""
        return git(self.origin, "for-each-ref", "--format=%(objectname)",
                   f"refs/heads/claim/{n}")

    def remote_message(self, n):
        return git(self.origin, "log", "-1", "--format=%B",
                   f"refs/heads/claim/{n}")


class ClaimTest(Remote):
    def test_first_claim_wins_and_second_is_rejected(self):
        """The first claimant gets exit 0 and the ref; the second gets 3."""
        self.assertEqual(self.run_claim("a", "claim", "7", "--agent", "a@m1")[0],
                         claim.OK)
        self.assertEqual(self.run_claim("b", "claim", "7", "--agent", "b@m2")[0],
                         claim.TAKEN)
        self.assertIn(" by a@m1 ", self.remote_message(7))

    def test_claim_commit_is_empty_child_of_default_tip(self):
        """The claim commit's parent is main's tip, its tree is main's tree,
        and its message names the issue, agent, UTC time and place."""
        self.run_claim("a", "claim", "7", "--agent", "a@m1", "--where", "wt-7")
        main = git(self.origin, "rev-parse", "main")
        sha = self.remote_sha(7)
        self.assertEqual(git(self.origin, "rev-parse", f"{sha}^"), main)
        self.assertEqual(git(self.origin, "rev-parse", f"{sha}^{{tree}}"),
                         git(self.origin, "rev-parse", "main^{tree}"))
        self.assertRegex(self.remote_message(7),
                         r"^claim #7 by a@m1 \d{4}-\d\d-\d\dT[\d:.]+Z wt-7$")

    def test_same_agent_and_place_still_one_winner(self):
        """Two claims with the same agent ID and place push different
        commits, so the second is rejected rather than "up to date"."""
        args = ("claim", "7", "--agent", "same@m", "--where", "w")
        codes = sorted([self.run_claim("a", *args)[0],
                        self.run_claim("b", *args)[0]])
        self.assertEqual(codes, [claim.OK, claim.TAKEN])

    def test_claims_of_different_issues_both_win(self):
        """A claim locks one issue number only."""
        self.assertEqual(self.run_claim("a", "claim", "1", "--agent", "a@m")[0],
                         claim.OK)
        self.assertEqual(self.run_claim("b", "claim", "2", "--agent", "b@m")[0],
                         claim.OK)


class HeartbeatTest(Remote):
    def test_heartbeat_fast_forwards_the_ref(self):
        """A heartbeat pushes a child of the holder's last claim commit."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        before = self.remote_sha(7)
        self.assertEqual(self.run_claim("a", "heartbeat", "7",
                                        "--agent", "a@m")[0], claim.OK)
        after = self.remote_sha(7)
        self.assertNotEqual(before, after)
        self.assertEqual(git(self.origin, "rev-parse", f"{after}^"), before)

    def test_heartbeat_fails_once_the_claim_was_taken_over(self):
        """A heartbeat after someone else took the ref over exits 4 and
        leaves the taker's commit in place."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        stale = self.remote_sha(7)
        self.run_claim("b", "takeover", "7", "--stale-sha", stale,
                       "--agent", "b@m")
        taken = self.remote_sha(7)
        self.assertEqual(self.run_claim("a", "heartbeat", "7",
                                        "--agent", "a@m")[0], claim.NOT_HOLDER)
        self.assertEqual(self.remote_sha(7), taken)


class ReleaseTest(Remote):
    def test_release_by_non_holder_is_refused(self):
        """A clone that does not hold the claim cannot delete the ref, with
        no sha or with a wrong one."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        self.assertEqual(self.run_claim("b", "release", "7")[0],
                         claim.NOT_HOLDER)
        main = git(self.origin, "rev-parse", "main")
        self.assertEqual(self.run_claim("b", "release", "7", "--sha", main)[0],
                         claim.NOT_HOLDER)
        self.assertTrue(self.remote_sha(7))

    def test_holder_releases_the_ref(self):
        """The holder's release deletes the ref, so the issue can be
        claimed again."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        self.assertEqual(self.run_claim("a", "release", "7")[0], claim.OK)
        self.assertEqual(self.remote_sha(7), "")
        self.assertEqual(self.run_claim("b", "claim", "7", "--agent", "b@m")[0],
                         claim.OK)


class TakeoverTest(Remote):
    def test_two_takers_of_one_stale_claim_one_wins(self):
        """Both takers lease the same stale sha; only the first push holds."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        stale = self.remote_sha(7)
        first = self.run_claim("b", "takeover", "7", "--stale-sha", stale,
                               "--agent", "b@m")[0]
        second = self.run_claim("c", "takeover", "7", "--stale-sha", stale,
                                "--agent", "c@m")[0]
        self.assertEqual((first, second), (claim.OK, claim.TAKEN))
        self.assertIn(" by b@m ", self.remote_message(7))

    def test_human_claim_is_never_taken_over(self):
        """A claim by `human` refuses a takeover with exit 5."""
        self.run_claim("a", "claim", "7", "--agent", "human")
        stale = self.remote_sha(7)
        self.assertEqual(self.run_claim("b", "takeover", "7", "--stale-sha",
                                        stale, "--agent", "b@m")[0],
                         claim.HUMAN)
        self.assertEqual(self.remote_sha(7), stale)


class ListTest(Remote):
    def test_list_prints_each_claim_and_marks_stale(self):
        """With a TTL of zero every agent claim is stale, but a claim by
        `human` stays live."""
        self.run_claim("a", "claim", "3", "--agent", "a@m")
        self.run_claim("b", "claim", "12", "--agent", "human")
        code, out = self.run_claim("c", "list", "--ttl-hours", "0")
        self.assertEqual(code, claim.OK)
        rows = [line.split("\t") for line in out.splitlines()]
        self.assertEqual([(r[0], r[1], r[4]) for r in rows],
                         [("3", "a@m", "stale"), ("12", "human", "live")])
        self.assertEqual(rows[0][3], self.remote_sha(3))

    def test_list_without_claims_prints_nothing(self):
        """No claim refs: exit 0 and empty output."""
        self.assertEqual(self.run_claim("a", "list"), (claim.OK, ""))


class LimitTest(Remote):
    def claim(self, n, *extra, agent="a@m"):
        return self.run_claim("a", "claim", str(n), "--agent", agent,
                              *extra)[0]

    def fill(self, agent="a@m"):
        for n in (1, 2, 3, 4):
            self.assertEqual(self.claim(n, agent=agent), claim.OK)

    def test_fifth_live_claim_is_refused_with_the_list(self):
        """An agent with four live claims gets exit 6, the four claims on
        stderr and no fifth ref; another agent ID is not affected."""
        self.fill()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = claim.main(["-C", str(self.clones["a"]), "claim", "5",
                               "--agent", "a@m"])
        self.assertEqual((code, self.remote_sha(5)), (claim.OVER_LIMIT, ""))
        for n in (1, 2, 3, 4):
            self.assertIn(f"\n{n}\ta@m\t", err.getvalue())
        self.assertEqual(self.claim(5, agent="b@m"), claim.OK)

    def test_stale_claims_do_not_count(self):
        """Claims past the 48 hours leave room for new ones."""
        with mock.patch.dict(os.environ,
                             GIT_COMMITTER_DATE="2000-01-01T00:00:00Z"):
            self.fill()
        self.assertEqual(self.claim(5), claim.OK)

    def test_human_has_no_limit(self):
        """The owner's claims are never refused for their number."""
        self.fill("human")
        self.assertEqual(self.claim(5, agent="human"), claim.OK)

    def test_over_limit_records_the_reason(self):
        """`--over-limit` claims anyway; the reason is in the commit and
        `list` still reads the agent."""
        self.fill()
        self.assertEqual(self.claim(5, "--over-limit", "owner: urgent"),
                         claim.OK)
        self.assertIn("over limit: owner: urgent", self.remote_message(5))
        self.assertIn("5\ta@m\t", self.run_claim("a", "list")[1])

    def test_over_limit_needs_a_reason(self):
        """A blank reason is a usage error."""
        with self.assertRaises(SystemExit) as stop:
            self.claim(1, "--over-limit", "  ")
        self.assertEqual(stop.exception.code, 2)

    def test_takeover_counts_against_the_taker(self):
        """A taker at the limit gets exit 6 and the stale claim stays."""
        self.run_claim("b", "claim", "9", "--agent", "b@m")
        stale = self.remote_sha(9)
        self.fill()
        args = ("takeover", "9", "--stale-sha", stale, "--agent", "a@m")
        self.assertEqual(self.run_claim("a", *args)[0], claim.OVER_LIMIT)
        self.assertEqual(self.remote_sha(9), stale)
        self.assertEqual(
            self.run_claim("a", *args, "--over-limit", "asked")[0], claim.OK)


# Stands for `gh api repos/o/r/issues/<n>`: the test writes a shell snippet
# per issue that prints the state, or fails.
FAKE_GH = """#!/bin/sh
[ "$# $1 ${2%/*}" = "2 api repos/o/r/issues" ] || exit 9
state=$(. "$(dirname "$0")/issue-${2##*/}") || exit
printf '{"state": "%s"}' "$state"
"""


class FakeGh(Remote):
    def setUp(self):
        super().setUp()
        self.bin = pathlib.Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        (self.bin / "gh").write_text(FAKE_GH)
        (self.bin / "gh").chmod(0o755)
        path = mock.patch.dict(
            os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        path.start()
        self.addCleanup(path.stop)

    def issue(self, n, script, agent="a@m"):
        """Claim issue `n` and set what the fake `gh` does for it."""
        self.run_claim("a", "claim", str(n), "--agent", agent)
        (self.bin / f"issue-{n}").write_text(script + "\n")

    def then(self, later):
        """A script that prints `closed` once, then runs `later`."""
        seen = '"$0.seen-${2##*/}"'
        return (f"if [ -e {seen} ]; then {later}; "
                f"else : > {seen}; echo closed; fi")



class ClosedCountTest(FakeGh):
    def setUp(self):
        super().setUp()
        self.log = self.bin / "calls"

    def fill(self, *states):
        """Claim issues 1.. and set the state the fake `gh` prints."""
        for n, state in enumerate(states, 1):
            self.issue(n, f'echo {n} >> "{self.log}"; {state}')

    def claim(self, n, *extra):
        return self.run_claim("a", "claim", str(n), "--agent", "a@m",
                              *extra)[0]

    def test_closed_issues_do_not_count_at_the_limit(self):
        """At four claims, one on a closed issue leaves room for the next."""
        self.fill("echo closed", "echo open", "echo open", "echo open")
        self.assertEqual(self.claim(5, "--repo", "o/r"), claim.OK)
        self.assertEqual(self.claim(6, "--repo", "o/r"), claim.OVER_LIMIT)

    def test_unread_state_counts(self):
        """Without `--repo`, or when the issue cannot be read, the claim
        counts."""
        self.fill("exit 1", "echo open", "echo open", "echo open")
        self.assertEqual(self.claim(5, "--repo", "o/r"), claim.OVER_LIMIT)
        self.assertEqual(self.claim(5), claim.OVER_LIMIT)

    def test_no_api_call_below_the_limit(self):
        """With three claims the issues are not read."""
        self.fill("echo open", "echo open", "echo open")
        self.assertEqual(self.claim(4, "--repo", "o/r"), claim.OK)
        self.assertFalse(self.log.exists())

    def test_takeover_leaves_out_closed_issues(self):
        """`takeover` counts the taker's claims the same way."""
        self.issue(9, "echo open", agent="b@m")
        stale = self.remote_sha(9)
        self.fill("echo closed", "echo open", "echo open", "echo open")
        self.assertEqual(self.run_claim(
            "a", "takeover", "9", "--stale-sha", stale, "--agent", "a@m",
            "--repo", "o/r")[0], claim.OK)


class SweepTest(FakeGh):
    def sweep(self, *args):
        return self.run_claim("c", "sweep", "--repo", "o/r", *args)

    def test_lists_closed_and_deletes_only_with_apply(self):
        """Without `--apply` the claims on closed issues are only printed;
        with it they are deleted, a `human` one too, and the claim on the
        open issue stays."""
        self.issue(1, "echo open")
        self.issue(2, "echo closed")
        self.issue(3, "echo closed", agent="human")
        code, out = self.sweep()
        self.assertEqual(code, claim.OK)
        self.assertEqual([line.split("\t")[0] for line in out.splitlines()],
                         ["2", "3"])
        self.assertTrue(self.remote_sha(2) and self.remote_sha(3))
        self.assertEqual(self.sweep("--apply")[0], claim.OK)
        self.assertEqual(
            [bool(self.remote_sha(n)) for n in (1, 2, 3)],
            [True, False, False])

    def test_hand_written_claim_on_a_closed_issue_is_deleted(self):
        """A claim commit claim.py did not write is swept too."""
        a = self.clones["a"]
        sha = git(a, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "wip")
        git(a, "push", "-q", "origin", f"{sha}:refs/heads/claim/8")
        (self.bin / "issue-8").write_text("echo closed\n")
        self.assertEqual(self.sweep("--apply")[0], claim.OK)
        self.assertEqual(self.remote_sha(8), "")

    def test_claim_survives_a_change_between_listing_and_deleting(self):
        """An issue reopened, or a claim moved, after the listing keeps its
        claim; neither is an error."""
        self.issue(1, self.then("echo open"))
        move = f'git -C "{self.origin}" update-ref refs/heads/claim/2 main'
        self.issue(2, self.then(f"{move}; echo closed"))
        self.assertEqual(self.sweep("--apply")[0], claim.OK)
        self.assertTrue(self.remote_sha(1) and self.remote_sha(2))

    def test_unreadable_issue_keeps_its_claim_and_fails(self):
        """An issue `gh` cannot read, at the listing or just before the
        delete, keeps its claim and makes the exit nonzero; the others are
        still swept."""
        for script in ("exit 1", self.then("exit 1")):
            with self.subTest(script):
                self.run_claim("a", "release", "1")
                self.issue(1, script)
                self.issue(2, "echo closed")
                self.assertEqual(self.sweep("--apply")[0], claim.GIT_FAILED)
                self.assertTrue(self.remote_sha(1))
                self.assertEqual(self.remote_sha(2), "")

    def test_refused_delete_fails(self):
        """A remote that refuses the delete makes the exit nonzero."""
        self.issue(1, "echo closed")
        hook = self.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.assertEqual(self.sweep("--apply")[0], claim.GIT_FAILED)
        self.assertTrue(self.remote_sha(1))


class TimeoutTest(FakeGh):
    def hang(self, command, *args, clone="a", landed=False, late=None):
        """(exit code, stderr, limit) of `claim.py` when its `command` call
        (`push`, `fetch`, `ls-remote` or `gh`) runs over the limit; with
        `landed`, the call does its work first; a `late` list takes a
        function that does it afterwards."""
        real, limits = subprocess.run, []

        def fake(cmd, **kwargs):
            if command not in cmd[:2]:
                return real(cmd, **kwargs)
            limits.append(kwargs.get("timeout"))
            if landed:
                real(cmd, **kwargs)
            if late is not None:
                late.append(lambda: real(cmd, **kwargs))
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

        err = io.StringIO()
        with mock.patch("subprocess.run", fake), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            code = claim.main(["-C", str(self.clones[clone]), *args])
        return code, err.getvalue(), limits[0]

    def assert_unknown(self, result):
        code, err, limit = result
        self.assertEqual((code, limit), (claim.GIT_FAILED, 120))
        self.assertIn("git push", err)
        self.assertIn("state is unknown", err)
        self.assertIn(" list`", err)

    def printed(self, err, command, which=0):
        """Run the `command` call the message prints, as it is written;
        (exit code, stdout)."""
        argv = [shlex.split(line) for line in re.findall("`([^`]+)`", err)
                if command in shlex.split(line)[1:]][which]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = claim.main(argv[2:])
        return code, out.getvalue()

    def test_claim_push_that_landed_is_held(self):
        """A claim push that landed and timed out exits 1 as unknown; the
        printed heartbeat takes it up, and later commands need no `--sha`."""
        result = self.hang("push", "claim", "7", "--agent", "a@m",
                           landed=True)
        self.assert_unknown(result)
        self.assertEqual(self.printed(result[1], "heartbeat")[0], claim.OK)
        self.assertIn(" by a@m ", self.remote_message(7))
        self.assertEqual(self.run_claim("a", "heartbeat", "7",
                                        "--agent", "a@m")[0], claim.OK)
        self.assertEqual(self.run_claim("a", "release", "7")[0], claim.OK)
        self.assertEqual(self.remote_sha(7), "")

    def test_claim_that_lands_after_a_retry_is_still_held(self):
        """A push that lands after the printed heartbeat found nothing makes
        the retried claim exit 3; the same command then holds the claim."""
        late: list = []
        args = ("claim", "7", "--agent", "a@m")
        err = self.hang("push", *args, late=late)[1]
        self.assertEqual(self.printed(err, "heartbeat")[0], claim.NOT_HOLDER)
        main = git(self.origin, "rev-parse", "main")

        def arrive(*_):
            """The first push lands just before the retry pushes."""
            late.pop()()
            return main

        with mock.patch.object(claims, "default_tip", arrive):
            self.assertEqual(self.run_claim("a", *args)[0], claim.TAKEN)
        self.assertEqual(self.printed(err, "heartbeat")[0], claim.OK)

    def test_heartbeat_push_that_did_not_land_keeps_the_claim(self):
        """After a heartbeat that timed out and never arrived, the next one
        still holds the claim."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        self.hang("push", "heartbeat", "7", "--agent", "a@m")
        self.assertEqual(self.run_claim("a", "heartbeat", "7",
                                        "--agent", "a@m")[0], claim.OK)

    def test_lost_claim_is_not_released_after_a_timeout(self):
        """A claim push that never landed does not let this clone release
        another's claim."""
        self.hang("push", "claim", "7", "--agent", "a@m")
        self.run_claim("b", "claim", "7", "--agent", "b@m")
        sha = self.remote_sha(7)
        self.assertEqual(self.run_claim("a", "release", "7")[0],
                         claim.NOT_HOLDER)
        self.assertEqual(self.remote_sha(7), sha)

    def test_printed_command_of_a_lost_push_takes_no_claim(self):
        """In a second worktree of the clone that holds the claim, the loser's
        printed command exits 4 and the winner's commit stays."""
        a = self.clones["a"]
        self.clones["wa"] = a.parent / "wa"
        git(a, "worktree", "add", "-q", "--detach", str(self.clones["wa"]))
        self.run_claim("a", "claim", "7", "--agent", "human")
        sha = self.remote_sha(7)
        err = self.hang("push", "claim", "7", "--agent", "w@m", clone="wa",
                        landed=True)[1]
        self.assertEqual(self.printed(err, "heartbeat")[0], claim.NOT_HOLDER)
        self.assertEqual(self.remote_sha(7), sha)

    def test_printed_retry_touches_only_the_claim_it_was_for(self):
        """After a lost `heartbeat` or `release`, another worktree takes the
        claim over, which changes the shared record. The printed retry exits
        4 and the new claim stays."""
        a = self.clones["a"]
        self.clones["wa"] = a.parent / "wa"
        git(a, "worktree", "add", "-q", "--detach", str(self.clones["wa"]))
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        for args, which in ((("heartbeat", "7", "--agent", "a@m"), 1),
                            (("release", "7"), 0)):
            with self.subTest(args[0]):
                err = self.hang("push", *args)[1]
                self.run_claim("wa", "takeover", "7", "--agent", "w@m",
                               "--stale-sha", self.remote_sha(7))
                taken = self.remote_sha(7)
                self.assertEqual(self.printed(err, args[0], which)[0],
                                 claim.NOT_HOLDER)
                self.assertEqual(self.remote_sha(7), taken)

    def test_push_that_fails_without_an_answer_is_unknown(self):
        """A push that landed and then failed with no result line, or with one
        that says the server gave none, exits 1 as unknown, and the printed
        command holds the claim."""
        real = subprocess.run
        no_status = ("!\tx:refs/heads/claim/8\t[remote failure] "
                     "(remote failed to report status)\n")
        for issue, answer in (("7", ""), ("8", no_status)):
            def drop(cmd, answer=answer, **kwargs):
                done = real(cmd, **kwargs)
                if "push" not in cmd[:2]:
                    return done
                return subprocess.CompletedProcess(cmd, 128, answer, "hung up")

            err = io.StringIO()
            with self.subTest(answer), mock.patch("subprocess.run", drop), \
                    contextlib.redirect_stderr(err):
                code = claim.main(["-C", str(self.clones["a"]), "claim",
                                   issue, "--agent", "a@m"])
            self.assertEqual(code, claim.GIT_FAILED)
            self.assertIn("state is unknown", err.getvalue())
            self.assertEqual(self.printed(err.getvalue(), "heartbeat")[0],
                             claim.OK)

    def test_printed_commands_keep_the_global_options(self):
        """With a custom `--ref`, the printed `list` shows the claim and the
        printed heartbeat holds it."""
        result = self.hang("push", "--ref", "agents/claim-<n>", "claim", "7",
                           "--agent", "a@m", landed=True)
        code, out = self.printed(result[1], "list")
        self.assertEqual((code, out.split("\t")[0]), (claim.OK, "7"))
        self.assertEqual(self.printed(result[1], "heartbeat")[0], claim.OK)

    def test_timed_out_delete_says_what_each_list_result_means(self):
        """A release that timed out says that a claim gone from `list` was
        deleted, and what to run otherwise."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        err = self.hang("push", "release", "7", landed=True)[1]
        self.assertIn("no longer shows the claim, the delete landed", err)
        self.assertIn("release 7 --sha", err)
        self.assertEqual(self.printed(err, "list"), (claim.OK, ""))

    def test_heartbeat_release_and_takeover_pushes_are_unknown(self):
        """Each other command that pushes says the same on a timeout."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        self.assert_unknown(self.hang("push", "heartbeat", "7",
                                      "--agent", "a@m"))
        self.assert_unknown(self.hang("push", "release", "7"))
        self.assert_unknown(self.hang(
            "push", "takeover", "7", "--stale-sha", self.remote_sha(7),
            "--agent", "b@m", clone="b"))

    def test_sweep_delete_is_unknown(self):
        """A timed-out delete of `sweep --apply` exits 1 and says the state
        is unknown."""
        self.issue(1, "echo closed")
        self.assert_unknown(self.hang("push", "sweep", "--repo", "o/r",
                                      "--apply", clone="c"))

    def test_hung_read_of_the_remote_fails(self):
        """A `ls-remote` or `fetch` over its 120 s limit exits 1 and names
        the command, also where a failed fetch is otherwise ignored."""
        self.run_claim("a", "claim", "7", "--agent", "a@m")
        sha = self.remote_sha(7)
        for command, args in (
                ("ls-remote", ["list"]),
                ("fetch", ["list"]),
                ("fetch", ["heartbeat", "7", "--agent", "a@m"]),
                ("fetch", ["takeover", "7", "--stale-sha", sha])):
            with self.subTest(args):
                code, err, limit = self.hang(command, *args)
                self.assertEqual((code, limit), (claim.GIT_FAILED, 120))
                self.assertIn(f"git {command}", err)

    def test_hung_issue_read_keeps_the_claim(self):
        """A `gh` read over its 30 s limit counts as unread: `sweep` exits
        1, names the command and keeps the claim."""
        self.issue(1, "echo closed")
        code, err, limit = self.hang("gh", "sweep", "--repo", "o/r",
                                     "--apply", clone="c")
        self.assertEqual((code, limit), (claim.GIT_FAILED, 30))
        self.assertIn("'gh', 'api', 'repos/o/r/issues/1'", err)
        self.assertTrue(self.remote_sha(1))


class ReadTest(Remote):
    def around_fetch(self, before=None, after=None):
        """Run `before` or `after` around the first fetch of claim refs."""
        real, todo = shared_git.run, [True]

        def wrapped(cwd, *args, **kwargs):
            hit = bool(args[0] == "fetch" and "refs/heads/claim/1" in args
                       and todo)
            if hit:
                todo.clear()
                if before:
                    before()
            done = real(cwd, *args, **kwargs)
            if hit and after:
                after(cwd)
            return done

        return mock.patch.object(shared_git, "run", wrapped)

    def test_claim_that_changes_during_the_read_is_listed_again(self):
        """A claim deleted, or replaced, between the listing and the fetch
        does not fail `list`: it is listed once more."""
        def delete():
            git(self.origin, "update-ref", "-d", "refs/heads/claim/2")

        def replace():
            stale = self.remote_sha(2)
            self.run_claim("a", "takeover", "2", "--stale-sha", stale,
                           "--agent", "b@m")

        for change, agents in ((delete, ["a@m"]), (replace, ["a@m", "b@m"])):
            with self.subTest(change.__name__):
                self.run_claim("a", "claim", "1", "--agent", "a@m")
                self.run_claim("a", "claim", "2", "--agent", "a@m")
                with self.around_fetch(before=change):
                    code, out = self.run_claim("c", "list")
                self.assertEqual(code, claim.OK)
                self.assertEqual(
                    [line.split("\t")[1] for line in out.splitlines()],
                    agents)

    def test_count_survives_another_fetch_in_the_checkout(self):
        """Another git process that overwrites FETCH_HEAD during the count
        does not let a fifth claim through."""
        for n in (1, 2, 3, 4):
            self.run_claim("a", "claim", str(n), "--agent", "a@m")
        with self.around_fetch(
                after=lambda cwd: git(cwd, "fetch", "-q", "origin", "main")):
            code = self.run_claim("a", "claim", "5", "--agent", "a@m")[0]
        self.assertEqual(code, claim.OVER_LIMIT)


class PureTest(unittest.TestCase):
    def test_message_round_trips(self):
        """`parse_message` reads back what `claim_message` writes."""
        when = datetime.datetime(2026, 12, 20, 9, 5, 1, 250, tzinfo=UTC)
        text = claims.claim_message(42, "claude@box", when, "wt-42")
        self.assertEqual(text,
                         "claim #42 by claude@box 2026-12-20T09:05:01.000250Z wt-42")
        self.assertEqual(claims.parse_message(text), (42, "claude@box"))

    def test_unparsable_message_has_unknown_agent(self):
        """A ref whose commit was not written by claim.py lists agent `?`."""
        self.assertEqual(claims.parse_message("wip"), (None, "?"))

    def test_stale_rule(self):
        """An agent claim is stale at the TTL; a `human` claim never is."""
        now = datetime.datetime(2026, 12, 20, tzinfo=UTC)
        old = now - datetime.timedelta(hours=48)
        fresh = now - datetime.timedelta(hours=47)
        self.assertTrue(claims.is_stale("a@m", old, now, 48))
        self.assertFalse(claims.is_stale("a@m", fresh, now, 48))
        self.assertFalse(claims.is_stale("human", old, now, 48))

    def test_ref_pattern(self):
        """The `Claim ref` pattern maps an issue to a branch ref and back."""
        self.assertEqual(claims.ref_for("claim/<n>", 7), "refs/heads/claim/7")
        self.assertEqual(claims.ref_for("refs/heads/lock/<n>", 7),
                         "refs/heads/lock/7")
        self.assertEqual(claims.issue_of("lock/<n>", "refs/heads/lock/7"), 7)
        self.assertIsNone(claims.issue_of("lock/<n>", "refs/heads/lock/x"))


if __name__ == "__main__":
    unittest.main()
