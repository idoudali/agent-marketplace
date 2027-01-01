#!/usr/bin/env python3
"""Tests for the PR rules check, against fake API data."""
import base64
import contextlib
import io
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import check_pr_rules as rules

REPO = "o/r"
OPENED = "2030-05-02T00:00:00Z"
BEFORE = "2030-05-01T00:00:00Z"
AFTER = "2030-05-03T00:00:00Z"
PERSON = {"actor": {"type": "User"}, "performed_via_github_app": None}
BOT = {"actor": {"type": "Bot"}, "performed_via_github_app": None}
VIA_APP = {"actor": {"type": "User"}, "performed_via_github_app": {"id": 1}}


def agents_md(*rows):
    table = "\n".join(f"| `{key}` | {value} |" for key, value in rows)
    return (f"# A\n\n## Agent workflow\n\n| Key | Value |\n|---|---|\n{table}\n"
            "\n## Other\n\n| `PR size limit` | 1 |\n")


def labeled(name, who=PERSON, event="labeled"):
    return {"event": event, "label": {"name": name}, **who}


class Fake:
    """A repository with one PR, number 7, served by path."""

    def __init__(self, body="Closes #3", head="claude/3-x", labels=(),
                 lines=10, agents=None, events=(), author="someone"):
        self.pr = {
            "body": body, "created_at": OPENED, "user": {"login": author},
            "labels": [{"name": name} for name in labels],
            "head": {"ref": head, "repo": {"full_name": REPO}},
            "base": {"sha": "b4se", "repo": {"full_name": REPO,
                                             "default_branch": "trunk"}},
            "changed_files": 1, "html_url": "u/pull",
        }
        self.comments, self.reviews, self.review_comments = [], [], []
        self.commits = []
        self.files = [{"filename": "a.py", "additions": lines, "deletions": 0}]
        self.issues: dict[int, dict] = {3: {"created_at": BEFORE}}
        self.events = list(events)
        self.agents = agents
        self.failing = None
        self.gone = None
        self.calls = []
        self.slept = []

    def __call__(self, path):
        self.calls.append(path)
        if self.failing and self.failing in path:
            raise rules.github.ApiError("boom", 500)
        if self.gone and path.endswith(self.gone):
            raise rules.github.ApiError("Gone", 410)
        route, _, query = path.removeprefix(f"repos/{REPO}/").partition("?")
        if route == "pulls/7":
            return self.pr
        if route.startswith("contents/AGENTS.md") and self.agents is not None:
            assert query == "ref=trunk", query
            text = base64.encodebytes(self.agents.encode()).decode()
            return {"encoding": "base64", "content": text}
        for name, items in (("pulls/7/files", self.files),
                            ("issues/7/events", self.events),
                            ("issues/7/comments", self.comments),
                            ("pulls/7/reviews", self.reviews),
                            ("pulls/7/comments", self.review_comments),
                            ("pulls/7/commits", self.commits)):
            if route == name:
                page = int(query.rpartition("=")[2])
                return items[(page - 1) * 100:page * 100]
        number = route.removeprefix("issues/")
        if number.isdigit() and int(number) in self.issues:
            return self.issues[int(number)]
        raise rules.github.ApiError("Not Found", 404)

    def served(self):
        """Context in which every API read is answered by this fake."""
        return mock.patch.object(rules.github, "get", self)

    def errors(self):
        with self.served():
            return rules.check(REPO, 7, self.slept.append)[1]


class IssueRuleTest(unittest.TestCase):
    def assert_fails(self, fake, text):
        errors = fake.errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(text, errors[0])

    def test_issue_filed_first_passes(self):
        """A body that closes an older issue passes every rule."""
        self.assertEqual(Fake().errors(), [])

    def test_keywords(self):
        """Each closing word counts, with a colon or in any case."""
        for body in ("close #3", "CLOSED #3", "Fix: #3", "fixes\n#3",
                     "Fixed #3", "resolve #3", "Resolves #3."):
            self.assertEqual(Fake(body=body).errors(), [], body)

    def test_not_a_closing_line(self):
        """Look-alikes, comments, code and other repos name no issue."""
        for body in (None, "", "See #3", "closes#3", "discloses #3",
                     "Closes other/r#3", "Closes #3x", "<!-- Closes #3 -->",
                     "<!--\nCloses #3\n", "```\nCloses #3\n```",
                     "  ~~~~md\nCloses #3\n~~~~", "```\nCloses #3",
                     "Write `Closes #3`", "``Closes #3 ` x``",
                     "https://github.com/other/r/issues/3",
                     "Closes https://github.com/o/r/pull/3"):
            self.assert_fails(Fake(body=body), "names no issue")

    def test_long_forms(self):
        """The issue's full name and its URL count, as on GitHub."""
        for body in ("Closes o/r#3", "Fixes: O/R#3",
                     "Closes https://github.com/o/r/issues/3"):
            self.assertEqual(Fake(body=body).errors(), [], body)

    def test_code_marks_hide_nothing_else(self):
        """Inline code that looks like a comment or a fence hides only
        itself, and an unpaired backtick hides nothing."""
        for quoted in ("The `<!--` marker", "```x``` is inline", "a ` b"):
            body = quoted + "\n\nCloses #3"
            self.assertEqual(Fake(body=body).errors(), [], body)

    def test_text_after_a_fence_counts(self):
        """A closing line below a closed code fence is read."""
        body = "```sh\nls\n```\nCloses #3\n<!-- note -->"
        for text in (body, body.replace("\n", "\r\n")):
            self.assertEqual(Fake(body=text).errors(), [], text)

    def test_one_valid_issue_is_enough(self):
        """With two closing lines, one older issue passes."""
        self.assertEqual(Fake(body="Closes #99\nCloses #3").errors(), [])

    def test_no_such_issue(self):
        """A number that does not exist is reported as such."""
        self.assert_fails(Fake(body="Closes #99"), "#99 is not an issue")

    def test_deleted_issue(self):
        """A deleted issue, which answers 410, counts as no issue."""
        fake = Fake(body="Closes #4\nCloses #3")
        fake.gone = "issues/4"
        self.assertEqual(fake.errors(), [])

    def test_a_pr_is_not_an_issue(self):
        """A closing line that names a PR does not pass."""
        fake = Fake()
        fake.issues[3]["pull_request"] = {}
        self.assert_fails(fake, "#3 is not an issue")

    def test_issue_filed_after_the_pr(self):
        """An issue created after the PR does not pass."""
        fake = Fake()
        fake.issues[3]["created_at"] = AFTER
        self.assert_fails(fake, "#3 was filed after the PR")

    def test_dependabot_passes(self):
        """Dependabot's PR needs no issue and has no size limit."""
        fake = Fake(body="", author="dependabot[bot]", lines=5000)
        self.assertEqual(fake.errors(), [])

    def test_draft_is_checked(self):
        """A draft PR is held to the same rules."""
        fake = Fake(body="")
        fake.pr["draft"] = True
        self.assert_fails(fake, "names no issue")


class LabelTest(unittest.TestCase):
    def fake(self, *events, label="no-issue"):
        return Fake(body="", labels=[label], events=events)

    def test_persons_label_replaces_the_issue(self):
        """`no-issue` added by a person passes without an issue."""
        self.assertEqual(self.fake(labeled("no-issue")).errors(), [])

    def test_agents_label_fails(self):
        """`no-issue` added through an app or by a bot does not count."""
        for who in (BOT, VIA_APP, {"actor": None}):
            errors = self.fake(labeled("no-issue", who)).errors()
            self.assertIn("only the owner adds `no-issue`", errors[0])

    def test_agents_label_fails_beside_an_issue(self):
        """An agent's `no-issue` fails even when the PR closes an issue."""
        fake = Fake(labels=["no-issue"], events=[labeled("no-issue", VIA_APP)])
        self.assertIn("only the owner adds `no-issue`", fake.errors()[0])

    def test_the_last_adding_decides(self):
        """A person who removes an agent's label and adds it again passes."""
        events = [labeled("no-issue", VIA_APP),
                  labeled("no-issue", event="unlabeled"), labeled("no-issue")]
        self.assertEqual(self.fake(*events).errors(), [])
        events.append(labeled("no-issue", BOT))
        self.assertEqual(len(self.fake(*events).errors()), 1)

    def test_other_labels_events_are_ignored(self):
        """A person adding another label does not vouch for `no-issue`."""
        events = [labeled("no-issue", BOT), labeled("docs")]
        self.assertEqual(len(self.fake(*events).errors()), 1)

    def test_events_past_the_first_page(self):
        """The adding of the label is found on a later page of events."""
        events = [labeled("docs")] * 100 + [labeled("no-issue")]
        self.assertEqual(self.fake(*events).errors(), [])

    def test_late_event_is_waited_for(self):
        """An event that shows up on the third retry is used."""
        fake = self.fake(labeled("no-issue", event="unlabeled"))

        def sleep(seconds):
            fake.slept.append(seconds)
            if len(fake.slept) == 3:
                fake.events.append(labeled("no-issue"))

        with fake.served():
            self.assertEqual(rules.check(REPO, 7, sleep)[1], [])
        self.assertEqual(fake.slept, [2, 2, 2])

    def test_removal_as_the_last_event(self):
        """An old adding does not vouch for a label removed since."""
        fake = self.fake(labeled("no-issue"),
                         labeled("no-issue", event="unlabeled"))
        self.assertIn("re-run", fake.errors()[0])

    def test_missing_event_fails(self):
        """With no event after three retries the check asks for a re-run."""
        fake = self.fake()
        self.assertIn("re-run", fake.errors()[0])
        self.assertEqual(fake.slept, [2, 2, 2])


class SizeRuleTest(unittest.TestCase):
    def test_limit_is_inclusive(self):
        """1000 changed lines pass by default and 1001 fail."""
        self.assertEqual(Fake(lines=1000).errors(), [])
        error = Fake(lines=1001).errors()[0]
        for text in ("1001 changed lines", "limit is 1000", "a.py (1001)",
                     "`size-ok`"):
            self.assertIn(text, error)

    def test_deletions_count_and_the_largest_are_named(self):
        """Deleted lines count; the message names the three largest files."""
        fake = Fake()
        fake.files = [{"filename": name, "additions": 0, "deletions": lines}
                      for name, lines in zip("abcd", (10, 900, 80, 70))]
        fake.pr["changed_files"] = 4
        error = fake.errors()[0]
        self.assertIn("1060 changed lines", error)
        self.assertIn("b (900), c (80), d (70)", error)
        self.assertNotIn("a (10)", error)

    def test_files_past_the_first_page(self):
        """Files on a later page of the list are counted."""
        fake = Fake()
        fake.files = [{"filename": f"{n}", "additions": 10, "deletions": 0}
                      for n in range(101)]
        fake.pr["changed_files"] = 101
        self.assertIn("1010 changed", fake.errors()[0])

    def test_truncated_file_list_fails(self):
        """A file list shorter than the PR's count cannot pass."""
        fake = Fake()
        fake.pr["changed_files"] = 3001
        self.assertIn("lists 1 of 3001 files", fake.errors()[0])

    def test_renamed_file(self):
        """A renamed file counts its edits, under its new name."""
        fake = Fake(agents=agents_md(("Size exclusions", "`new/*`")))
        fake.files = [{"filename": "new/a", "previous_filename": "a",
                       "status": "renamed", "additions": 2000, "deletions": 0}]
        self.assertEqual(fake.errors(), [])
        fake.agents = None
        self.assertIn("new/a (2000)", fake.errors()[0])

    def test_only_agent_branches_of_this_repo(self):
        """A developer's branch or a fork's `claude/` branch has no limit."""
        self.assertEqual(Fake(head="fix/3", lines=5000).errors(), [])
        for repo in ({"full_name": "x/r"}, None):
            fake = Fake(lines=5000)
            fake.pr["head"]["repo"] = repo
            self.assertEqual(fake.errors(), [])

    def test_settings_from_the_default_branch(self):
        """Branch prefixes, limit and exclusions come from AGENTS.md."""
        agents = agents_md(
            ("Agent branches", "`bot/<n>` or `ai/<slug>`; else a person's"),
            ("PR size limit", "1,500 changed lines"),
            ("Size exclusions", "`Cargo.lock` and `**/snapshots/*.snap`"))
        fake = Fake(head="ai/x", lines=1501, agents=agents)
        self.assertIn("limit is 1500", fake.errors()[0])
        fake.files[0]["filename"] = "Cargo.lock"
        self.assertEqual(fake.errors(), [])
        self.assertEqual(Fake(lines=5000, agents=agents).errors(), [])

    def test_placeholder_only_branch_is_ignored(self):
        """A branch pattern with no fixed start does not match every branch."""
        agents = agents_md(("Agent branches", "`<n>-<slug>`"))
        self.assertEqual(
            Fake(head="fix/3", lines=5000, agents=agents).errors(), [])

    def test_values_of_none(self):
        """A value of `none` sets no exclusion and keeps the default."""
        agents = agents_md(("PR size limit", "none"),
                           ("Size exclusions", "none"),
                           ("Agent branches", "none"))
        self.assertIn("limit is 1000",
                      Fake(lines=1001, agents=agents).errors()[0])

    def test_missing_agents_md(self):
        """Without AGENTS.md the defaults hold."""
        self.assertIn("limit is 1000", Fake(lines=1001).errors()[0])

    def test_size_ok_from_a_person(self):
        """`size-ok` lifts the limit only when a person added it."""
        fake = Fake(lines=2000, labels=["size-ok"],
                    events=[labeled("size-ok")])
        self.assertEqual(fake.errors(), [])
        fake.events = [labeled("size-ok", VIA_APP)]
        self.assertIn("only the owner adds `size-ok`", fake.errors()[0])

    def test_every_failure_is_named(self):
        """A PR that breaks both rules hears of both."""
        self.assertEqual(len(Fake(body="", lines=2000).errors()), 2)


class FailureTest(unittest.TestCase):
    def test_api_error_in_each_call(self):
        """An API error fails the check, whichever call raised it."""
        for part in ("pulls/7", "issues/3", "issues/7/events", "contents/",
                     "pulls/7/files"):
            fake = Fake(body="Closes #3", lines=2000, labels=["size-ok"],
                        events=[labeled("size-ok")])
            if part == "issues/7/events":
                fake.pr["body"] = ""
                fake.pr["labels"].append({"name": "no-issue"})
                fake.events.append(labeled("no-issue"))
            fake.failing = part
            errors = fake.errors()
            self.assertTrue(errors and "boom" in errors[0], (part, errors))

    def run_main(self, fake, env=None):
        env = {"GITHUB_REPOSITORY": REPO, "PR_NUMBER": "7"} \
            if env is None else env
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), \
                fake.served(), contextlib.redirect_stdout(out):
            return rules.main(), out.getvalue()

    def test_exit_codes_and_escaping(self):
        """Output is `ok:` lines, or escaped `::error::` lines and exit 1."""
        code, out = self.run_main(Fake())
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("ok: "), out)
        fake = Fake(lines=2000)
        fake.files[0]["filename"] = "a%\r\n::b"
        code, out = self.run_main(fake)
        self.assertEqual(code, 1)
        self.assertIn("a%25%0D%0A::b", out)

    def test_unexpected_failure(self):
        """Odd data or a missing variable exits 1 without a traceback."""
        fake = Fake()
        del fake.pr["user"]
        for got in (self.run_main(fake), self.run_main(Fake(), env={})):
            self.assertEqual(got[0], 1)
            self.assertTrue(got[1].startswith("::error::"), got[1])

    def test_api_reads_the_status_from_gh(self):
        """A failed `gh api` raises with its HTTP status, if it has one."""
        for stderr, status in (("gh: Not Found (HTTP 404)", 404),
                               ("error connecting", None)):
            done = subprocess.CompletedProcess([], 1, "", stderr)
            with mock.patch("subprocess.run", return_value=done):
                with self.assertRaises(rules.github.ApiError) as caught:
                    rules.github.get("repos/o/r")
            self.assertEqual(caught.exception.status, status)

    def test_api_gives_up_on_a_hung_call(self):
        """A call that outlives its timeout is an API error."""
        def hang(*args, **kwargs):
            raise subprocess.TimeoutExpired("gh", kwargs["timeout"])

        with mock.patch("subprocess.run", hang):
            self.assertRaises(rules.github.ApiError,
                              rules.github.get, "repos/o/r")

    def test_api_without_gh_or_json(self):
        """A missing `gh` or a reply that is not JSON is an API error."""
        done = subprocess.CompletedProcess([], 0, "<html>", "")
        for patch in ({"return_value": done},
                      {"side_effect": FileNotFoundError("gh")}):
            with mock.patch("subprocess.run", **patch):
                self.assertRaises(rules.github.ApiError,
                                  rules.github.get, "repos/o/r")


FOOTER = "---\n_Generated by [Claude Code](https://claude.ai/code)_"


class FooterTest(unittest.TestCase):
    def output(self, fake):
        out = io.StringIO()
        with fake.served(), contextlib.redirect_stdout(out):
            rules.warn_footer(REPO, 7)
        return out.getvalue()

    def test_every_place_is_named_and_summed_once(self):
        """Each place gets a line with its URL or sha, and all of them one
        warning."""
        fake = Fake(body="Closes #3\n\n" + FOOTER)
        fake.comments = [{"html_url": "u/comment", "body": FOOTER}]
        fake.reviews = [{"html_url": "u/review", "body": FOOTER}]
        fake.review_comments = [{"html_url": "u/line", "body": FOOTER}]
        fake.commits = [{"sha": "c0ffee", "commit": {
            "message": "x\n\nClaude-Session: y"}}]
        out = self.output(fake)
        for place in ("u/pull", "u/comment", "u/review", "u/line", "c0ffee"):
            self.assertEqual(out.count(place), 1, out)
        self.assertEqual(out.count("::warning::"), 1, out)
        self.assertIn("5 place(s)", out)

    def test_places_past_the_first_page(self):
        """A comment on a later page is found."""
        fake = Fake()
        fake.comments = [{"html_url": "u/a", "body": "ok"}] * 100 \
            + [{"html_url": "u/late", "body": FOOTER}]
        self.assertIn("u/late", self.output(fake))

    def test_attribution(self):
        """The guard's patterns count, a trailer or generator line only when
        it names the agent."""
        for body in (FOOTER, "Generated with [Claude Code]",
                     "Co-Authored-By: Claude <noreply@anthropic.com>",
                     "https://claude.ai/code/session_01",
                     "<!-- claude-projects-attribution -->"):
            self.assertIn("::warning::", self.output(Fake(body=body)), body)

    def test_no_attribution(self):
        """A rule, the word alone, an empty body, a person as co-author and
        another tool as generator print nothing."""
        for body in (None, "", "a\n\n---\n\nb", "The file is generated.",
                     "Co-authored-by: Ann <ann@example.com>",
                     "The stubs are generated with protoc."):
            self.assertEqual(self.output(Fake(body=body)), "", body)

    def test_dependabot_is_not_scanned(self):
        """Its body quotes other projects, so nothing in it is reported."""
        fake = Fake(body=FOOTER, author="dependabot[bot]")
        self.assertEqual(self.output(fake), "")

    def test_never_changes_the_exit_code(self):
        """A footer, or any error while looking for it, leaves the rules'
        result."""
        run_main = FailureTest().run_main
        for lines, code in ((10, 0), (2000, 1)):
            fake = Fake(body="Closes #3\n" + FOOTER, lines=lines)
            got = run_main(fake)
            self.assertEqual(got[0], code)
            self.assertIn("::warning::", got[1])
            fake.failing = "reviews"
            got = run_main(fake)
            self.assertEqual(got[0], code)
            self.assertIn("could not look for attribution", got[1])
            self.assertNotIn("::warning::", got[1])
            fake.failing = None
            with mock.patch.object(rules, "GUARD", "/no/such/guard.py"):
                got = run_main(fake)
            self.assertEqual(got[0], code)
            self.assertIn("could not look for attribution", got[1])

    def test_reads_a_guard_that_imports_a_file_beside_it(self):
        """The patterns are found when the guard is split over files."""
        with tempfile.TemporaryDirectory() as folder:
            guard = os.path.join(folder, "guard.py")
            with open(guard, "w", encoding="utf-8") as handle:
                handle.write("from beside_guard import BANNED\n")
            with open(os.path.join(folder, "beside_guard.py"), "w",
                      encoding="utf-8") as handle:
                handle.write("import re\nBANNED = re.compile(\"x^\")\n")
            with mock.patch.object(rules, "GUARD", guard):
                self.assertNotIn(
                    "could not look", FailureTest().run_main(Fake())[1])


class OpenBoxTest(unittest.TestCase):
    def output(self, body):
        out = io.StringIO()
        with Fake(body=body).served(), contextlib.redirect_stdout(out):
            rules.warn_boxes(REPO, 7)
        return out.getvalue()

    def test_open_boxes_of_a_closing_pr(self):
        """One warning lists each open box, with any list marker and its
        code spans."""
        out = self.output("Closes #3\n\n- [ ] run `a b`\r\n- [x] done\n"
                          "  * [ ] nested\n2. [ ] numbered")
        self.assertEqual(
            out, "::warning::This PR closes an issue with 3 open box(es): "
            "run `a b`%0Anested%0Anumbered\n")

    def test_no_warning(self):
        """Ticked boxes, boxes in code or comments, and a PR that closes no
        issue of this repo print nothing."""
        for body in (None, "- [ ] a", "Refs #3\n- [ ] a",
                     "Closes other/r#3\n- [ ] a", "Closes #3\n- [x] a",
                     "Closes #3\n```\n- [ ] a\n```",
                     "Closes #3\n<!--\n- [ ] a\n-->",
                     "Closes #3\nwrite `- [ ]` here"):
            self.assertEqual(self.output(body), "", body)

    def test_never_changes_the_exit_code(self):
        """An open box leaves the rules' result, and so does an API error."""
        run_main = FailureTest().run_main
        for lines, code in ((10, 0), (2000, 1)):
            got = run_main(Fake(body="Closes #3\n- [ ] a", lines=lines))
            self.assertEqual(got[0], code)
            self.assertIn("::warning::This PR closes", got[1])
        out = io.StringIO()
        fake = Fake()
        fake.failing = "pulls/7"
        with fake.served(), contextlib.redirect_stdout(out):
            rules.warn_boxes(REPO, 7)
        self.assertIn("could not look for open boxes", out.getvalue())


class GlobTest(unittest.TestCase):
    PATHS = ("Cargo.lock", "a/Cargo.lock", "gen/x.py", "gen/deep/y.py",
             "genx.py", "snapshots/a.snap", "c/snapshots/b.snap",
             "c/d/snapshots/e/f.snap", "docs/a.md", "docs/sub/b.md",
             "x.d/inner", "x[1].py")
    GLOBS = ("Cargo.lock", "gen", "gen/", "*.md", "docs/*", "*.d",
             "**/snapshots/*.snap", "gen/?.py", "[dg]*/*.py", "x[1].py")

    def test_globs_match_as_git_excludes(self):
        """Each glob leaves out what `git diff ':(exclude)glob'` does."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args):
                return subprocess.run(
                    ["git", "-C", tmp, "-c", "user.name=t",
                     "-c", "user.email=t@example.com", *args],
                    check=True, capture_output=True, text=True, env=env).stdout

            git("init", "-q")
            git("commit", "-q", "--allow-empty", "--no-verify", "-m", "base")
            for path in self.PATHS:
                file = pathlib.Path(tmp, path)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("x\n")
            git("add", "-A")
            for glob in self.GLOBS:
                kept = git("diff", "--cached", "--numstat", "--", ".",
                           f":(exclude){glob}").splitlines()
                self.assertEqual(
                    {line.split("\t")[2] for line in kept},
                    {p for p in self.PATHS if not rules.is_excluded(p, [glob])},
                    glob)


if __name__ == "__main__":
    unittest.main()
