"""Tests for claim.py against a local bare repo and three clones of it:
real `git`, no network. Each clone stands for one agent's machine."""
import contextlib
import datetime
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import claim  # noqa: E402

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


# Stands for `gh api repos/o/r/issues/<n> --jq .state`: the test writes a
# shell snippet per issue that prints the state, or fails.
FAKE_GH = """#!/bin/sh
[ "$1 ${2%/*} $3 $4" = "api repos/o/r/issues --jq .state" ] || exit 9
. "$(dirname "$0")/issue-${2##*/}"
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


class ReadTest(Remote):
    def around_fetch(self, before=None, after=None):
        """Run `before` or `after` around the first fetch of claim refs."""
        real, todo = claim.git, [True]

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

        return mock.patch.object(claim, "git", wrapped)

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
        text = claim.claim_message(42, "claude@box", when, "wt-42")
        self.assertEqual(text,
                         "claim #42 by claude@box 2026-12-20T09:05:01.000250Z wt-42")
        self.assertEqual(claim.parse_message(text), (42, "claude@box"))

    def test_unparsable_message_has_unknown_agent(self):
        """A ref whose commit was not written by claim.py lists agent `?`."""
        self.assertEqual(claim.parse_message("wip"), (None, "?"))

    def test_stale_rule(self):
        """An agent claim is stale at the TTL; a `human` claim never is."""
        now = datetime.datetime(2026, 12, 20, tzinfo=UTC)
        old = now - datetime.timedelta(hours=48)
        fresh = now - datetime.timedelta(hours=47)
        self.assertTrue(claim.is_stale("a@m", old, now, 48))
        self.assertFalse(claim.is_stale("a@m", fresh, now, 48))
        self.assertFalse(claim.is_stale("human", old, now, 48))

    def test_ref_pattern(self):
        """The `Claim ref` pattern maps an issue to a branch ref and back."""
        self.assertEqual(claim.ref_for("claim/<n>", 7), "refs/heads/claim/7")
        self.assertEqual(claim.ref_for("refs/heads/lock/<n>", 7),
                         "refs/heads/lock/7")
        self.assertEqual(claim.issue_of("lock/<n>", "refs/heads/lock/7"), 7)
        self.assertIsNone(claim.issue_of("lock/<n>", "refs/heads/lock/x"))


if __name__ == "__main__":
    unittest.main()
