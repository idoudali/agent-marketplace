#!/usr/bin/env python3
"""Print the eval run an `idoud` release needs; run nothing.

    python3 scripts/release_evals.py --max-cost-usd <usd>

A skill changed when a file of it, or a module of `plugins/idoud/lib` that its
scripts import, differs between the last `v*` tag and HEAD; test files do not
count. A changed
case counts its skills as changed too. A case covers the skills its `tags` name, since `claude plugin eval`
takes one `--case` glob but any number of `--tag` values.

Exit codes: 0 done, 1 a case has no tag or a wrong one, 2 wrong usage, 3 shallow clone,
4 no tag to compare with, 5 no skill and no case changed.
"""
import argparse
import ast
import os
import pathlib
import re
import subprocess
import sys
from typing import Optional

from check_skill_portability import SCANNED_SKILLS

REPO = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = "plugins/idoud"
RUNS = 3


def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    # Under `git commit`, GIT_DIR and its like name another repository.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", *args], cwd=root, env=env,
                          capture_output=True, text=True)


def changed_files(root: pathlib.Path, tag: str) -> list[pathlib.PurePath]:
    """The plugin's non-test files that differ, relative to the plugin."""
    # Without renames, a moved file counts for where it was and where it is.
    diff = git(root, "diff", "-z", "--name-only", "--no-renames", tag, "HEAD",
               "--", PLUGIN)
    diff.check_returncode()
    paths = [pathlib.PurePath(name).relative_to(PLUGIN)
             for name in diff.stdout.split("\0") if name]
    return [path for path in paths if not path.name.startswith("test_")]


def lib_imports(file: pathlib.Path) -> set[str]:
    """The modules of the shared package `idoud` that `file` imports."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(file.read_bytes())):
        if isinstance(node, ast.ImportFrom):
            # Only the package's own modules import relatively.
            module = ".".join(filter(None, (
                "idoud" if node.level else "", node.module)))
            if module == "idoud":
                found.update(alias.name for alias in node.names)
                continue
            names = [module]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        else:
            continue
        found.update(name.split(".")[1] for name in names
                     if name.startswith("idoud."))
    return found


def affected_modules(plugin: pathlib.Path, changed: set[str]) -> set[str]:
    """`changed` and every module of the package that imports one of them."""
    imports = {file.stem: lib_imports(file)
               for file in (plugin / "lib" / "idoud").glob("*.py")}
    affected = set(changed)
    while True:
        more = {name for name, used in imports.items()
                if used & affected} - affected
        if not more:
            return affected
        affected |= more


def changed_skills(plugin: pathlib.Path,
                   files: list[pathlib.PurePath]) -> set[str]:
    skills = {f.parts[1] for f in files
              if f.parts[0] == "skills" and len(f.parts) > 2}
    modules = affected_modules(plugin, {
        f.stem for f in files
        if f.parts[:2] == ("lib", "idoud") and f.suffix == ".py"})
    for script in plugin.glob("skills/*/**/*.py"):
        if script.name.startswith("test_"):
            continue
        used = lib_imports(script)
        # Every import of the package runs its `__init__`.
        if used & modules or (used and "__init__" in modules):
            skills.add(script.relative_to(plugin).parts[1])
    # A removed skill has nothing left to run.
    return {s for s in skills if (plugin / "skills" / s / "SKILL.md").is_file()}


def cases(plugin: pathlib.Path) -> dict[str, set[str]]:
    """Each eval case's folder, and the tags of its `tags: [...]` line, which
    in a `prompt.md` is in the frontmatter."""
    found = {}
    evals = plugin / "evals"
    for file in sorted([*evals.glob("**/prompt.md"),
                        *evals.glob("**/case.yaml")]):
        if evals / "results" in file.parents:
            continue
        text = file.read_text()
        if file.name == "prompt.md":
            front = re.match(r"---\n(.*?)^---$", text, re.M | re.S)
            text = front[1] if front else ""
        line = re.search(r"^tags:\s*\[(.*)\]", text, re.M)
        tags = line[1].split(",") if line else []
        found[file.parent.relative_to(plugin).as_posix()] = {
            tag.strip().strip("'\"") for tag in tags if tag.strip()}
    return found


def mistagged(plugin: pathlib.Path,
              every: dict[str, set[str]]) -> dict[str, set[str]]:
    """The cases with no tag, or a tag that is no skill, with those tags."""
    skills = {file.parent.name for file in plugin.glob("skills/*/SKILL.md")}
    wrong = {}
    for name, tags in every.items():
        unknown = tags - skills
        if unknown or not tags:
            wrong[name] = unknown
    return wrong


def main(argv: Optional[list[str]] = None, root: pathlib.Path = REPO) -> int:
    parser = argparse.ArgumentParser(
        description="Print the eval run an idoud release needs.")
    parser.add_argument("--max-cost-usd", required=True, type=float,
                        help="cost cap for the printed command")
    cap = parser.parse_args(argv).max_cost_usd

    if git(root, "rev-parse",
           "--is-shallow-repository").stdout.strip() == "true":
        print("shallow clone: the last tag may be missing from its history. "
              "Run `git fetch --unshallow --tags` first.", file=sys.stderr)
        return 3
    described = git(root, "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*",
                    "HEAD")
    if described.returncode:
        print("no v* tag is reachable from HEAD: nothing to compare with. "
              "Run `git fetch --tags` first.", file=sys.stderr)
        return 4
    tag = described.stdout.strip()

    plugin = root / PLUGIN
    every = cases(plugin)
    wrong = mistagged(plugin, every)
    if wrong:
        print("fix `tags: [<skill>]` in these cases: " + ", ".join(
            f"{name} ({', '.join(sorted(tags)) or 'no tag'})"
            for name, tags in wrong.items()), file=sys.stderr)
        return 1

    files = changed_files(root, tag)
    changed = changed_skills(plugin, files)
    # A new or corrected case has to be run, whatever its skill did.
    for name, tags in every.items():
        case = pathlib.PurePath(name)
        if any(case in file.parents for file in files):
            changed |= tags
    if not changed:
        print(f"no skill of {PLUGIN} changed since {tag}, and no eval case: "
              "no eval to run")
        return 5

    selected = {name: tags for name, tags in every.items() if tags & changed}
    covered = changed & set().union(*selected.values())
    missing = sorted(changed & set(SCANNED_SKILLS["idoud"]) - covered)
    print(f"Skills with changed code or cases since {tag}: {', '.join(sorted(changed))}")
    if missing:
        print(f"No eval case: {', '.join(missing)}")
    if not selected:
        print("No changed skill has an eval case: no eval to run")
        return 0
    print("Eval cases:", *selected, sep="\n  ")
    print(f"Agent runs: {RUNS * len(selected)} "
          f"({len(selected)} cases, {RUNS} runs each)")
    print("\nRun from the repo root:\n")
    # No baseline arm without the plugin: it would double the runs, and the
    # release asks only whether the skills still pass.
    print(f"claude plugin eval {PLUGIN} --tag {' '.join(sorted(covered))} "
          f"--runs {RUNS} --ablation none --no-publish --max-cost-usd {cap:g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
