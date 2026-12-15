#!/usr/bin/env python3
"""Fail if a skill's Settings table gives a key another default than the
contract, shared/agent-workflow.md: installed skills carry their own copy
of the defaults, so the copies must not drift."""
import pathlib
import re
import sys

CONTRACT = "shared/agent-workflow.md"
ROW = re.compile(r"^\| `([^`]+)` \| (.*) \|$")


def table_rows(lines):
    """Yield (line number, key, cells) for each `| `Key` | ... |` row."""
    for number, line in enumerate(lines, 1):
        match = ROW.match(line.strip())
        if match:
            yield number, match.group(1), match.group(2).split(" | ")


def contract_defaults(text: str) -> dict[str, str]:
    """Map each key of the contract's table to its Default column."""
    return {key: cells[1]
            for _, key, cells in table_rows(text.splitlines())
            if len(cells) == 3}


def settings_lines(text: str) -> list[str]:
    """The lines of the `## Settings` section; other lines become blank,
    so line numbers still match the file."""
    inside = False
    kept = []
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Settings"
        kept.append(line if inside else "")
    return kept


def main(root: pathlib.Path) -> list[str]:
    """Return one entry per Settings default that the contract lacks or
    gives differently."""
    defaults = contract_defaults((root / CONTRACT).read_text())
    problems = []
    for skill in sorted((root / "plugins/idoud/skills").glob("*/SKILL.md")):
        rel = skill.relative_to(root)
        rows = table_rows(settings_lines(skill.read_text()))
        for number, key, cells in rows:
            if key not in defaults:
                problems.append(f"{rel}:{number}: `{key}` is not in {CONTRACT}")
            elif cells != [defaults[key]]:
                problems.append(f"{rel}:{number}: `{key}` default differs "
                                f"from {CONTRACT}: {defaults[key]}")
    return problems


if __name__ == "__main__":
    found = main(pathlib.Path(__file__).resolve().parent.parent)
    if found:
        sys.exit("Settings defaults out of sync:\n" + "\n".join(found))
