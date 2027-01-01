"""Tests for the shared package, with no network."""
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

from idoud import git, github


def answer(code=0, out="", err=""):
    """`subprocess.run` patched to give this result."""
    return mock.patch("subprocess.run", return_value=(
        subprocess.CompletedProcess([], code, out, err)))


class GithubTest(unittest.TestCase):
    def test_failed_call_carries_its_parts(self):
        """The error holds the HTTP status, the command and gh's reason."""
        with answer(1, err="gh: Not Found (HTTP 404)\n"), \
                self.assertRaises(github.ApiError) as caught:
            github.get("repos/o/r")
        error = caught.exception
        self.assertEqual((error.status, error.command, error.reason),
                         (404, "gh api repos/o/r", "gh: Not Found (HTTP 404)"))

    def test_call_without_an_answer_has_no_status(self):
        """A `gh` that cannot start gives an error whose status is None."""
        with mock.patch("subprocess.run", side_effect=FileNotFoundError), \
                self.assertRaises(github.ApiError) as caught:
            github.get("repos/o/r")
        self.assertIsNone(caught.exception.status)

    def test_all_pages_are_read_and_the_query_is_kept(self):
        """A full last page is followed by one more read, and the path's own
        query stays."""
        for path, first in (("a", "a?"), ("a?state=open", "a?state=open&")):
            pages = {f"{first}per_page=2&page=1": [1, 2],
                     f"{first}per_page=2&page=2": [3, 4],
                     f"{first}per_page=2&page=3": []}
            with self.subTest(path), \
                    mock.patch.object(github, "PER_PAGE", 2), \
                    mock.patch.object(github, "get", pages.__getitem__):
                self.assertEqual(github.get_all(path), [1, 2, 3, 4])


class GitTest(unittest.TestCase):
    def test_failure_raises_unless_unchecked(self):
        """A failed command raises, or is returned with `check=False`."""
        with answer(128, err="fatal: no\n"):
            with self.assertRaisesRegex(git.GitError, "^git show x: fatal: no$"):
                git.run(".", "show", "x")
            self.assertEqual(
                git.run(".", "show", "x", check=False).returncode, 128)

    def test_only_networked_commands_have_a_limit(self):
        """`fetch`, `ls-remote` and `push` stop after 120 s, as a
        `GitTimeout`; a local command has no limit."""
        for name, limit in (("fetch", 120), ("ls-remote", 120),
                            ("push", 120), ("diff", None)):
            with self.subTest(name), answer() as ran:
                git.run(".", name)
                self.assertEqual(ran.call_args.kwargs["timeout"], limit)
        hung = subprocess.TimeoutExpired("git", 120)
        with mock.patch("subprocess.run", side_effect=hung), \
                self.assertRaises(git.GitTimeout):
            git.run(".", "push")


class DecodingTest(unittest.TestCase):
    def test_bytes_that_are_not_utf8_are_replaced(self):
        """Output that is not UTF-8 is returned with the bytes replaced."""
        with tempfile.TemporaryDirectory() as tmp:
            pathlib.Path(tmp, "a").write_bytes(b"caf\xe9\n")
            done = git.run(tmp, "diff", "--no-index", "/dev/null", "a",
                           check=False)
        self.assertIn("+caf\ufffd\n", done.stdout)


class TimeoutTest(unittest.TestCase):
    def test_error_says_when_the_limit_was_hit(self):
        """`timeout` is the limit in seconds after a hung call, and None
        after any other failure."""
        cases: list[tuple] = [
            (lambda: github.get("repos/o/r"), github.ApiError, 30),
            (lambda: git.run(".", "fetch"), git.GitError, 120)]
        for call, error, limit in cases:
            hung = subprocess.TimeoutExpired("x", limit)
            with self.subTest(error.__name__):
                with mock.patch("subprocess.run", side_effect=hung), \
                        self.assertRaises(error) as caught:
                    call()
                self.assertEqual(caught.exception.timeout, limit)
                with answer(1), self.assertRaises(error) as caught:
                    call()
                self.assertIsNone(caught.exception.timeout)


if __name__ == "__main__":
    unittest.main()
