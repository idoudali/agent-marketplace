"""The fake `gh` of `scratch_repos.py` fails where the real one would."""
import unittest

from scratch_repos import ScratchRepoTest


class FakeGhTest(ScratchRepoTest):
    def test_fails_on_a_call_it_does_not_know(self):
        """A call with no reply fails the test, so a script cannot pass by
        luck, also when it goes on past the error."""
        for call in ("gh api repos/o/r/pulls/7", "gh pr view 7"):
            with self.subTest(call):
                with self.assertRaisesRegex(AssertionError, call):
                    self.run_command("sh", "-c", f"{call} || true")
                (self.top / "unknown").unlink()


if __name__ == "__main__":
    unittest.main()
