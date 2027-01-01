#!/usr/bin/env python3
"""Tests for the skill portability check."""
import os
import pathlib
import subprocess
import tempfile
import unittest

import check_skill_portability as portability

# A git hook (pre-commit) exports these for the outer repo; the temporary
# repos must not inherit them.
for name in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE"):
    os.environ.pop(name, None)

REPO = pathlib.Path(__file__).resolve().parent.parent
SENTENCE = ('The rules below apply only in a repo whose AGENTS.md has an '
            '"Agent workflow" section.')


def skill_problems(plugin, skill, text, untracked=None):
    """The check's findings for a repo whose `plugin`'s `skill` has a
    tracked `SKILL.md` holding `text`, and an untracked file holding
    `untracked`."""
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for name, others in portability.SCANNED_SKILLS.items():
            for other in others:
                (root / "plugins" / name / "skills" / other).mkdir(parents=True)
        path = root / "plugins" / plugin / "skills" / skill / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
        if untracked is not None:
            cache = path.parent / ".pytest_cache" / "README.md"
            cache.parent.mkdir()
            cache.write_text(untracked)
        return portability.main(root)


class PortabilityTest(unittest.TestCase):
    def test_flags_repo_value(self):
        problems = skill_problems("idoud", "implement-issue",
                                  "Intro\n\ngh project item-list 6\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("implement-issue/SKILL.md:3:item-list 6", problems[0])

    def test_passes_settings_reference(self):
        text = 'Read `AGENTS.md` "Agent workflow", key `Project`.\n'
        self.assertEqual(
            skill_problems("idoud", "implement-issue", text), [])

    def test_reports_each_value_once_in_any_case(self):
        """A line naming the repo in any case is reported once."""
        problems = skill_problems("idoud", "implement-issue",
                                  "See idoudali/AICLOS for Aiclos rules\n")
        self.assertEqual(problems,
                         ["plugins/idoud/skills/implement-issue/SKILL.md"
                          ":1:aiclos"])

    def test_ignores_untracked_files(self):
        """A file git does not track, such as a tool's cache, never ships,
        so a repo-specific value in it is not reported."""
        self.assertEqual(
            skill_problems("idoud", "review-map", "Intro\n",
                           untracked="aiclos\n"), [])

    def test_ignores_other_skills(self):
        self.assertEqual(
            skill_problems("idoud", "commit-message", "aiclos\n"), [])

    def test_flags_repo_value_in_the_shared_code(self):
        """A repo-specific value in a plugin's `lib/` is reported."""
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "plugins/idoud/lib/idoud/github.py")
            path.parent.mkdir(parents=True)
            path.write_text("# as aiclos does\n")
            subprocess.run(["git", "init", "-q", tmp], check=True)
            subprocess.run(["git", "-C", tmp, "add", "-A"], check=True)
            problems = portability.main(pathlib.Path(tmp))
        self.assertIn("plugins/idoud/lib/idoud/github.py:1:aiclos", problems)

    def test_a_learner_skill_may_name_the_learner_paths(self):
        """The learner plugin is built around .claude/learner-paths, so its
        skills may name it; a repo name is still flagged there."""
        problems = skill_problems(
            "learner", "rust-review",
            "Read .claude/learner-paths\nas aiclos does\n")
        self.assertEqual(problems, ["plugins/learner/skills/rust-review"
                                    "/SKILL.md:2:aiclos"])

    def test_a_workflow_skill_may_not_name_the_learner_paths(self):
        problems = skill_problems("idoud", "review-pr",
                                  "Read .claude/learner-paths\n")
        self.assertEqual(problems, ["plugins/idoud/skills/review-pr"
                                    "/SKILL.md:1:learner-paths"])

    def test_rules_are_conditional(self):
        for name in ("shared/AGENTS-common.md",
                     "plugins/house-rules/hooks/rules.md"):
            lines = (REPO / name).read_text().splitlines()
            self.assertEqual(lines.count(SENTENCE), 1, name)
            at = lines.index(SENTENCE)
            self.assertTrue(lines[at + 2].startswith("- "), name)

    def test_missing_scanned_skill_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = portability.main(pathlib.Path(tmp))
        self.assertIn("plugins/idoud/skills/rust-lint: missing", problems)
        self.assertEqual(len(problems), sum(
            len(skills) for skills in portability.SCANNED_SKILLS.values()))


if __name__ == "__main__":
    unittest.main()
