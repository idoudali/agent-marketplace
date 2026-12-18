#!/usr/bin/env python3
"""Tests for the learner plugin's guard and unlock hooks: with a
`.claude/learner-paths` in the project, an edit under one of its globs is
refused until the owner types the exact unlock message; without the file,
the hooks do nothing."""
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

from learner_bash3 import BASH3, SKIP_REASON

PLUGIN = pathlib.Path(__file__).resolve().parent.parent / "plugins/learner"
GUARD = PLUGIN / "hooks/guard-learner-code.sh"
REQUIRE_BASH = PLUGIN / "hooks/require-bash.sh"
UNLOCK = PLUGIN / "hooks/learner-unlock.sh"
LEARNER_PATHS = ("# the learner's code\nsrc/**\ncrates/core/**\n\n"
                 "!src/**/tests.rs\n")
UNLOCK_VARS = ("LEARNER_CLAUDE_MAY_WRITE", "AICLOS_CLAUDE_MAY_WRITE")
# Test-only override of the bash version the hooks check (`major.minor`), so
# the tests need no bash 3.2 binary: see hooks/require-bash.sh.
BASH_OVERRIDE = "LEARNER_TEST_BASH_VERSION"


class BashVersionTest(unittest.TestCase):
    """learner_bash_version REAL_MAJOR REAL_MINOR OVERRIDE: the override
    may only lower the version, and only when it is a well-formed
    `major.minor`."""

    def version(self, major, minor, override):
        script = f'source "$1"; learner_bash_version {major} {minor} "$2"'
        return subprocess.run(["bash", "-c", script, "x", str(REQUIRE_BASH),
                               override], text=True, capture_output=True
                              ).stdout.strip()

    def test_a_lower_override_is_taken(self):
        self.assertEqual(self.version(5, 2, "3.2"), "3.2")
        self.assertEqual(self.version(5, 2, "4.2"), "4.2")
        self.assertEqual(self.version(4, 4, "4.3"), "4.3")

    def test_a_higher_equal_or_malformed_override_changes_nothing(self):
        for override in ("5.2", "5.3", "6.0", "99.0", "junk", "4.x", "x.1",
                         "", "4", "4.", ".3", "4.3.1", "-1.0", "3.2 ; true"):
            for real in ((3, 2), (5, 2)):
                self.assertEqual(self.version(*real, override),
                                 "%d.%d" % real, (real, override))


@unittest.skipUnless(BASH3, SKIP_REASON)
class RealBash3Test(unittest.TestCase):
    """The guard, run by a real bash 3.x with no override: it must reach the
    version check without a bash 4 line before it, and refuse with exit 2."""

    def run_guard(self, learner_paths):
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / ".claude").mkdir()
            if learner_paths:
                (pathlib.Path(tmp) / ".claude/learner-paths").write_text("src/**\n")
            env = {k: v for k, v in os.environ.items()
                   if k not in UNLOCK_VARS + (BASH_OVERRIDE,)}
            env.update(CLAUDE_PROJECT_DIR=tmp, TMPDIR=tmp)
            return subprocess.run(
                [BASH3, str(GUARD)], text=True, capture_output=True, env=env,
                input=json.dumps({"session_id": "s1", "tool_name": "Edit",
                                  "tool_input": {"file_path": f"{tmp}/src/a.rs"}}))

    def test_refuses_in_a_guarded_project(self):
        result = self.run_guard(True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("bash 4.3", result.stderr)

    def test_an_unguarded_project_exits_first(self):
        self.assertEqual(self.run_guard(False).returncode, 0)

    def test_the_unlock_and_path_hooks_parse(self):
        for hook in (UNLOCK, PLUGIN / "hooks/gh-shim-path.sh"):
            self.assertEqual(subprocess.run(
                [BASH3, "-n", str(hook)]).returncode, 0, hook.name)


class LearnerGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = pathlib.Path(tmp.name) / "project"
        (self.project / ".claude").mkdir(parents=True)
        (self.project / ".claude/learner-paths").write_text(LEARNER_PATHS)
        self.tmpdir = pathlib.Path(tmp.name) / "tmp"
        self.tmpdir.mkdir()
        self.env = {name: value for name, value in os.environ.items()
                    if name not in UNLOCK_VARS}
        self.env.update(CLAUDE_PROJECT_DIR=str(self.project),
                        TMPDIR=str(self.tmpdir))

    def hook(self, script, event):
        return subprocess.run(["bash", str(script)], input=json.dumps(event),
                              text=True, capture_output=True, env=self.env)

    def edit(self, path, session="s1", tool="Edit", raw=False):
        """The guard's exit code for `tool` writing `path`, relative to the
        project, or given to the tool as written when `raw`."""
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        target = str(path) if raw else f"{self.project}/{path}"
        return self.hook(GUARD, {"session_id": session, "tool_name": tool,
                                 "tool_input": {key: target}})

    def prompt(self, text, session="s1"):
        return self.hook(UNLOCK, {"session_id": session,
                                  "hook_event_name": "UserPromptSubmit",
                                  "prompt": text})

    def session_event(self, event, session="s1"):
        return self.hook(UNLOCK, {"session_id": session,
                                  "hook_event_name": event})

    def test_refuses_on_bash_older_than_4_3_instead_of_failing_open(self):
        for version in ("3.2", "4.2"):
            self.env[BASH_OVERRIDE] = version
            result = self.edit("tests/cli.rs")
            self.assertEqual(result.returncode, 2, version)
            self.assertIn("bash 4.3", result.stderr)

    def test_runs_on_bash_4_3_and_later(self):
        for version in ("4.3", "5.2"):
            self.env[BASH_OVERRIDE] = version
            self.assertEqual(self.edit("tests/cli.rs").returncode, 0, version)
            self.assertEqual(self.edit("src/lib.rs").returncode, 2, version)

    def test_the_override_never_loosens_the_check(self):
        # On this bash (4.3 or later) a higher or malformed override must
        # change nothing; the pure comparison is in BashVersionTest.
        for value in ("5.0", "99.0", "junk", "4.x", "", "9"):
            self.env[BASH_OVERRIDE] = value
            self.assertEqual(self.edit("tests/cli.rs").returncode, 0, value)
            self.assertEqual(self.edit("src/lib.rs").returncode, 2, value)

    def test_an_unguarded_project_ignores_the_bash_version(self):
        (self.project / ".claude/learner-paths").unlink()
        self.env[BASH_OVERRIDE] = "3.2"
        self.assertEqual(self.edit("src/lib.rs").returncode, 0)

    def test_refuses_an_edit_under_a_learner_glob(self):
        result = self.edit("src/lib.rs")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unlock learner paths", result.stderr)

    def test_refuses_another_spelling_of_a_learner_path(self):
        for path in ("crates//core/lib.rs", "crates/./core/lib.rs",
                     "crates/x/../core/lib.rs"):
            self.assertEqual(self.edit(path).returncode, 2, path)

    def test_refuses_a_learner_path_in_any_form(self):
        for path in ("src/lib.rs",  # relative, as the tool got it
                     f"{self.project}/.claude/worktrees/x/src/lib.rs",
                     "/elsewhere/checkout/src/lib.rs",
                     "C:\\Users\\me\\project\\src\\lib.rs"):
            self.assertEqual(self.edit(path, raw=True).returncode, 2, path)

    def test_reads_a_list_with_crlf_endings(self):
        (self.project / ".claude/learner-paths").write_bytes(
            LEARNER_PATHS.replace("\n", "\r\n").encode())
        self.assertEqual(self.edit("src/lib.rs").returncode, 2)
        self.assertEqual(self.edit("src/cmd/tests.rs").returncode, 0)

    def test_a_session_id_with_other_characters_finds_no_marker(self):
        self.prompt("unlock learner paths", session="s1")
        self.assertEqual(self.edit(
            "src/lib.rs", session="../claude-learner-unlock/s1").returncode, 2)
        self.assertEqual(self.prompt("unlock learner paths",
                                     session="../s2").stdout, "")
        self.assertEqual(sorted(p.name for p in self.tmpdir.rglob("*")),
                         ["claude-learner-unlock", "s1"])

    def test_refuses_every_edit_tool(self):
        for tool in ("Write", "MultiEdit", "NotebookEdit"):
            self.assertEqual(self.edit("src/a/b.rs", tool=tool).returncode,
                             2, tool)

    def test_allows_an_exception_glob(self):
        self.assertEqual(self.edit("src/cmd/tests.rs").returncode, 0)

    def test_allows_a_path_outside_the_globs(self):
        self.assertEqual(self.edit("tests/cli.rs").returncode, 0)

    def test_exact_unlock_message_lifts_the_refusal(self):
        self.assertIn("unlocked", self.prompt("unlock learner paths").stdout)
        self.assertEqual(self.edit("src/lib.rs").returncode, 0)

    def test_unlock_ignores_case_and_surrounding_space(self):
        self.prompt("  Unlock Learner Paths\n")
        self.assertEqual(self.edit("src/lib.rs").returncode, 0)

    def test_unlock_holds_for_that_session_only(self):
        self.prompt("unlock learner paths", session="s1")
        self.assertEqual(self.edit("src/lib.rs", session="s2").returncode, 2)

    def test_a_longer_message_with_the_phrase_unlocks_nothing(self):
        for text in ("please unlock learner paths",
                     "unlock learner paths\n\nthen fix the parser",
                     "<event>unlock learner paths</event>"):
            self.assertEqual(self.prompt(text).stdout, "", text)
            self.assertEqual(self.edit("src/lib.rs").returncode, 2, text)

    def test_a_prompt_to_a_subagent_or_teammate_unlocks_nothing(self):
        result = self.hook(UNLOCK, {"session_id": "s1", "agent_id": "a1",
                                    "agent_type": "general-purpose",
                                    "hook_event_name": "UserPromptSubmit",
                                    "prompt": "unlock learner paths"})
        self.assertNotIn("unlocked", result.stdout)
        self.assertEqual(self.edit("src/lib.rs").returncode, 2)

    def test_a_main_session_agent_type_alone_still_unlocks(self):
        """`claude --agent` sets agent_type on the main conversation's
        prompts too; only agent_id marks a subagent or teammate."""
        self.hook(UNLOCK, {"session_id": "s1", "agent_type": "reviewer",
                           "hook_event_name": "UserPromptSubmit",
                           "prompt": "unlock learner paths"})
        self.assertEqual(self.edit("src/lib.rs").returncode, 0)

    def test_lock_message_restores_the_refusal(self):
        self.prompt("unlock learner paths")
        self.assertIn("locked", self.prompt("lock learner paths").stdout)
        self.assertEqual(self.edit("src/lib.rs").returncode, 2)

    def test_a_new_resumed_or_ended_session_is_locked(self):
        for event in ("SessionStart", "SessionEnd"):
            self.prompt("unlock learner paths")
            self.session_event(event)
            self.assertEqual(self.edit("src/lib.rs").returncode, 2, event)

    def test_an_edit_tool_cannot_write_the_unlock_marker(self):
        marker = self.tmpdir / "claude-learner-unlock/s1"
        self.assertEqual(self.edit(marker, tool="Write", raw=True).returncode, 2)

    def test_an_edit_tool_cannot_change_the_list_until_unlocked(self):
        for tool in ("Write", "Edit"):
            self.assertEqual(
                self.edit(".claude/learner-paths", tool=tool).returncode, 2, tool)
        self.prompt("unlock learner paths")
        self.assertEqual(self.edit(".claude/learner-paths").returncode, 0)

    def test_the_environment_variable_unlocks_the_whole_run(self):
        self.env["LEARNER_CLAUDE_MAY_WRITE"] = "1"
        self.assertEqual(self.edit("src/lib.rs").returncode, 0)

    def test_the_older_variable_name_still_unlocks(self):
        self.env["AICLOS_CLAUDE_MAY_WRITE"] = "1"
        self.assertEqual(self.edit("src/lib.rs").returncode, 0)

    def test_without_learner_paths_the_hooks_do_nothing(self):
        (self.project / ".claude/learner-paths").unlink()
        for result in (self.edit("src/lib.rs"),
                       self.prompt("unlock learner paths"),
                       self.prompt("lock learner paths"),
                       self.session_event("SessionStart")):
            self.assertEqual(
                (result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(list(self.tmpdir.iterdir()), [])


class LearnerWiringTest(unittest.TestCase):
    """hooks.json runs the guard on every edit tool, and the unlock hook on
    each prompt, at session start (new or resumed) and at session end."""

    def setUp(self):
        self.hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]

    def matchers(self, event, script):
        return [entry.get("matcher", "") for entry in self.hooks[event]
                if any(script in hook["command"] for hook in entry["hooks"])]

    def test_guard_runs_on_every_edit_tool(self):
        [matcher] = self.matchers("PreToolUse", "guard-learner-code.sh")
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            self.assertRegex(tool, f"^({matcher})$")
        self.assertNotRegex("Read", f"^({matcher})$")

    def test_unlock_runs_on_prompts_and_session_boundaries(self):
        self.assertEqual(self.matchers("UserPromptSubmit", "learner-unlock.sh"), [""])
        self.assertEqual(self.matchers("SessionEnd", "learner-unlock.sh"), [""])
        [start] = self.matchers("SessionStart", "learner-unlock.sh")
        for source in ("startup", "resume"):
            self.assertTrue(re.fullmatch(start, source), source)

    def test_commands_use_the_plugin_root(self):
        for entries in self.hooks.values():
            for entry in entries:
                for hook in entry["hooks"]:
                    self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/", hook["command"])


if __name__ == "__main__":
    unittest.main()
