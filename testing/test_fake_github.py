"""Tests for the fake GitHub, through the code the scripts read GitHub with."""
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins/idoud/lib"))
from fake_github import FakeGitHub  # noqa: E402
from idoud import github  # noqa: E402


class FakeGitHubTest(unittest.TestCase):
    def test_lists_are_paged(self):
        """A list comes 30 to a page unless asked, never over 100, and its own
        query picks the reply."""
        fake = FakeGitHub({"a": list(range(250)), "a?state=open": [1]})
        with fake.served():
            self.assertEqual(len(github.get("a")), 30)
            self.assertEqual(len(github.get("a?per_page=500")), 100)
            self.assertEqual(github.get_all("a"), list(range(250)))
            self.assertEqual(github.get_all("a?state=open"), [1])

    def test_failures_carry_their_status(self):
        """A path declared missing is a 404; a call told to fail has its own
        status."""
        fake = FakeGitHub({"a/b": {}, "x": None})
        fake.failing = {"a/": 410}
        for path, status in (("x", 404), ("a/b", 410)):
            with self.subTest(path), fake.served(), \
                    self.assertRaises(github.ApiError) as caught:
                github.get(path)
            self.assertEqual(caught.exception.status, status)

    def test_a_path_the_test_did_not_declare_fails_it(self):
        """A read of an unknown path fails the test that made it, also when
        the script takes the 404 for an answer."""
        with self.assertRaisesRegex(AssertionError, "a/typo"), \
                FakeGitHub({"a": 1}).served():
            try:
                github.get("a/typo")
            except github.ApiError as error:
                self.assertEqual(error.status, 404)

    def test_an_expected_error_does_not_hide_an_undeclared_path(self):
        """A test that expects the 404 around the whole context fails too."""
        with self.assertRaisesRegex(AssertionError, "a/typo"), \
                self.assertRaises(github.ApiError), FakeGitHub().served():
            github.get("a/typo")

    def test_a_mistake_in_a_reply_function_is_shown(self):
        """A `KeyError` in a test's own function is not taken for a 404."""
        data: dict = {}
        with FakeGitHub({"a": lambda: data["typo"]}).served(), \
                self.assertRaises(KeyError):
            github.get("a")

    def test_hung_call_hits_its_limit(self):
        """A call told to hang runs over the limit its caller set."""
        fake = FakeGitHub()
        fake.hanging = "a"
        with fake.served(), self.assertRaises(github.ApiError) as caught:
            github.get("a")
        self.assertEqual(caught.exception.timeout, github.TIMEOUT)
        self.assertEqual(fake.limits, [github.TIMEOUT])

    def test_lag_gives_the_old_replies_first(self):
        """Each stale reply answers one read, then the current one stays."""
        fake = FakeGitHub({"a": "new"})
        fake.lag("a", "old", "older")
        with fake.served():
            self.assertEqual([github.get("a") for _ in range(4)],
                             ["old", "older", "new", "new"])

    def test_other_commands_are_not_answered(self):
        """A command that is not `gh` goes to the real `subprocess.run`."""
        with FakeGitHub().served():
            done = subprocess.run([sys.executable, "-c", "print(1)"],
                                  capture_output=True, text=True)
        self.assertEqual(done.stdout, "1\n")


if __name__ == "__main__":
    unittest.main()
