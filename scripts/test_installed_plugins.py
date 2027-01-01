"""Each plugin must work from a copy of its own folder, as it is installed.

The other tests run inside the repository, where a file beside the plugin is
there to be found. Here each `plugins/<name>` is copied alone, and everything
it can be asked to run is started from another directory: its skill scripts,
its `bin/` commands and the commands in its `hooks/hooks.json`.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
PLUGINS = REPO / "plugins"
# A hook may end in these to never fail a session, which would hide the fault.
SILENCERS = re.compile(r"\s*(2>\s*/dev/null|\|\|\s*true)")
# What a shell or Python says when a file or a module is not there, or a script
# does not parse. The exit status cannot tell: Python gives 2 for a missing
# script and a shell for a syntax error, as a block does, and a shell script
# carries on past a failed `source`.
BROKEN = re.compile(
    r"Traceback|No such file|can't open|: not found|command not found"
    r"|[Ss]yntax error")
# Far enough into each hook to read its own files, with no call to a remote:
# the learner hooks act only on a project with this list, and the pin warning
# reads settings and asks only GitHub for tags.
PROJECT = {
    ".claude/learner-paths": "src/**\n",
    ".claude/settings.json": json.dumps({"extraKnownMarketplaces": {
        "idoudali": {"source": {
            "source": "directory", "repo": "o/r", "ref": "v0.0.0"}}}}),
}


RUNNERS = {".py": [sys.executable], ".sh": ["bash"]}


def hook_commands(plugin: pathlib.Path) -> list[str]:
    """The commands of the plugin's `hooks.json`, each one once."""
    config = plugin / "hooks" / "hooks.json"
    if not config.is_file():
        return []
    events = json.loads(config.read_text())["hooks"]
    return list(dict.fromkeys(
        hook["command"] for groups in events.values()
        for group in groups for hook in group["hooks"]))


def programs(plugin: pathlib.Path) -> list[pathlib.Path]:
    """The skill scripts and `bin/` commands of the plugin."""
    scripts = [s for s in plugin.glob("skills/**/*")
               if s.suffix in RUNNERS and not s.name.startswith("test_")]
    return scripts + list(plugin.glob("bin/*"))


class MarketplaceTest(unittest.TestCase):
    def test_entries_name_exactly_the_plugin_folders(self):
        """Each folder in `plugins/` is the `source` of one marketplace entry,
        and no entry names anything else, so every plugin can be installed."""
        listed = json.loads(
            (REPO / ".claude-plugin" / "marketplace.json").read_text())
        sources = [(REPO / entry["source"]).resolve()
                   for entry in listed["plugins"]]
        folders = [p for p in PLUGINS.iterdir() if p.is_dir()]
        self.assertEqual(sorted(sources), sorted(folders))


class InstalledPluginTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = pathlib.Path(temp.name)
        self.project = self.tmp / "project"
        for name, text in PROJECT.items():
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        fake_gh = self.tmp / "fake" / "gh"
        fake_gh.parent.mkdir()
        fake_gh.write_text("#!/bin/sh\n")
        fake_gh.chmod(0o755)
        # Nothing of this session's but PATH, where a newer bash than the
        # system's may be. The fake gh stays ahead of the real one.
        self.env = {
            "PATH": f"{fake_gh.parent}:{pathlib.Path(sys.executable).parent}"
                    f":{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "TMPDIR": str(self.tmp),
        }

    def install(self, plugin: pathlib.Path) -> pathlib.Path:
        # A folder per plugin, so one cannot find another beside it.
        copy = self.tmp / f"only-{plugin.name}" / plugin.name
        # A link stays a link, so one that leaves the plugin leads nowhere.
        shutil.copytree(plugin, copy, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        return copy

    def check(self, args: list[str], allowed: tuple[int, ...],
              env: dict[str, str], stdin: str = "") -> None:
        done = subprocess.run(args, cwd=self.project, env=env, input=stdin,
                              capture_output=True, text=True, timeout=60)
        self.assertIn(done.returncode, allowed, done.stderr)
        # Both: a hook may send its errors to stdout.
        said = done.stdout + done.stderr
        self.assertIsNone(BROKEN.search(said), said)

    def check_programs(self, copy: pathlib.Path) -> None:
        for program in programs(copy):
            link = self.tmp / f"link-to-{program.name}"
            link.unlink(missing_ok=True)
            link.symlink_to(program)
            run = RUNNERS.get(program.suffix, [])
            # A `bin/` command is found on PATH, never through a link.
            for path in (program, link) if run else (program,):
                with self.subTest(str(path.relative_to(self.tmp))):
                    self.check([*run, str(path), "--help"], (0,), self.env)

    def check_hooks(self, copy: pathlib.Path) -> None:
        env = dict(self.env, CLAUDE_PLUGIN_ROOT=str(copy),
                   CLAUDE_PROJECT_DIR=str(self.project),
                   CLAUDE_ENV_FILE=str(self.tmp / "env-file"))
        for command in hook_commands(copy):
            with self.subTest(f"{copy.name}: {command}"):
                # 2 is a block, which an empty event may get.
                self.check(["sh", "-c", SILENCERS.sub("", command)], (0, 2),
                           env, stdin="{}")

    def test_a_hook_that_does_not_parse_is_no_block(self):
        """A shell gives 2 for a syntax error, the status of a block, and the
        check fails all the same."""
        for shell in ("sh", "bash"):
            with self.subTest(shell), self.assertRaises(AssertionError):
                self.check([shell, "-c", "if then"], (0, 2), self.env)

    def test_a_hook_that_misses_a_file_is_no_block(self):
        """A missing file fails the check, though the hook ends with the
        status of a block or sends the error to stdout."""
        for command in ("./missing.sh || exit 2",
                        f"{sys.executable} missing.py 2>&1"):
            with self.subTest(command), self.assertRaises(AssertionError):
                self.check(["sh", "-c", command], (0, 2), self.env)

    def test_each_plugin_runs_from_a_copy_of_itself_alone(self):
        """Every script starts with `--help` and every hook takes an empty
        event without missing a file or a module."""
        plugins = [p for p in PLUGINS.iterdir() if p.is_dir()]
        self.assertTrue(plugins)
        for plugin in plugins:
            copy = self.install(plugin)
            with self.subTest(plugin.name):
                self.assertTrue(programs(copy) or hook_commands(copy))
            self.check_programs(copy)
            self.check_hooks(copy)


if __name__ == "__main__":
    unittest.main()
