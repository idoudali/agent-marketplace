"""The shell commands of every `SKILL.md` work in bash and zsh."""
import pathlib
import re
import shutil
import subprocess
import unittest
from typing import Iterator

REPO = pathlib.Path(__file__).resolve().parent.parent
FENCE = re.compile(r"^( *)```(?:bash|sh|shell|zsh)\n(.*?)^\1```$", re.M | re.S)
# `(?<n>...)` is a named group of a jq expression.
PLACEHOLDER = re.compile(r"(?<!\?)<[A-Za-z][^<>\n]*>|\$\{CLAUDE_PLUGIN_ROOT\}")
ZSH = shutil.which("zsh")
# An escaped character, a single-quoted string or a comment, where the shell
# expands nothing, a double-quoted string, or `$name:` before a letter.
MODIFIER = re.compile(
    r"""\\.|'[^']*'|(?<!\S)\#[^\n]*|"(?:\\.|[^"\\])*"|\$\w+:[A-Za-z]""", re.S)


def blocks(text: str) -> Iterator[tuple[int, str]]:
    """The line number and the text of each shell block of a Markdown text."""
    for found in FENCE.finditer(text):
        indent, body = found.groups()
        yield text.count("\n", 0, found.start()) + 1, "".join(
            line.removeprefix(indent) for line in body.splitlines(True))


def zsh_modifiers(text: str) -> list[str]:
    """Each `$name:` before a letter that a shell would expand: zsh takes the
    letter for a modifier, as `:r`, which drops a file extension."""
    return [found for part in MODIFIER.findall(text) if part[0] in '"$'
            for found in re.findall(r"\\.|(\$\w+:[A-Za-z])", part, re.S)
            if found]


class SyntaxTest(unittest.TestCase):
    def test_every_shell_block_parses(self):
        """Each shell block of each skill, its placeholders filled with a
        word, parses in bash, and in zsh where it is installed."""
        checked = 0
        for path in sorted(REPO.glob("plugins/*/skills/**/*.md")):
            text = path.read_text()
            found = list(blocks(text))
            self.assertEqual(
                len(found), len(re.findall(r"^\s*```(?:ba|z)?sh(?:ell)?", text, re.M)),
                f"a shell block of {path} is not read")
            for line, body in found:
                filled = PLACEHOLDER.sub("x", body)
                for shell in ("bash", "zsh") if ZSH else ("bash",):
                    with self.subTest(f"{path.relative_to(REPO)}:{line}",
                                      shell=shell):
                        done = subprocess.run(
                            [shell, "-n", "-c", filled], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                        self.assertEqual((done.returncode, done.stdout),
                                         (0, ""))
                checked += 1
        self.assertGreater(checked, 0)

    def test_no_command_has_a_zsh_modifier(self):
        """No shell block, and no command in a sentence, of any skill writes
        `$name:` before a letter; `${name}:` is the same in both shells."""
        for path in sorted(REPO.glob("plugins/*/skills/**/*.md")):
            text = path.read_text()
            spans = re.findall(r"`([^`\n]+)`", FENCE.sub("", text))
            for body in [body for _, body in blocks(text)] + spans:
                with self.subTest(f"{path.relative_to(REPO)}", body=body):
                    self.assertEqual(zsh_modifiers(
                        PLACEHOLDER.sub("x", body)), [])

    def test_sees_a_zsh_modifier_where_it_is_expanded(self):
        """In double quotes and bare, but not with braces, in single quotes,
        in a comment or after a backslash that is not itself escaped."""
        for text, found in (('push "$a:refs/x"', ["$a:r"]),
                            ("push $a:refs/x", ["$a:r"]),
                            ('push "it\'s $a:refs"', ["$a:r"]),
                            ('push "${a}:refs/x" "$a:$b"', []),
                            ("query='($a:Int)'", []),
                            ("push  # it's $a:refs", []),
                            (r'push "\$a:refs"', []),
                            (r"push \$a:refs", []),
                            (r'push "\\$a:refs"', ["$a:r"]),
                            (r"push \\$a:refs", ["$a:r"])):
            with self.subTest(text):
                self.assertEqual(zsh_modifiers(text), found)


if __name__ == "__main__":
    unittest.main()
