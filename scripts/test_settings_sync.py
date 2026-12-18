#!/usr/bin/env python3
"""Tests for the settings sync check."""
import pathlib
import tempfile
import unittest

import check_settings_sync as sync

REPO = pathlib.Path(__file__).resolve().parent.parent
CONTRACT = """| Key | Meaning | Default | Example (aiclos) |
|---|---|---|---|
| `Verify` | The full command. | same as `Quick checks` | `make verify` |
"""


def problems_for(skill_text, plugin="idoud"):
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "shared").mkdir()
        (root / sync.CONTRACT).write_text(CONTRACT)
        skill = root / "plugins" / plugin / "skills/demo/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text(skill_text)
        return sync.main(root)


class SettingsSyncTest(unittest.TestCase):
    def test_repo_skills_match_contract(self):
        """Every Settings default in this repo equals the contract's."""
        self.assertEqual(sync.main(REPO), [])

    def test_reports_a_differing_default(self):
        """A Settings default that differs from the contract is reported."""
        problems = problems_for(
            "## Settings\n\n| Key | Default |\n|---|---|\n"
            "| `Verify` | `make test` |\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("demo/SKILL.md:5: `Verify`", problems[0])

    def test_checks_every_plugins_skills(self):
        """A skill of another plugin than idoud is checked too."""
        problems = problems_for(
            "## Settings\n\n| Key | Default |\n|---|---|\n"
            "| `Verify` | `make test` |\n", plugin="learner")
        self.assertEqual(len(problems), 1)
        self.assertIn("learner/skills/demo/SKILL.md:5: `Verify`", problems[0])

    def test_reports_a_key_not_in_the_contract(self):
        """A Settings key the contract does not define is reported."""
        problems = problems_for(
            "## Settings\n\n| Key | Default |\n|---|---|\n"
            "| `Verfy` | same as `Quick checks` |\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("`Verfy` is not in", problems[0])

    def test_ignores_tables_outside_settings(self):
        """Key tables in other sections are not Settings defaults."""
        self.assertEqual(problems_for(
            "## Settings\n\n| Key | Default |\n|---|---|\n"
            "| `Verify` | same as `Quick checks` |\n\n"
            "## Output\n\n| `Verify` | something else |\n"), [])


if __name__ == "__main__":
    unittest.main()
