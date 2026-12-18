#!/usr/bin/env python3
"""Tests for the skills-listed check."""
import pathlib
import tempfile
import unittest

import check_skills_listed as listed

REPO = pathlib.Path(__file__).resolve().parent.parent
CONTRACT = "| Key | Meaning |\n|---|---|\n| `Verify` | The full command. |\n"


SETTINGS = f"\n{listed.KEYS_SECTION}\n\n| Skill | Keys |\n|---|---|\n| `a:x` | `Verify` |\n"


def problems_for(skills, readme_body, contract=CONTRACT, settings=True):
    """Run the check on a temp repo with the given `plugin/skill` dirs."""
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for skill in skills:
            (root / "plugins" / skill.replace("/", "/skills/")).mkdir(
                parents=True)
        (root / "shared").mkdir()
        (root / listed.CONTRACT).write_text(contract)
        if settings and listed.KEYS_SECTION not in readme_body:
            readme_body += SETTINGS
        (root / "README.md").write_text(readme_body)
        return listed.main(root)


def section(*rows):
    body = "\n".join(f"| `{row}` | entrypoint | text |" for row in rows)
    return f"# T\n\n## Skills by goal\n\n| Skill | Role | Use |\n|---|---|---|\n{body}\n\n## Next\n"



class SkillsListedTest(unittest.TestCase):
    def test_repo_lists_every_skill_once(self):
        """The real README lists every real skill exactly once."""
        self.assertEqual(listed.main(REPO), [])

    def test_passes_when_each_skill_is_listed_once(self):
        self.assertEqual(
            problems_for(["a/x", "a/y"], section("a:x", "a:y")), [])

    def test_reports_a_skill_missing_from_the_section(self):
        problems = problems_for(["a/x", "a/y"], section("a:x"))
        self.assertEqual(len(problems), 1)
        self.assertIn("`a:y`", problems[0])
        self.assertIn("missing", problems[0])
        self.assertIn("add a row", problems[0])

    def test_reports_a_skill_listed_twice(self):
        problems = problems_for(["a/x"], section("a:x", "a:x"))
        self.assertEqual(len(problems), 1)
        self.assertIn("`a:x`", problems[0])
        self.assertIn("twice", problems[0])

    def test_reports_a_row_without_a_skill_directory(self):
        problems = problems_for(["a/x"], section("a:x", "a:gone"))
        self.assertEqual(len(problems), 1)
        self.assertIn("`a:gone`", problems[0])

    def test_a_row_outside_the_section_does_not_count(self):
        body = section("a:x") + "\n| `a:y` | entrypoint | text |\n"
        self.assertEqual(len(problems_for(["a/x", "a/y"], body)), 1)

    def test_same_skill_name_in_two_plugins_is_two_skills(self):
        self.assertEqual(
            problems_for(["a/x", "b/x"], section("a:x", "b:x")), [])

    def test_reports_a_missing_section(self):
        problems = problems_for(["a/x"], "# T\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("Skills by goal", problems[0])

    def test_reports_a_settings_key_not_in_the_contract(self):
        body = (section("a:x") + "\n## Repo settings\n\n"
                "| Skill | Keys |\n|---|---|\n"
                "| `a:x` | `Verify`, `Nope` |\n")
        problems = problems_for(["a/x"], body)
        self.assertEqual(len(problems), 1)
        self.assertIn("`Nope`", problems[0])

    def test_reports_a_missing_settings_section(self):
        problems = problems_for(["a/x"], section("a:x"), settings=False)
        self.assertEqual(len(problems), 1)
        self.assertIn("Repo settings", problems[0])

    def test_reports_a_settings_section_without_rows(self):
        body = section("a:x") + f"\n{listed.KEYS_SECTION}\n\nno table\n"
        problems = problems_for(["a/x"], body)
        self.assertEqual(len(problems), 1)
        self.assertIn("Repo settings", problems[0])

    def test_a_valid_key_passes_with_the_section_present(self):
        body = section("a:x") + SETTINGS
        self.assertEqual(problems_for(["a/x"], body), [])

    def test_reports_a_role_that_is_not_entrypoint_or_helper(self):
        for role in ("", " helperr", " Helper"):
            body = ("# T\n\n## Skills by goal\n\n"
                    + f"| `a:x` |{role} | text |\n")
            problems = problems_for(["a/x"], body)
            self.assertEqual(len(problems), 1, role)
            self.assertIn("malformed", problems[0])

    def test_reports_a_row_without_the_closing_pipe_as_malformed(self):
        body = "# T\n\n## Skills by goal\n\n| `a:x` | helper | text\n"
        problems = problems_for(["a/x"], body)
        self.assertEqual(len(problems), 1)
        self.assertIn("malformed", problems[0])
        self.assertNotIn("missing", problems[0])

    def test_a_heading_inside_a_code_fence_does_not_end_the_section(self):
        body = (section("a:x") + f"\n{listed.KEYS_SECTION}\n\n"
                "```markdown\n## Agent workflow\n```\n\n"
                "| Skill | Keys |\n|---|---|\n| `a:x` | `Nope` |\n")
        problems = problems_for(["a/x"], body)
        self.assertEqual(len(problems), 1)
        self.assertIn("`Nope`", problems[0])


if __name__ == "__main__":
    unittest.main()
