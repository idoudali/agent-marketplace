"""Refuses three things that are the owner's: a merge, approval or auto-merge,
a forced push that drops commits of an open PR, and a push to the default
branch or to a branch that is not an agent's.

guard-attribution.py calls `refusal` in its own process. It guards a habit and
is not a security boundary: what it cannot read or tell goes through, and so
does a call it fails on. The repo's ruleset is the boundary.
"""
import os
import re
import subprocess
import time

MERGE = (
    "Blocked: the owner merges and approves pull requests, and turns on "
    "auto-merge. Say that the PR is ready and stop; a review goes in as a "
    "comment that says whether you would approve."
)
DEFAULT_BRANCH = (
    "Blocked: `{branch}` is the default branch, and an agent never pushes to "
    "it. Push your own branch and open a PR."
)
OTHER_BRANCH = (
    "Blocked: `{branch}` is not an agent's branch: `Agent branches` in "
    "AGENTS.md gives {prefixes}. Push to a branch of your own, or tell the "
    "owner what this one needs."
)
DROPPED = (
    "Blocked: this push drops commits of the open PR {pr}:\n{commits}\n"
    "Only the owner's word to squash allows that. With it, run "
    "`squash_ready.py --repo <repo> --pr {pr}` (idoud:address-pr-comments) "
    "before the push in the same command, so that a failed check stops the "
    "push; put `|| true` after it only when the owner told you to go on "
    "without the check. Without it, bring the commits back and add yours on "
    "top."
)

OPEN, CLOSE = "(", ")"
REDIRECT = re.compile(r"&>>?|[<>]+[&|]?")
HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([\w.-]+))")
# Words that may stand before the command they run.
PREFIX = re.compile(
    r"\w+=.*|-.*|\d+[smhd]?|env|command|exec|time|timeout|nohup|sudo|xargs"
    r"|if|then|elif|else|while|until|do|!|\{", re.DOTALL)
SHELLS = ("bash", "sh", "zsh", "dash")

GH_VALUE = {"-R", "--repo", "-b", "--body", "-F", "--body-file"}
API_VALUE = {"-X": "method", "--method": "method", "-f": "field",
             "-F": "field", "--field": "field", "--raw-field": "field",
             "--input": "input", **dict.fromkeys(
                 "-q --jq -H --header -t --template -p --preview --cache "
                 "--hostname".split())}
API_MERGE = re.compile(r"/pulls/[^/]+/(?:merge|ccr/auto_merge)$|/merges$")
API_REVIEW = re.compile(r"/pulls/[^/]+/reviews(?:/[^/]+/events)?$")
APPROVE_JSON = re.compile(r'"event"\s*:\s*"APPROVE"', re.IGNORECASE)
GRAPHQL = re.compile(
    r"\bmutation\b.*\b(?:(?:mergePullRequest|enqueuePullRequest"
    r"|enablePullRequestAutoMerge)\b|\w+PullRequestReview\b.*\bAPPROVE\b)",
    re.DOTALL)
MCP_TOOL = re.compile(r"mcp__.*github.*__(\w+)")
MCP_MERGE = re.compile(r"merge_pull_request|enable_\w*auto_?merge")
MCP_COMMIT = ("push_files", "create_or_update_file", "delete_file")

GIT_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
PUSH_VALUE = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}
SWITCH_VALUE = {"-c", "-C", "-b", "-B", "--create", "--orphan"}
# Subcommands after which the commits of a branch are not known. After a plain
# `commit` or `reset` they are.
MOVES = {"am", "cherry-pick", "merge", "pull", "rebase", "update-ref"}
MOVING_FLAGS = {"commit": {"--amend"}, "branch": {"-f", "--force", "-C", "-M"},
                "checkout": {"-B"}, "switch": {"-C"}}
REMOTE_URL = re.compile(r"(?!file:)(?:[\w+.-]+://|[^/]+:)")
# Below the 10 s after which Claude Code stops the hook.
END = time.monotonic() + 8

SECTION = re.compile(r"^## Agent workflow[ \t]*$(.*?)(?=^## |\Z)",
                     re.MULTILINE | re.DOTALL)
TICKED = re.compile(r"`([^`]+)`")


def parse(text):
    """Each simple command of a shell text as a list of words, in the order
    they run, with OPEN and CLOSE around a subshell. A `$` left in a word
    stands for a value only the shell knows.

    Raises:
        ValueError: a quote, a substitution or a heredoc is not closed.
    """
    return _scan(text, 0, "")[0]


def _scan(text, i, stop):
    """Parses from `i` to the unquoted `stop`; (commands, index after it)."""
    words: list[str]
    out, words, word, pending = [], [], None, []
    drop, depth, quoted = False, 0, False

    def end_word():
        nonlocal word, drop
        if word is not None and not drop:
            words.append(word)
        drop = drop and word is None  # the target of a redirection
        word = None

    def end_command(body=None):
        nonlocal words, drop
        end_word()
        drop = False
        out.extend(_unwrap(words, body))
        words = []

    while i < len(text):
        char = text[i]
        if text.startswith("$((", i) and "))" in text[i:]:
            word, i = (word or "") + "$", text.index("))", i) + 2
        elif text.startswith("$(", i):
            inner, i = _scan(text, i + 2, ")")
            out += [OPEN, *inner, CLOSE]
            word = (word or "") + "$"
        elif char == "`" == stop:
            break
        elif char == "`":
            inner, i = _scan(text, i + 1, "`")
            out += [OPEN, *inner, CLOSE]
            word = (word or "") + "$"
        elif char == "\\":
            if text[i + 1:i + 2] != "\n":
                word = (word or "") + text[i + 1:i + 2]
            i += 2
        elif char == '"':
            word, quoted, i = word or "", not quoted, i + 1
        elif quoted:
            word, i = word + char, i + 1
        elif char == "'":
            close = text.index("'", i + 1)
            # `$` in single quotes is text, but no rule here needs it.
            word, i = (word or "") + text[i + 1:close], close + 1
        elif char == "#" and word is None:
            i = (text.find("\n", i) + 1 or len(text) + 1) - 1
        elif (found := HEREDOC.match(text, i)) and text[i:i + 3] != "<<<":
            end_word()
            pending.append((found[1], found[2] or found[3] or found[4]))
            i = found.end()
        elif found := REDIRECT.match(text, i):
            if word and word.isdigit():
                word = None  # the 2 of `2>`
            end_word()
            drop, i = True, found.end()
        elif char == "\n" and pending:
            body, i = "", i + 1
            for dash, name in pending:
                tabs = r"\t*" if dash else ""
                close = re.compile(f"^{tabs}{re.escape(name)}$",
                                   re.MULTILINE).search(text, i)
                if not close:
                    raise ValueError("unclosed heredoc")
                body, i = text[i:close.start()], close.end()
            pending = []
            end_command(body)
        elif char in "\n;|&()":
            end_command()
            if char == ")" and not depth and stop == ")":
                return out, i + 1
            if char in "()":
                depth += 1 if char == "(" else -1
                out.append(char)
            i += 1
        elif char.isspace():
            end_word()
            i += 1
        else:
            word, i = (word or "") + char, i + 1
    if quoted or (stop and i >= len(text)):
        raise ValueError("unclosed quote or substitution")
    end_command()
    return out, i + len(stop)


def _unwrap(words, body):
    """`words` without what stands before the command, or the commands that a
    shell reads from `-c` or a heredoc."""
    start = 0
    while start < len(words) and PREFIX.fullmatch(words[start]):
        start += 1
    words = words[start:]
    if not words:
        return []
    words[0] = words[0].rsplit("/", 1)[-1]
    if words[0] in SHELLS:
        inline = [n for n, word in enumerate(words[:-1], 1)
                  if re.fullmatch(r"-\w*c", word)]
        if inline:
            body = words[inline[0]]
        elif any(word[0] != "-" for word in words[1:]):
            body = None  # a script's own input
        if body is not None:
            return [OPEN, *parse(body), CLOSE]
    return [words]


def options(args, valued):
    """The plain words of `args`, and (flag, value) for each flag; `valued`
    flags take the next word, or what is joined to them."""
    plain, flags, rest = [], [], iter(args)
    for arg in rest:
        name, equals, value = arg.partition("=")
        if arg in valued:
            flags.append((arg, next(rest, "")))
        elif arg.startswith("--"):
            flags.append((name, value if equals else ""))
        elif arg[:2] in valued:
            flags.append((arg[:2], arg[2:].removeprefix("=")))
        elif len(arg) > 1 and arg[0] == "-":
            flags += [(f"-{letter}", "") for letter in arg[1:]]  # as in -uf
        else:
            plain.append(arg)
    return plain, flags


def merges(args, command):
    """Does `gh <args>` merge, approve or turn on auto-merge?"""
    plain, flags = options(args, GH_VALUE)
    names = {name for name, _ in flags}
    if plain[:2] == ["pr", "merge"]:
        return not names & {"--help", "-h", "--disable-auto"}
    if plain[:2] == ["pr", "review"]:
        return bool(names & {"-a", "--approve"})
    if plain[:1] != ["api"]:
        return False
    plain, flags = options(args[args.index("api") + 1:], API_VALUE)
    if not plain:
        return False
    methods, fields, inputs = (
        [value for name, value in flags if API_VALUE.get(name) == kind]
        for kind in ("method", "field", "input"))
    if plain[0] == "graphql":
        return any(GRAPHQL.search(field) for field in fields)
    method = (methods or ["POST" if fields or inputs else "GET"])[-1].upper()
    path = "/" + plain[0].split("?")[0].rstrip("/")
    if method in ("GET", "DELETE"):
        return False
    return bool(API_MERGE.search(path) or API_REVIEW.search(path) and (
        "EVENT=APPROVE" in map(str.upper, fields)
        or any(APPROVE_JSON.search(_read(n) or command) for n in inputs)))


def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""  # stdin, or a file this same command writes


def output(args, cwd):
    """What a command prints, or None when it fails."""
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                          timeout=END - time.monotonic())
    return done.stdout.strip() if done.returncode == 0 else None


class Pushes:
    """Follows the folder and the branch through the commands of one call, and
    judges each `git push` by the repo as it is before the call."""

    def __init__(self, cwd):
        self.folder = cwd  # None: only the shell knows
        self.outer = []
        self.branches = {}  # by repo, after a switch; None: not known
        self.resets = {}  # by repo, the commit a `reset` moved HEAD to
        self.moved = False
        self.squash_checked = False

    def step(self, words):
        if words == OPEN:
            self.outer.append(self.folder)
        elif words == CLOSE:
            self.folder = self.outer.pop() if self.outer else None
        elif words[0] in ("cd", "pushd", "popd"):
            self.folder = self.joined(self.folder, words[1:])
        elif any(w.rsplit("/", 1)[-1] == "squash_ready.py" for w in words[:4]):
            self.squash_checked = True
        elif words[:3] == ["gh", "pr", "checkout"] or (
                words[:2] == ["gh", "stack"]):
            self.folder = None  # it may switch the branch
        elif words[0] == "git":
            return self.git(words[1:])
        return None

    @staticmethod
    def joined(folder, args):
        if len(args) != 1 or "$" in args[0] or args[0].startswith("-"):
            return None
        path = os.path.expanduser(args[0])
        if folder is None and not os.path.isabs(path):
            return None
        return os.path.join(folder or "", path)

    def git(self, args):
        folder, rest = self.folder, iter(args)
        for word in rest:
            if word == "-C":
                folder = self.joined(folder, [next(rest, "")])
            elif word in GIT_VALUE:
                next(rest, "")
            elif word.startswith(("--git-dir", "--work-tree")):
                folder = None
            elif not word.startswith("-"):
                break
        else:
            return None
        rest = list(rest)
        self.moved = self.moved or word in MOVES or bool(
            MOVING_FLAGS.get(word, set()) & set(rest))
        if folder is None or word not in (
                "push", "switch", "checkout", "branch", "reset"):
            return None
        top = output(["git", "rev-parse", "--show-toplevel"], folder)
        if not top:
            return None
        if word == "push":
            return self.push(top, rest)
        if word == "reset":
            self.reset(top, rest)
        elif word != "branch":
            self.switch(top, rest)
        elif set(rest) & {"-m", "-M", "--move"}:
            self.branches[top] = None
        return None

    def switch(self, top, args):
        plain, flags = options(args, SWITCH_VALUE)
        new = [value for name, value in flags if name in SWITCH_VALUE]
        # `checkout` also takes files, and `--detach` leaves the branch.
        known = new or len(plain) == 1 and (
            {name for name, _ in flags} <= {"-q", "--quiet"}
            and self.exists(top, f"refs/heads/{plain[0]}"))
        self.branches[top] = (new or plain)[0] if known else None
        self.resets.pop(top, None)

    def reset(self, top, args):
        target, *files = [a for a in args if a[0] != "-"] or ["HEAD"]
        if files or target == "HEAD":
            return
        if "$" not in target:
            if self.exists(top, f"{target}^{{commit}}"):  # else a file
                self.resets[top] = target
        elif "--soft" in args:  # a fold: the last commit goes, at least
            self.resets[top] = "HEAD~1"
        else:
            self.moved = True

    @staticmethod
    def exists(top, ref):
        return output(["git", "rev-parse", "-q", "--verify", ref],
                      top) is not None

    def push(self, top, args):
        specs, flags = options(args, PUSH_VALUE)
        names = {name for name, _ in flags}
        branch = self.branches[top] if top in self.branches else output(
            ["git", "symbolic-ref", "-q", "--short", "HEAD"], top)
        remote = specs.pop(0) if specs else dict(flags).get("--repo") or output(
            ["git", "for-each-ref", "--format=%(push:remotename)",
             f"refs/heads/{branch}"], top) or "origin"
        url = output(["git", "config", f"remote.{remote}.url"], top) or remote
        # A repo on this disk has no owner to ask.
        if not REMOTE_URL.match(url) or names & {
                "-n", "--dry-run", "--all", "--branches", "--mirror"}:
            return None
        if not specs:
            if "--tags" in names or not branch:
                return None
            specs = [branch]
        delete = bool(names & {"-d", "--delete"})
        force = bool(names & {"-f", "--force", "--force-with-lease"})
        for spec in specs:
            source, colon, target = spec.lstrip("+").partition(":")
            if not colon:
                target = branch if source in ("HEAD", "@") else source
            if not target or "$" in target or not self.is_branch(
                    top, remote, source, colon, target, delete):
                continue
            target = target.removeprefix("refs/heads/")
            message = self.not_own(top, remote, target)
            if not message and not delete and source and (
                    force or spec.startswith("+")):
                if source in ("HEAD", "@", branch):
                    source = self.resets.get(top) or branch or (
                        "$" if top in self.branches else "HEAD")
                message = self.drops(top, remote, source, target, url)
            if message:
                return message
        return None

    def is_branch(self, top, remote, source, colon, target, delete):
        """Not a tag, a note or a name git will not find."""
        if target.startswith("refs/"):
            return target.startswith("refs/heads/")
        return (delete or source in ("", "HEAD", "@", *self.branches.values())
                or self.exists(top, f"refs/heads/{source}")
                or colon and not self.exists(top, f"refs/tags/{source}"))

    def not_own(self, top, remote, target):
        refs = f"refs/remotes/{remote}/"
        head = output(["git", "symbolic-ref", "-q", refs + "HEAD"], top)
        # Not every clone records it; an empty remote has none yet.
        if head == refs + target if head else target in (
                "main", "master") and output(
                    ["git", "for-each-ref", "--count=1", refs], top):
            return DEFAULT_BRANCH.format(branch=target)
        section = SECTION.search(_read(os.path.join(top, "AGENTS.md")))
        if not section:
            return None
        rows = {}
        for line in section[1].splitlines():
            cells = line.split("|")
            if len(cells) > 3:
                rows[cells[1].strip(" `")] = TICKED.findall(cells[2])
        prefixes, claims = (
            [p for name in rows.get(key, ()) if (
                p := name.removeprefix("refs/heads/").partition("<")[0])]
            for key in ("Agent branches", "Claim ref"))
        prefixes = prefixes or ["claude/"]
        if target.startswith((*prefixes, *claims)):
            return None
        return OTHER_BRANCH.format(
            branch=target, prefixes=", ".join(f"`{p}`" for p in prefixes))

    def drops(self, top, remote, source, target, url):
        """Compares with the remote branch as last fetched. A commit is kept
        when the push has its patch, or its author date and subject: a rebase
        that solves a conflict keeps those, a squash does not."""
        if self.moved or self.squash_checked or "$" in source:
            return None
        ref = f"refs/remotes/{remote}/{target}"
        log = ["git", "log", "--no-merges"]
        pushed = output([*log, "--format=%at %s", f"{ref}..{source}"], top)
        there = output([*log, "--reverse", "--topo-order", "--right-only",
                        "--cherry-mark", "--shortstat",
                        "--format=%x00%m %h %at %s", f"{source}...{ref}"], top)
        if pushed is None or not there:
            return None
        dropped: list[str]
        pushed, dropped, kept = set(pushed.splitlines()), [], False
        for entry in there.split("\0")[1:]:
            line, _, changes = entry.partition("\n")
            mark, sha, key = line.split(" ", 2)
            if mark == "=" or key in pushed:
                if not kept:
                    dropped = []  # below it: commits of a lower stack layer
                kept = True
            elif changes.strip():  # an empty commit holds no work
                dropped.append(f"  {sha} {key.partition(' ')[2]}")
        repo = dropped and re.search(r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
        pr = repo and output(
            ["gh", "api", "-X", "GET", f"repos/{repo[1]}/{repo[2]}/pulls",
             "-f", "state=open", "-f", f"head={repo[1]}:{target}",
             "--jq", ".[0].number // empty"], top)
        return pr and DROPPED.format(pr=pr, commits="\n".join(dropped))


def refusal(event):
    """Why this tool call is refused, or None."""
    try:
        tool, tool_input = event["tool_name"], event["tool_input"]
        if tool != "Bash":
            # A name that does not match raises, caught below.
            name = MCP_TOOL.fullmatch(tool)[1]  # type: ignore[index]
            approves = "review" in name and str(
                tool_input.get("event")).upper() == "APPROVE"
            if approves or MCP_MERGE.match(name):
                return MERGE
            # There may be no clone to ask for the default branch.
            branch = str(tool_input.get("branch")).removeprefix("refs/heads/")
            return DEFAULT_BRANCH.format(branch=branch) if (
                name in MCP_COMMIT and branch in ("main", "master")) else None
        command = tool_input["command"]
        pushes = Pushes(event.get("cwd"))
        for words in parse(command):
            if words[0] == "gh" and merges(words[1:], command):
                return MERGE
            message = pushes.step(words)
            if message:
                return message
    except Exception:  # a broken guard must not stop every Bash call
        pass
    return None
