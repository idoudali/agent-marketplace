#!/usr/bin/env python3
"""Fail if the README's "Skills by goal" section does not list every skill
under plugins/*/skills/ exactly once, or if its "Repo settings" key table
names a key that shared/agent-workflow.md lacks.

A skill is listed by a table row whose first cell is `<plugin>:<skill>`, so
a new skill needs one row in the group it belongs to, and nothing else."""
import pathlib
import re
import sys
from collections import Counter

CONTRACT = "shared/agent-workflow.md"
SKILLS_SECTION = "## Skills by goal"
KEYS_SECTION = "## Repo settings"
SKILL_ROW = re.compile(r"^\| `([a-z0-9-]+:[a-z0-9-]+)` \|(.*)\|$")
KEY_ROW = re.compile(r"^\| `([^`]+)` \|")


def section_lines(text: str, heading: str) -> list[tuple[int, str]]:
    """The (line number, line) pairs under `heading`, up to the next `## `."""
    inside = False
    kept = []
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            inside = line.strip() == heading
        elif inside:
            kept.append((number, line.strip()))
    return kept


def skill_ids(root: pathlib.Path) -> set[str]:
    """`<plugin>:<skill>` for each directory under plugins/*/skills/."""
    return {f"{path.parent.parent.name}:{path.name}"
            for path in (root / "plugins").glob("*/skills/*") if path.is_dir()}


def key_problems(root: pathlib.Path, readme: str) -> list[str]:
    """One entry per key in the settings table that the contract lacks."""
    contract = {match.group(1)
                for line in (root / CONTRACT).read_text().splitlines()
                if (match := KEY_ROW.match(line))}
    problems = []
    for number, line in section_lines(readme, KEYS_SECTION):
        row = SKILL_ROW.match(line)
        if row:
            problems += [f"README.md:{number}: `{key}` is not in {CONTRACT}"
                         for key in re.findall(r"`([^`]+)`", row.group(2))
                         if key not in contract]
    return problems


def main(root: pathlib.Path) -> list[str]:
    """Return one entry per skill missing from or repeated in the skills
    section, per row naming no skill directory, and per settings key the
    contract lacks."""
    readme = (root / "README.md").read_text()
    rows = [(number, match.group(1))
            for number, line in section_lines(readme, SKILLS_SECTION)
            if (match := SKILL_ROW.match(line))]
    if not rows:
        return [f"README.md: no `{SKILLS_SECTION}` rows found"]
    counts = Counter(skill for _, skill in rows)
    existing = skill_ids(root)
    problems = [f"README.md: `{skill}` is missing from {SKILLS_SECTION!r}"
                for skill in sorted(existing - counts.keys())]
    for number, skill in rows:
        if skill not in existing:
            problems.append(f"README.md:{number}: `{skill}` has no skill directory")
    problems += [f"README.md: `{skill}` is listed twice in {SKILLS_SECTION!r}"
                 for skill, count in sorted(counts.items()) if count > 1]
    return problems + key_problems(root, readme)


if __name__ == "__main__":
    found = main(pathlib.Path(__file__).resolve().parent.parent)
    if found:
        sys.exit("README skill list is out of step:\n" + "\n".join(found))
