#!/usr/bin/env python3
"""Tests for run_tests.py, on test files planted in a scratch repo."""
import contextlib
import io
import os
import pathlib
import subprocess
import tempfile
import unittest

import run_tests

PASSES = """import unittest
class T(unittest.TestCase):
    def test_a(self): pass
    def test_b(self): pass
"""
FAILS = """import unittest
class T(unittest.TestCase):
    def test_a(self): self.fail("the reason it broke")
"""


class RunTestsTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name).resolve()
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", str(self.root)], check=True,
                       env=clean)

    def plant(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def run_main(self, *paths: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run_tests.main([str(self.root / p) for p in paths],
                                  self.root)
        return code, out.getvalue()

    def test_new_files_run_in_every_folder(self):
        """Files git does not track yet all run, also two with one name."""
        self.plant("a/test_same.py", PASSES)
        self.plant("b/c/test_same.py", PASSES)
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("4 tests in 2 files, 0 failed", out)

    def test_ignored_files_do_not_run(self):
        """A file git ignores is not part of the repository's tests."""
        self.plant(".gitignore", "build/\n")
        self.plant("build/test_old.py", FAILS)
        self.plant("test_a.py", PASSES)
        self.assertEqual(self.run_main()[0], 0)

    def test_a_failure_is_printed_in_full(self):
        """One failing file fails the run and shows what its suite said, and
        the other files still run."""
        self.plant("a/test_bad.py", FAILS)
        self.plant("b/test_good.py", PASSES)
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("the reason it broke", out)
        self.assertIn("3 tests in 2 files, 1 failed a/test_bad.py", out)

    def test_a_file_that_runs_no_test_fails(self):
        """A file with no test, with a name that cannot be imported, or that
        does not import, fails the run."""
        for name, text in (("test_empty.py", "import unittest\n"),
                           ("test_not-a-module.py", PASSES),
                           ("test_broken.py", "import no_such_module\n")):
            with self.subTest(name):
                self.plant(name, text)
                self.assertEqual(self.run_main(name)[0], 1)

    def test_a_file_that_skips_every_test_fails(self):
        """A file whose tests are all skipped, one by one or as a whole, fails
        the run; one that still runs a test passes."""
        skips = "import unittest\n@unittest.skip('no tool')\n"
        for name, text, code in (
                ("test_class.py", PASSES.replace("import unittest\n", skips),
                 1),
                ("test_module.py",
                 "import unittest\nraise unittest.SkipTest('no tool')\n", 1),
                ("test_some.py", PASSES.replace(
                    "    def test_b", "    @unittest.skip('no tool')\n"
                    "    def test_b"), 0)):
            with self.subTest(name):
                self.plant(name, text)
                self.assertEqual(self.run_main(name)[0], code)

    def test_runs_only_the_paths_named(self):
        """A folder runs the files under it, a file runs alone, and a path
        with no test file fails."""
        self.plant("a/test_bad.py", FAILS)
        self.plant("b/c/test_good.py", PASSES)
        self.assertEqual(self.run_main("b")[0], 0)
        self.assertEqual(self.run_main("b/c/test_good.py")[0], 0)
        self.assertEqual(self.run_main("a/test_bad.py")[0], 1)
        self.assertEqual(self.run_main("b", "no-such-folder")[0], 1)


if __name__ == "__main__":
    unittest.main()
