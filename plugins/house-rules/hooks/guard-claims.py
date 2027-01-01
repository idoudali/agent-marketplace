#!/usr/bin/env python3
"""PreToolUse hook: block a `git push` to a ref of the project's `Claim ref`
pattern. `claim.py` pushes in a subprocess, which no hook sees, so a push
typed by hand is a claim written without it. A guard against habit, not a
security boundary. Its own errors let the call through."""
import json
import os
import re
import shlex
import sys

BLOCKED = (
    "Blocked: {ref} is a claim ref, and only claim.py writes it. Run "
    "`claim.py --ref '{pattern}' <command>` (idoud:implement-issue "
    "\"Claims\"): `claim {n}`, `heartbeat {n}`, `release {n}`, "
    "`takeover {n} --stale-sha <sha>`, or `sweep` for closed issues."
)
SECTION = re.compile(r"^## Agent workflow[ \t]*$(.*?)(?=^## |\Z)",
                     re.MULTILINE | re.DOTALL)
ROW = re.compile(r"^\|\s*`?Claim ref`?\s*\|\s*`?([^|`\s]*<n>[^|`\s]*)",
                 re.MULTILINE)
# A heredoc's body is data: it must not read as a command.
HEREDOC = re.compile(
    r"(?<!<)(<<-?(?!<)[ \t]*\\?([\"']?)([\w-]+)\2[^\n]*\n)"
    r".*?^[ \t]*\3(?![\w-])",
    re.DOTALL | re.MULTILINE,
)
SUBSTITUTION = re.compile(r"\$\(([^()]*)\)")
# Words that may stand before the command they run.
PREFIX = re.compile(
    r"\w+=.*|-.*|\d+[smhd]?|env|command|exec|time|timeout|nohup|sudo"
    r"|if|then|elif|else|while|until|do|!|\{|\$"
)
GIT_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
PUSH_VALUE = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}


def commands(command):
    """Each simple command of a shell call as its list of words, those in
    `$(...)` too."""
    text = HEREDOC.sub(r"\1", command.replace("\\\n", " "))
    # shlex would start a comment at a `#` inside a word, as in `o/r#1`.
    text = re.sub(r"(?<=[^\s;&|()])#", "_", text)
    # A `$(...)` left in place splits the word it is part of.
    while inners := SUBSTITUTION.findall(text):
        for inner in inners:
            yield from commands(inner)
        text = SUBSTITUTION.sub("_", text)
    lexer = shlex.shlex(
        text.replace("\n", "\n\n"),  # a comment swallows one newline
        posix=True, punctuation_chars="();<>|&\n",
    )
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    current: list[str] = []
    for token in list(lexer):
        if set(token) <= set("();<>|&\n"):
            yield current
            current = []
            continue
        current.append(token)
        inner = re.search(r"\$\((.*)\)", token, re.DOTALL)
        if inner:
            yield from commands(inner.group(1))
    yield current


def push_args(words):
    """The arguments after `git push`, or none when `words` runs no push."""
    start = 0
    while start < len(words) and PREFIX.fullmatch(words[start]):
        start += 1
    rest = iter(words[start:])
    if next(rest, "").rsplit("/", 1)[-1] != "git":
        return []
    for word in rest:
        if word in GIT_VALUE:
            next(rest, "")
        elif not word.startswith("-"):
            return list(rest) if word == "push" else []
    return []


def destinations(args):
    """The destination of each refspec; the first plain word is the remote."""
    rest, plain = iter(args), []
    for arg in rest:
        if arg in PUSH_VALUE:
            next(rest, "")
        elif not arg.startswith("-"):
            plain.append(arg)
    return [spec.lstrip("+").rsplit(":", 1)[-1] for spec in plain[1:]]


def claim_pattern(folders):
    """The `Claim ref` of the first folder whose AGENTS.md sets one."""
    for folder in filter(None, folders):
        try:
            with open(os.path.join(folder, "AGENTS.md"),
                      encoding="utf-8") as handle:
                section = SECTION.search(handle.read())
        except OSError:
            continue
        row = section and ROW.search(section.group(1))
        if row:
            return row.group(1)
    return None


def refusal(command, pattern):
    head, tail = pattern.removeprefix("refs/heads/").split("<n>", 1)
    claim = re.compile(
        rf"(?:refs/heads/)?{re.escape(head)}(\d+){re.escape(tail)}")
    for words in commands(command):
        for ref in destinations(push_args(words)):
            match = claim.fullmatch(ref)
            if match:
                return BLOCKED.format(ref=ref, pattern=pattern,
                                      n=match.group(1))
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
        pattern = claim_pattern(
            (os.environ.get("CLAUDE_PROJECT_DIR"), event.get("cwd")))
        message = pattern and refusal(event["tool_input"]["command"], pattern)
    except Exception:  # a broken guard must not stop all Bash calls
        return 0
    if message:
        print(message, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
