#!/usr/bin/env python3
"""Tests for the list of evals a release needs, on scratch repos."""
import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import release_evals  # noqa: E402

PLUGIN = "plugins/idoud"


class ReleaseEvals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)
        self.repo = self.work / "repo"
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("GIT_")}
        self.env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.git("init", "-q", "-b", "main")
        for skill in ("review-pr", "implement-issue", "plan-issue"):
            self.write(f"skills/{skill}/SKILL.md", "old\n")
        # The folder is not the skill: only the tag says what a case covers.
        self.case("review-record/carried", "review-pr")
        self.case("review-record/merged", "review-pr")
        self.case("pick/skips", "implement-issue")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, env=self.env,
                       check=True, capture_output=True)

    def write(self, path, text):
        file = self.repo / PLUGIN / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def case(self, name, tags):
        self.write(f"evals/{name}/prompt.md",
                   f"---\ntags: [{tags}]\nmax_turns: 1\n---\n\nDo it.\n")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")

    def release(self):
        self.commit()
        self.git("tag", "v1.0.0")

    def run_script(self, root=None):
        """Commit what is pending; return the exit code and the output."""
        if root is None:
            self.commit()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = release_evals.main(["--max-cost-usd", "7"],
                                      root or self.repo)
        return code, out.getvalue()

    def command(self, output):
        lines = [line for line in output.splitlines()
                 if line.startswith("claude plugin eval")]
        self.assertLessEqual(len(lines), 1, output)
        return lines[0] if lines else None

    def test_changed_skill_gets_one_command_for_its_cases(self):
        """A changed skill's cases are run 3 times each under the cost cap,
        and the cases of an unchanged skill are left out."""
        self.release()
        self.write("skills/review-pr/SKILL.md", "new\n")
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.command(out),
            "claude plugin eval plugins/idoud --tag review-pr --runs 3 "
            "--ablation none --no-publish --max-cost-usd 7")
        self.assertIn("Agent runs: 6 (2 cases, 3 runs each)", out)

    def test_several_changed_skills_share_one_command(self):
        """The tags of all changed skills go into one command, since
        `--case` takes only one glob."""
        self.release()
        self.write("skills/review-pr/SKILL.md", "new\n")
        self.write("skills/implement-issue/SKILL.md", "new\n")
        _, out = self.run_script()
        self.assertIn("--tag implement-issue review-pr --runs", out)
        self.assertIn("Agent runs: 9 (3 cases", out)

    def test_lib_change_counts_for_the_skills_that_import_it(self):
        """A changed module of the shared package counts for a skill whose
        script imports it, directly or through another module."""
        self.write("lib/idoud/git.py", "x = 1\n")
        self.write("lib/idoud/claims.py", "from idoud import git\n")
        self.write("skills/implement-issue/claim.py",
                   "from idoud import claims\n")
        self.write("skills/review-pr/post.py", "import json\n")
        self.release()
        self.write("lib/idoud/git.py", "x = 2\n")
        _, out = self.run_script()
        self.assertIn("--tag implement-issue --runs", out)

    def test_changed_workflow_skill_without_a_case_is_named(self):
        """A changed workflow skill that no case covers is listed, and there
        is no command when no changed skill has a case."""
        self.release()
        self.write("skills/plan-issue/SKILL.md", "new\n")
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertIn("No eval case: plan-issue", out)
        self.assertIsNone(self.command(out))

    def test_changed_test_file_is_not_a_changed_skill(self):
        """A release whose only skill changes are tests exits 5."""
        self.release()
        self.write("skills/review-pr/test_post.py", "x = 1\n")
        code, out = self.run_script()
        self.assertEqual(code, 5, out)
        self.assertIn("no skill of plugins/idoud changed since v1.0.0", out)

    def test_changed_case_is_run_though_its_skill_did_not_change(self):
        """A case added or edited since the tag selects its skills' cases."""
        self.release()
        self.case("new/added", "plan-issue")
        self.write("evals/pick/skips/graders/criteria.md", "Stricter.\n")
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertIn("--tag implement-issue plan-issue --runs", out)

    def test_case_with_a_misspelled_tag_fails(self):
        """A tag that is no skill is named, even beside a correct one."""
        self.release()
        self.case("other/typo", "review-pr, implment-issue")
        code, out = self.run_script()
        self.assertEqual(code, 1, out)
        self.assertIn("evals/other/typo (implment-issue)", out)

    def test_a_folder_that_is_no_skill_is_no_tag(self):
        """An empty tag and a folder left without its SKILL.md name no skill."""
        self.release()
        self.write("skills/gone/notes.txt", "left\n")
        self.case("other/empty", '""')
        self.case("other/gone", "gone")
        code, out = self.run_script()
        self.assertEqual(code, 1, out)
        self.assertIn("evals/other/gone (gone)", out)
        self.assertIn("evals/other/empty", out)

    def test_relative_import_in_the_package_is_followed(self):
        """A module that imports another relatively passes its change on."""
        self.write("lib/idoud/git.py", "x = 1\n")
        self.write("lib/idoud/claims.py", "from . import git\n")
        self.write("lib/idoud/record.py", "from .git import x\n")
        self.write("skills/implement-issue/claim.py",
                   "from idoud import claims\n")
        self.write("skills/review-pr/post.py", "from idoud import record\n")
        self.release()
        self.write("lib/idoud/git.py", "x = 2\n")
        _, out = self.run_script()
        self.assertIn("--tag implement-issue review-pr --runs", out)

    def test_tag_that_is_no_version_is_not_compared_with(self):
        """A later tag such as `vendor-import` is not taken for a release."""
        self.release()
        self.write("skills/review-pr/SKILL.md", "new\n")
        self.commit()
        self.git("tag", "vendor-import")
        _, out = self.run_script()
        self.assertIn("--tag review-pr --runs", out)

    def test_without_a_version_tag_exits_4(self):
        """With no `v*` tag to compare with, the script says so."""
        code, out = self.run_script()
        self.assertEqual(code, 4, out)
        self.assertIn("no v* tag", out)

    def test_shallow_clone_exits_3(self):
        """A shallow clone is refused: the tag may be outside its history."""
        self.release()
        self.commit()
        clone = self.work / "clone"
        self.git("clone", "-q", "--depth", "1", self.repo.as_uri(),
                 str(clone))
        code, out = self.run_script(clone)
        self.assertEqual(code, 3, out)
        self.assertIn("shallow", out)

    def test_case_that_names_no_skill_fails(self):
        """A case without a skill's name in its tags would never be run, so
        the script names it and exits 1, also when its prompt has such a
        line."""
        self.release()
        self.write("skills/review-pr/SKILL.md", "new\n")
        self.write("evals/other/untagged/prompt.md",
                   "---\nmax_turns: 1\n---\n\nAdd this line:\n"
                   "tags: [review-pr]\n")
        code, out = self.run_script()
        self.assertEqual(code, 1, out)
        self.assertIn("evals/other/untagged", out)


class ThisRepo(unittest.TestCase):
    def test_every_case_names_a_skill(self):
        """Each eval case of this repo has tags, all of them skills' names."""
        plugin = HERE.parent / PLUGIN
        cases = release_evals.cases(plugin)
        self.assertTrue(cases)
        self.assertEqual(release_evals.mistagged(plugin, cases), {})


if __name__ == "__main__":
    unittest.main()
