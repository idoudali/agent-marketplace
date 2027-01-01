#!/usr/bin/env python3
"""Tests for the CI workflows. They read the files line by line, so they need
no YAML library."""
import pathlib
import re
import subprocess
import textwrap
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github/workflows"


def jobs(workflow: str) -> dict[str, str]:
    """The text of each job of a workflow file, by its id."""
    _, _, text = (WORKFLOWS / workflow).read_text().partition("\njobs:\n")
    parts = re.split(r"^  ([\w-]+):[ ]*(?:#.*)?\n", text, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


class ChecksPassedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.jobs = jobs("checks.yml")
        self.gate = self.jobs.pop("checks-passed")

    def test_it_waits_for_every_other_job(self):
        """It needs each other job, and runs also when one did not pass."""
        needs = re.search(r"^    needs: \[(.*)\]$", self.gate, re.M)
        assert needs
        self.assertEqual(sorted(needs[1].split(", ")), sorted(self.jobs))
        self.assertIn("\n    if: always()\n", self.gate)

    def test_no_failure_is_hidden(self):
        """No job or step carries on after a failure, which would make the
        job's result `success`."""
        self.assertNotIn("continue-on-error",
                         (WORKFLOWS / "checks.yml").read_text())

    def test_it_passes_only_when_every_job_did(self):
        """Its step fails on a job that failed, was cancelled or was
        skipped, wherever in the list it is."""
        self.assertIn("RESULTS: ${{ join(needs.*.result, ' ') }}", self.gate)
        script = textwrap.dedent(self.gate.partition("run: |\n")[2])
        for results, passes in (("success success success", True),
                                ("failure success success", False),
                                ("success cancelled success", False),
                                ("success success skipped", False),
                                ("", False)):
            with self.subTest(results):
                done = subprocess.run(
                    ["bash", "-e", "-c", script], env={"RESULTS": results},
                    stdout=subprocess.DEVNULL)
                self.assertEqual(done.returncode == 0, passes)


class JobsTest(unittest.TestCase):
    def test_the_tests_run_in_their_own_job_only(self):
        """The `pre-commit` job skips the hook that runs the tests, by the id
        it has in the config, and the `tests` job runs them."""
        checks = jobs("checks.yml")
        self.assertIn("SKIP: tests\n", checks["pre-commit"])
        self.assertIn("- id: tests\n",
                      (REPO / ".pre-commit-config.yaml").read_text())
        self.assertIn("run: python3 scripts/run_tests.py\n", checks["tests"])

    def test_the_tests_run_with_zsh(self):
        """The `tests` job installs zsh before it runs the tests, which check
        the skills' commands in bash only on a machine without it."""
        before, _, _ = jobs("checks.yml")["tests"].partition("run_tests.py")
        self.assertRegex(before, r"\n +(- )?run: [^#\n]*install [^#\n]*\bzsh\b")

    def test_every_job_has_a_time_limit(self):
        """A job that hangs ends after its own limit, not GitHub's 6 hours."""
        for path in WORKFLOWS.glob("*.yml"):
            for name, text in jobs(path.name).items():
                with self.subTest(f"{path.name}: {name}"):
                    self.assertRegex(text, r"\n    timeout-minutes: \d+\n")


class RecordedRepliesTest(unittest.TestCase):
    def test_it_can_only_read(self):
        """The weekly comparison has a token that reads, and runs no command
        but the comparison."""
        text = (WORKFLOWS / "recorded-replies.yml").read_text()
        granted = re.findall(r"^ *(?:permissions|[\w-]+): *(?:read|write|none|"
                             r"read-all|write-all)$", text, re.M)
        self.assertEqual(sorted(line.strip() for line in granted),
                         ["contents: read", "issues: read",
                          "pull-requests: read"])
        self.assertEqual(text.count("permissions:"), 1)
        self.assertEqual(re.findall(r"run: (.*)", text),
                         ["python3 testing/recorded_replies.py compare"])


if __name__ == "__main__":
    unittest.main()
