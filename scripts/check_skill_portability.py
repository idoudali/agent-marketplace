#!/usr/bin/env python3
"""Fail if a generic workflow skill, or the code its plugin's scripts share,
hard-codes a repo-specific value."""
import pathlib
import subprocess
import sys

# Skills that must read repo values from AGENTS.md "Agent workflow", by
# plugin.
SCANNED_SKILLS = {
    "idoud": ("plan-issue", "implement-issue", "implement-stack", "land-stack",
              "review-pr", "address-pr-comments", "rust-lint", "rust-style",
              "review-map", "rebase-prs", "pr-sweep"),
    "learner": ("rust-hint", "rust-review"),
}
# Lowercase: lines are matched case-insensitively, and no pattern contains
# another, so a line is reported once per value.
PATTERNS = (
    "aiclos",
    "track:claude",
    "learner-paths",
    "item-list 6",
    "projects/6",
    "mise run",
)
# The values a plugin is built around, which its own skills may name.
ALLOWED = {"learner": ("learner-paths",)}


def tracked_files(base: pathlib.Path) -> list[pathlib.Path]:
    """The files git tracks under `base`. Untracked files (bytecode, a
    tool's cache, an editor's swap file) never ship, so they are not
    scanned."""
    out = subprocess.run(["git", "-C", str(base), "ls-files", "-z", "--", "."],
                         check=True, capture_output=True, text=True).stdout
    return sorted(base / name for name in out.split("\0") if name)


def main(root: pathlib.Path) -> list[str]:
    """Return one `file:line:pattern` entry per repo-specific value found,
    and one `dir: missing` entry per scanned skill without a directory."""
    problems = []
    for plugin, skills in SCANNED_SKILLS.items():
        patterns = [p for p in PATTERNS if p not in ALLOWED.get(plugin, ())]
        home = root / "plugins" / plugin
        bases = [home / "skills" / skill for skill in skills]
        if (home / "lib").is_dir():
            bases.append(home / "lib")
        for base in bases:
            if not base.is_dir():
                problems.append(f"{base.relative_to(root)}: missing")
                continue
            for path in tracked_files(base):
                if not path.is_file():
                    continue
                lines = path.read_text(errors="replace").splitlines()
                for number, line in enumerate(lines, 1):
                    for pattern in patterns:
                        if pattern in line.lower():
                            rel = path.relative_to(root)
                            problems.append(f"{rel}:{number}:{pattern}")
    return problems


if __name__ == "__main__":
    found = main(pathlib.Path(__file__).resolve().parent.parent)
    if found:
        sys.exit("repo-specific values in generic skills:\n" + "\n".join(found))
