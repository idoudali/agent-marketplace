"""Tests for squash_ready.py with `gh` replaced: no network."""
import contextlib
import io
import json
import pathlib
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import squash_ready  # noqa: E402

HEAD = """<!-- review-record -->
## Review record
Round 1: reviewed at `abc1234` on base `def5678`.

| ID | Where | Finding | Rank | Decision | Status |
|---|---|---|---|---|---|
"""


def row(n, status, finding="a finding"):
    return f"| R{n} | a.py:{n} | {finding} | should | recommended | {status} |\n"


def run(*pages):
    """(exit code, output) with `gh api` returning these comment pages."""
    def gh(cmd):
        page = int(cmd[-1].rsplit("=", 1)[1])
        bodies = pages[page - 1] if page <= len(pages) else []
        return json.dumps([{"body": body} for body in bodies])

    out = io.StringIO()
    with mock.patch.object(squash_ready, "run", gh), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = squash_ready.main(["--repo", "o/r", "--pr", "7"])
    return code, out.getvalue()


class SquashReadyTest(unittest.TestCase):
    def test_settled_rows_are_ready(self):
        """Every settled status, with its detail, exits 0."""
        statuses = [
            "fixed 1a2b3c4", "verified (fixed 1a2b3c4)",
            "declined by decision", "deferred #3", "superseded by R1: moved",
            "inherited from #2 R1", "moved to #9", "answered",
        ]
        record = HEAD + "".join(row(n, s) for n, s in enumerate(statuses, 1))
        self.assertEqual(run([record])[0], 0)

    def test_open_and_waiting_rows_are_named(self):
        """Each `open` or `waiting on owner` row stops and is named."""
        record = HEAD + row(1, "verified") + row(2, "open") + \
            row(3, "waiting on owner (Q1)")
        code, out = run([record])
        self.assertEqual(code, 3)
        self.assertIn("R2: open", out)
        self.assertIn("R3: waiting on owner (Q1)", out)
        self.assertNotIn("R1", out)

    def test_escaped_pipes_in_code_spans_stay_in_their_cell(self):
        """`\\|` does not split a cell, so the status is still read."""
        finding = r"`a \| b` and \| drop the pipe"
        self.assertEqual(run([HEAD + row(1, "verified", finding)])[0], 0)
        self.assertEqual(run([HEAD + row(1, "open", finding)])[0], 3)

    def test_crlf_record_is_read(self):
        """A record saved with Windows line ends reads the same."""
        record = (HEAD + row(1, "open")).replace("\n", "\r\n")
        self.assertEqual(run([record])[0], 3)

    def test_record_with_no_findings_is_ready(self):
        """The table's header and delimiter lines with no rows exit 0."""
        self.assertEqual(run([HEAD])[0], 0)

    def test_no_record_stops(self):
        """A PR with no review record comment is not ready."""
        code, out = run(["looks good", "quoting <!-- review-record -->"])
        self.assertEqual(code, 4)
        self.assertIn("no review record", out)

    def test_unreadable_records_stop(self):
        """A record whose rows cannot all be read is never taken as ready."""
        bad = {
            # The extra pipe puts the Decision where the Status belongs.
            "shifted onto a settled word":
                HEAD + "| R1 | a.py:1 | `a | b` | should | answered | open |\n",
            "no table": "<!-- review-record -->\n## Review record\n",
            "unescaped pipe": HEAD + row(1, "verified", "`a | b`"),
            "unknown status": HEAD + row(1, "done"),
            "no status": HEAD + row(1, ""),
            "no leading pipe": HEAD + row(1, "open").lstrip("| "),
        }
        for name, record in bad.items():
            with self.subTest(name):
                self.assertEqual(run([record])[0], 4)

    def test_rows_of_another_shape_stop(self):
        """A table line that would be skipped is never taken as ready."""
        delimiter = "|---|---|---|---|---|---|\n"
        bad = {
            "no delimiter line":
                HEAD.replace(delimiter, "") + row(1, "open"),
            "list marker": HEAD + "- R2 " + row(2, "open")[5:],
            "bold ID": HEAD + "**R2** " + row(2, "open")[5:],
        }
        for name, record in bad.items():
            with self.subTest(name):
                self.assertEqual(run([record])[0], 4)

    def test_every_record_on_every_page_counts(self):
        """Rows of a second record, on a later page, stop the squash too."""
        first = [HEAD + row(1, "verified")] + ["chat"] * 99
        self.assertEqual(run(first, [HEAD + row(2, "open")])[0], 3)

    def test_failed_gh_call_stops(self):
        """A `gh` failure exits 1 with its message."""
        error = subprocess.CalledProcessError(1, ["gh"], stderr="HTTP 404")
        out = io.StringIO()
        with mock.patch.object(squash_ready, "run", side_effect=error), \
                contextlib.redirect_stderr(out):
            code = squash_ready.main(["--repo", "o/r", "--pr", "7"])
        self.assertEqual(code, 1)
        self.assertIn("HTTP 404", out.getvalue())


class TimeoutTest(unittest.TestCase):
    def test_hung_gh_call_never_allows_a_squash(self):
        """A `gh` call over its 30 s limit exits 1, names the command and
        does not say the record allows a squash."""
        limits = []

        def hang(cmd, **kwargs):
            limits.append(kwargs.get("timeout"))
            raise subprocess.TimeoutExpired(cmd, 30)

        out = io.StringIO()
        with mock.patch("subprocess.run", hang), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            code = squash_ready.main(["--repo", "o/r", "--pr", "7"])
        self.assertEqual((code, limits), (squash_ready.CALL_FAILED, [30]))
        self.assertIn("gh api repos/o/r/issues/7/comments", out.getvalue())
        self.assertNotIn("allows a squash", out.getvalue())


if __name__ == "__main__":
    unittest.main()
