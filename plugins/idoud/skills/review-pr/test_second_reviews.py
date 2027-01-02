#!/usr/bin/env python3
"""Tests for the second reviewers' rows, against fake API data."""
import contextlib
import io
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "testing"))
import second_reviews  # noqa: E402
from fake_github import FakeGitHub  # noqa: E402

OLD, HEAD, REPLACED = "a" * 40, "b" * 40, "c" * 40
NAME = "Acme Bot"


def check(conclusion, title="Acme Review", status="completed"):
    return {"name": NAME, "status": status, "conclusion": conclusion,
            "app": {"slug": "acme"},
            "output": {"title": title}}


def review(body="", commit=HEAD, login="acme[bot]",
           state="COMMENTED"):
    return {"user": {"login": login}, "commit_id": commit, "body": body,
            "state": state}


def run(*names, checks=None, reviews=(), failing=None):
    """The exit code and the printed rows for PR 7, whose commits are OLD and
    HEAD; `checks` maps a commit to the check runs of `NAME` there."""
    fake = FakeGitHub({
        "repos/o/r/pulls/7": {"head": {"sha": HEAD}},
        "repos/o/r/pulls/7/commits": [{"sha": OLD}, {"sha": HEAD}],
        "repos/o/r/pulls/7/reviews": list(reviews)})
    for name in names:
        for sha in (OLD, HEAD, REPLACED):
            found = (checks or {}).get(sha, []) if name == NAME else []
            fake.replies[f"repos/o/r/commits/{sha}/check-runs?check_name="
                         + name.replace(" ", "+").replace("[", "%5B")
                         .replace("]", "%5D")] = {"check_runs": found}
    fake.failing = failing or {}
    out = io.StringIO()
    argv = ["7", "--repo", "o/r"]
    for name in names:
        argv += ["--reviewer", name]
    with fake.served(), contextlib.redirect_stdout(out), \
            contextlib.redirect_stderr(out):
        code = second_reviews.main(argv)
    return code, out.getvalue()


class RowsTest(unittest.TestCase):
    def assert_row(self, got, code, row):
        self.assertEqual(got[0], code, got[1])
        self.assertIn(row + "\n", got[1])

    def test_a_check_that_passed_ran(self):
        self.assert_row(run(NAME, checks={HEAD: [check("success")]}),
                        0, f"| {NAME} | `bbbbbbb` | ran |")

    def test_a_neutral_check_with_its_review_ran(self):
        """A reviewer that found something can end its check neutral too: its
        review on that commit tells it from one that broke."""
        got = run(NAME, checks={HEAD: [check("neutral")]},
                  reviews=[review(f"{NAME} has reviewed your changes")])
        self.assert_row(got, 0, f"| {NAME} | `bbbbbbb` | ran |")

    def test_a_neutral_check_alone_did_not_run(self):
        self.assert_row(
            run(NAME, checks={HEAD: [check("neutral", "Error")]}), 3,
            f"| {NAME} | — | **did not run**: its check ended neutral "
            "(Error) |")

    def test_out_of_quota_without_a_check_did_not_run(self):
        self.assert_row(
            run(NAME), 3,
            f"| {NAME} | — | **did not run**: no check or review of it |")

    def test_a_skipped_check_did_not_run(self):
        self.assert_row(
            run(NAME, checks={HEAD: [check("skipped", None)]}), 3,
            f"| {NAME} | — | **did not run**: its check ended skipped |")

    def test_a_check_still_going_is_not_finished(self):
        going = check(None, None, "in_progress")
        self.assert_row(
            run(NAME, checks={HEAD: [going]}), 3,
            f"| {NAME} | — | **not finished**: its check is in_progress |")

    def test_an_older_commit_is_not_the_head(self):
        """The row names the commit that was read, and still says that the
        head was not."""
        self.assert_row(
            run(NAME, checks={OLD: [check("success")],
                              HEAD: [check("neutral", "Error")]}), 3,
            f"| {NAME} | `aaaaaaa` | **did not run** on the head `bbbbbbb`: "
            "its check ended neutral (Error) |")

    def test_a_review_by_login_counts(self):
        got = run("acme[bot]", reviews=[review("looks good")])
        self.assert_row(got, 0, "| acme[bot] | `bbbbbbb` | ran |")

    def test_a_review_that_says_it_could_not_is_none(self):
        for body in ("Acme Bot couldn't run - usage limit reached",
                     "Acme Bot was unable to review: quota limit",
                     "Acme Bot could not review this",
                     "Acme wasn't able to review any files",
                     "You have reached your usage limits for reviews",
                     "Review skipped: quota exceeded",
                     "Acme Bot can't review this PR",
                     "Acme Bot cannot review: out of credits",
                     "Review failed: an error occurred",
                     "Rate limit exceeded",
                     "You hit your usage limit",
                     "Acme encountered an error",
                     "Acme is not able to review this",
                     "Skipping review: the diff is big",
                     f"<!-- {'x' * 400} -->\nAcme Bot couldn't run"):
            with self.subTest(body):
                code, out = run("acme[bot]", reviews=[review(body)])
                self.assertEqual(code, 3)
                self.assertRegex(
                    out, r'\| — \| \*\*did not run\*\*: its review says ".+"')

    def test_a_reply_in_a_thread_is_no_review(self):
        """GitHub stores a reply as a review with no body, on the head of
        that moment; an approval can have no body either."""
        self.assertEqual(run("acme[bot]", reviews=[review("")])[0], 3)
        self.assertEqual(
            run("acme[bot]", reviews=[review("", state="APPROVED")])[0], 0)

    def test_a_check_that_passed_as_skipped_did_not_run(self):
        self.assert_row(
            run(NAME, checks={HEAD: [
                check("success", "Review limit |\nreached")]}), 3,
            f"| {NAME} | — | **did not run**: its check ended success "
            '(says "limit \\| reached") |')

    def test_a_check_that_says_so_in_its_summary_did_not_run(self):
        skipped = check("success")
        skipped["output"]["summary"] = "Review skipped: quota exceeded"
        self.assert_row(
            run(NAME, checks={HEAD: [skipped]}), 3,
            f"| {NAME} | — | **did not run**: its check ended success "
            '(says "skipped") |')

    def test_an_older_commit_github_no_longer_holds_is_passed_over(self):
        got = run(NAME, reviews=[review("x", commit=REPLACED),
                                 review("x", commit=None)],
                  failing={REPLACED: 422})
        self.assert_row(got, 3, f"| {NAME} | — | **did not run**: no check "
                        "or review of it |")
        self.assertEqual(run(NAME, failing={HEAD: 422})[0], 4)

    def test_another_author_who_names_the_reviewer_is_not_it(self):
        for login in ("dana", "ci[bot]"):
            with self.subTest(login):
                got = run(NAME, checks={HEAD: [check("neutral")]}, reviews=[
                    review(f"{NAME} has reviewed this", login=login)])
                self.assertEqual(got[0], 3)

    def test_a_longer_name_is_another_reviewer(self):
        got = run(NAME, checks={HEAD: [check("neutral")]},
                  reviews=[review(f"{NAME}any has reviewed this")])
        self.assertEqual(got[0], 3)

    def test_another_app_review_of_the_same_login_is_not_it(self):
        """One app can run several reviewers under one login."""
        got = run(NAME, checks={HEAD: [check("neutral")]},
                  reviews=[review("Security review found one issue")])
        self.assertEqual(got[0], 3)

    def test_a_review_of_a_commit_since_replaced_is_shown(self):
        got = run(NAME, checks={REPLACED: [check("neutral")]}, reviews=[
            review(f"{NAME} has reviewed your changes", commit=REPLACED)])
        self.assert_row(
            got, 3, f"| {NAME} | `ccccccc` | **did not run** on the head "
            "`bbbbbbb`: no check or review of it |")

    def test_each_reviewer_has_a_row(self):
        code, out = run(NAME, "other[bot]",
                        checks={HEAD: [check("success")]})
        self.assertEqual(code, 3)
        self.assertEqual(out.splitlines()[:2],
                         ["| Second reviewer | Read | Result |",
                          "|---|---|---|"])
        self.assertEqual(len(out.splitlines()), 4)

    def test_an_api_error_never_reads_as_ran(self):
        code, out = run(NAME, checks={HEAD: [check("success")]},
                        failing={"/reviews": 502})
        self.assertEqual(code, 4)
        self.assertNotIn("|", out)


if __name__ == "__main__":
    unittest.main()
