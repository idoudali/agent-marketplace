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
