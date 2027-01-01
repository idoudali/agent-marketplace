#!/usr/bin/env python3
"""Review map of a Rust change: the changed code without its tests, the
tests the change touches, and what each of them checks.

Standard library only. Run it inside the repo:

    review_map.py --pr 534 --html map.html
    review_map.py --base origin/main --head HEAD --md -

Test files are told apart from code by globs (--test-paths); test
functions are found by their attribute, so inline `mod tests` work too.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import dataclasses
import difflib
import hashlib
import html
import json
import pathlib
import re
import string
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "lib"))
from idoud import git as shared_git, github

DEFAULT_TEST_PATHS = ("**/tests/**", "**/tests.rs", "**/*_test.rs",
                      "**/*_tests.rs", "**/test_support.rs",
                      "**/snapshots/*.snap")

# Problems first: the order rows are listed in.
STATUS_ORDER = ("removed", "switched off", "meaning changed",
                "assertions moved", "switched on", "added", "moved",
                "body only", "doc only", "runs the change")
ROLE_ORDER = ("logic", "wiring", "other")


# --- paths -----------------------------------------------------------------

def glob_regex(pattern: str) -> re.Pattern:
    """Compile a path glob: `**/` is any number of directories, `**` any
    text, `*` and `?` stay inside one path segment."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def is_test_path(path: str, patterns) -> bool:
    return any(glob_regex(p).match(path) for p in patterns)


def role(path: str) -> str:
    """Where a code file sits in the reading order: logic before the
    wiring that calls it, and both before docs and config. Command modules
    (`cmd/`, `commands/`) count as logic: in many repos they hold it."""
    if not path.endswith(".rs"):
        return "other"
    if re.search(r"(^|/)(main\.rs|build\.rs|bin/|cli/|cli\.rs)", path):
        return "wiring"
    return "logic"


# --- Rust scanning ---------------------------------------------------------

RAW_STRING = re.compile(r'r(#*)"')


def _ident(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def mask(src: str) -> str:
    """Blank comments and the insides of string and char literals, keeping
    every offset and newline, so braces and keywords can be found by
    plain search."""
    out = list(src)
    n = len(src)

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    i = 0
    while i < n:
        c = src[i]
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif src.startswith("/*", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if src.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif src.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            blank(i, j)
            i = j
        elif c == "r" and RAW_STRING.match(src, i) and (
                i == 0 or not _ident(src[i - 1])
                or (src[i - 1] == "b" and (i < 2 or not _ident(src[i - 2])))):
            m = RAW_STRING.match(src, i)
            assert m  # the condition above matched it
            close = '"' + m.group(1)
            j = src.find(close, m.end())
            j = n if j < 0 else j
            blank(m.end(), j)
            i = j + len(close)
        elif c == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            blank(i + 1, j)
            i = j + 1
        elif c == "'":
            if i + 1 < n and src[i + 1] == "\\":
                j = src.find("'", i + 3)
            elif i + 2 < n and src[i + 2] == "'":
                j = i + 2
            else:  # a lifetime or a label
                i += 1
                continue
            j = n if j < 0 else j
            blank(i + 1, j)
            i = j + 1
        else:
            i += 1
    return "".join(out)


def match_pair(text: str, open_at: int) -> int:
    """Offset of the bracket closing the one at `open_at` (in masked text)."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    opener, closer = text[open_at], pairs[text[open_at]]
    depth = 0
    for k in range(open_at, len(text)):
        if text[k] == opener:
            depth += 1
        elif text[k] == closer:
            depth -= 1
            if depth == 0:
                return k
    return len(text) - 1


def header_end(masked: str, pos: int) -> int | None:
    """Offset of the `{` or `;` that ends an item header starting at `pos`,
    or None when the keyword sat inside brackets (an argument type)."""
    depth = 0
    for k in range(pos, len(masked)):
        ch = masked[k]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0 and ch in "{;":
            return k
    return None


@dataclasses.dataclass
class Item:
    """One `fn` with a body."""
    name: str
    qual: str
    line: int
    start: int
    end: int
    attrs: list[str]
    doc: str
    body: str
    is_test: bool
    asserts: list[str]
    snap_names: list[str]
    in_test_module: bool = False


FN = re.compile(r"\bfn\s+([A-Za-z_]\w*)")
CONTAINER = re.compile(r"\b(mod|impl|trait)\b")
ASSERT = re.compile(r"\b(?:\w+::)*(?:debug_|prop_)?assert\w*(?:!\s*)?[(\[{]")
# The test name is the attribute path's last segment, so
# `#[rstest::fixture]` is not a test.
TEST_ATTR = re.compile(r"#\[\s*(?:\w+::)*(?:test|rstest|test_case)\s*[\](]")
SNAP_NAME = re.compile(r'assert_\w*snapshot!\s*\(\s*"([^"]+)"\s*,')
CFG_TEST = re.compile(r"#\[\s*cfg\s*\(\s*(?:all\s*\(\s*)?test\b")


def _container_name(kind: str, header: str) -> str | None:
    """The name a container gives its functions: the module, trait or type,
    and `<Type as Trait>` for a trait impl, so the functions of two impls
    of one type (two `From` impls, `Display` and `Debug`) stay apart."""
    h = header.strip()
    trait = None
    if kind == "impl":
        if h.startswith("<"):
            # Blank `->` first, so a `Fn() -> T` bound does not close the
            # generics early; two spaces keep the offsets.
            g = h.replace("->", "  ").replace("<", "(").replace(">", ")")
            h = h[match_pair(g, 0) + 1:]
        # A `where` clause can hold `for<'a>`; the type comes before it.
        h = re.split(r"\bwhere\b", h, maxsplit=1)[0]
        parts = re.split(r"\bfor\b", h, maxsplit=1)
        if len(parts) == 2:
            trait, h = norm(parts[0]), parts[1]
        h = re.sub(r"\b(dyn|mut)\b|&|'\w+", " ", h)
    m = re.search(r"[A-Za-z_]\w*", h)
    if not m:
        return None
    return f"<{m.group()} as {trait}>" if trait else m.group()


def norm(text: str) -> str:
    return " ".join(text.split())


def scan_items(src: str) -> list[Item]:
    """Every top-level or nested-module `fn` with a body, with its
    attributes, `///` text, assertions and qualified name. Functions inside
    another function's body are part of that body, not items."""
    return scan_file(src)[0]


def scan_file(src: str) -> tuple[list[Item], list[tuple[int, int]]]:
    """The items of `scan_items`, and the line spans of the `cfg(test)`
    modules, from their attributes to their closing brace."""
    masked = mask(src)
    # Where the item before ends: `{`, `}` or `;` outside any attribute, so
    # `#[test_case(1 ; "one")]` stays whole.
    chars = list(masked)
    for a in re.finditer(r"#!?\[", masked):
        for at in range(a.end(), match_pair(masked, a.end() - 1)):
            if chars[at] in "{};":
                chars[at] = " "
    bounds = "".join(chars)
    starts = [0] + [k + 1 for k, ch in enumerate(src) if ch == "\n"]

    def line(off: int) -> int:
        return bisect.bisect_right(starts, off)

    def leading(pos: int) -> tuple[int, list[str]]:
        """Where the attributes and `///` lines of the item at `pos`
        start, and its attributes."""
        pre = max(bounds.rfind(c, 0, pos) for c in "{};") + 1
        region = masked[pre:pos]
        attrs = []
        for a in re.finditer(r"#!?\[", region):
            close = match_pair(region, a.end() - 1)
            attrs.append(norm(src[pre + a.start():pre + close + 1]))
        return pre, attrs

    def first_line(pre: int, pos: int) -> int:
        text = src[pre:pos]
        return line(pre + (len(text) - len(text.lstrip())))

    containers = []
    test_spans = []
    for m in CONTAINER.finditer(masked):
        k = header_end(masked, m.end())
        if k is None or masked[k] == ";":
            continue
        name = _container_name(m.group(1), masked[m.end():k])
        close = match_pair(masked, k)
        is_test_mod = False
        if m.group(1) == "mod":
            pre, attrs = leading(m.start())
            is_test_mod = any(CFG_TEST.match(a) for a in attrs)
            if is_test_mod:
                test_spans.append((first_line(pre, m.start()), line(close)))
        if name:
            containers.append((k, close, name, is_test_mod))

    items: list[Item] = []
    skip_until = -1
    for m in FN.finditer(masked):
        if m.start() < skip_until:
            continue
        k = header_end(masked, m.end())
        if k is None or masked[k] == ";":
            continue
        end = match_pair(masked, k)
        skip_until = end
        pre, attrs = leading(m.start())
        doc = [s.strip()[3:].strip() for s in src[pre:m.start()].splitlines()
               if s.strip().startswith("///")]
        outer = [c for c in containers if c[0] < m.start() < c[1]]
        asserts = []
        for a in ASSERT.finditer(masked, k, end):
            close = match_pair(masked, a.end() - 1)
            asserts.append(norm(src[a.start():close + 1]))
        items.append(Item(
            name=m.group(1),
            qual="::".join([c[2] for c in outer] + [m.group(1)]),
            line=line(m.start()),
            start=first_line(pre, m.start()),
            end=line(end),
            attrs=attrs,
            doc=" ".join(doc),
            body=src[k:end + 1],
            is_test=any(TEST_ATTR.match(a) for a in attrs),
            asserts=asserts,
            snap_names=[s for a in asserts for s in SNAP_NAME.findall(a)],
            in_test_module=any(c[3] for c in outer),
        ))
    return items, test_spans


# --- diffs -----------------------------------------------------------------

@dataclasses.dataclass
class FileDiff:
    path: str
    old_path: str
    status: str = "M"
    hunks: list = dataclasses.field(default_factory=list)
    added: set = dataclasses.field(default_factory=set)
    removed: set = dataclasses.field(default_factory=set)
    binary: bool = False

    @property
    def plus(self) -> int:
        return len(self.added)

    @property
    def minus(self) -> int:
        return len(self.removed)


HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)")
QUOTED = r'"(?:[^"\\]|\\.)*"'
DIFF_GIT = re.compile(rf"diff --git ({QUOTED}|a/.*) ({QUOTED}|b/.*)\Z")
C_ESCAPES = {b"a": 7, b"b": 8, b"t": 9, b"n": 10, b"v": 11, b"f": 12, b"r": 13}


def unquote(path: str) -> str:
    """A path as git prints it: C-quoted, with octal bytes, when it holds
    a quote, a backslash, a control or (by default) a non-ASCII byte."""
    if not path.startswith('"'):
        return path

    def byte(m: re.Match) -> bytes:
        e = m.group(1)
        if len(e) == 3:
            return bytes([int(e, 8)])
        return bytes([C_ESCAPES.get(e, e[0])])

    raw = re.sub(rb"\\([0-7]{3}|.)", byte, path[1:-1].encode())
    return raw.decode("utf-8", "surrogateescape")


def parse_diff(text: str) -> list[FileDiff]:
    """Parse `git diff` output into files, hunks and the changed line
    numbers on each side."""
    files: list[FileDiff] = []
    cur = None
    old = new = 0
    # Only `\n` ends a line for git; `splitlines` also splits on U+2028,
    # a form feed and others.
    for raw in text.split("\n"):
        if raw.startswith("diff --git "):
            m = DIFF_GIT.match(raw)
            assert m
            cur = FileDiff(path=unquote(m.group(2))[2:],
                           old_path=unquote(m.group(1))[2:])
            files.append(cur)
        elif cur is None:
            continue
        elif not cur.hunks and raw.startswith("new file mode"):
            cur.status = "A"
        elif not cur.hunks and raw.startswith("deleted file mode"):
            cur.status = "D"
        elif not cur.hunks and raw.startswith("rename from "):
            cur.old_path, cur.status = unquote(raw[len("rename from "):]), "R"
        elif not cur.hunks and raw.startswith("rename to "):
            cur.path = unquote(raw[len("rename to "):])
        elif not cur.hunks and raw.startswith("Binary files"):
            cur.binary = True
        elif raw.startswith("@@"):
            m = HUNK.match(raw)
            assert m
            old, new = int(m.group(1)), int(m.group(2))
            cur.hunks.append({"header": raw, "lines": []})
        elif cur.hunks and raw[:1] in (" ", "+", "-"):
            kind = raw[0]
            entry: tuple[str, int | None, int | None]
            if kind == "+":
                cur.added.add(new)
                entry = ("+", None, new)
                new += 1
            elif kind == "-":
                cur.removed.add(old)
                entry = ("-", old, None)
                old += 1
            else:
                entry = (" ", old, new)
                old, new = old + 1, new + 1
            cur.hunks[-1]["lines"].append([*entry, raw[1:]])
    return files


def touches(item: Item, lines: set) -> bool:
    """Whether a changed line falls inside the item's span."""
    return any(item.start <= n <= item.end for n in lines)


def changed_functions(base: list[Item], head: list[Item], added: set,
                      removed: set) -> list[dict]:
    """The non-test functions a change adds, changes or removes, judged by
    which changed lines fall inside each function's span. Functions of a
    `cfg(test)` module are test code, not listed."""
    def by_name(items: list[Item]) -> dict:
        # The n-th function of a name pairs with the n-th on the other
        # side, so cfg-gated twins of one name are each kept.
        seen: dict[str, int] = {}
        out = {}
        for i in items:
            if not (i.is_test or i.in_test_module):
                seen[i.qual] = seen.get(i.qual, 0) + 1
                out[(i.qual, seen[i.qual])] = i
        return out

    base_code, head_code = by_name(base), by_name(head)
    out = []
    for key, item in head_code.items():
        q = key[0]
        if key not in base_code:
            if touches(item, added):
                out.append({"kind": "added", "name": q, "line": item.line})
        elif touches(item, added) or touches(base_code[key], removed):
            out.append({"kind": "changed", "name": q, "line": item.line})
    for key, item in base_code.items():
        if key not in head_code and touches(item, removed):
            out.append({"kind": "removed", "name": key[0], "line": None,
                        "old_line": item.line})
    return sorted(out, key=lambda f: (f["line"] is None, f["line"] or 0))


def changed_helpers(base: list[Item], head: list[Item], added: set,
                    removed: set) -> dict[str, Item]:
    """The helpers of `head` that the diff adds or changes, by name. A test
    that switches to a helper the change leaves alone did not move its
    assertions there."""
    old = {i.qual: i for i in base}
    return {i.name: i for i in head if touches(i, added)
            or (i.qual in old and touches(old[i.qual], removed))}


def without_test_modules(d: FileDiff, base_spans: list, head_spans: list
                         ) -> FileDiff:
    """The part of a code file's diff outside its `cfg(test)` modules: the
    changed lines outside them, and the hunks that change such a line."""
    def inside(n: int, spans: list) -> bool:
        return any(a <= n <= b for a, b in spans)

    added = {n for n in d.added if not inside(n, head_spans)}
    removed = {n for n in d.removed if not inside(n, base_spans)}
    hunks = [h for h in d.hunks
             if any((k == "+" and new in added) or (k == "-" and old in removed)
                    for k, old, new, _ in h["lines"])]
    return dataclasses.replace(d, hunks=hunks, added=added, removed=removed)


# --- tests -----------------------------------------------------------------

def file_module(path: str) -> list[str]:
    """The last part of the module path a Rust file gives its items: its
    stem, or its directory for `mod.rs` and a target's `main.rs`; none for
    a crate's `src/lib.rs` or `src/main.rs`, whose module is the crate."""
    parts = path.removesuffix(".rs").split("/")
    if parts[-1] not in ("mod", "main", "lib"):
        return parts[-1:]
    return parts[-2:-1] if len(parts) > 1 and parts[-2] != "src" else []


def module_path(path: str) -> tuple[str | None, str]:
    """(binary or None, module path) of a Rust file: `src/foo/tests.rs` is
    `foo::tests`, `src/lib.rs` the crate root, `tests/cli.rs` the root of
    binary `cli` (as are `benches/cli.rs` and `examples/cli.rs`), and
    `src/bin/tool.rs` or `src/bin/tool/main.rs` the root of binary
    `tool`."""
    parts = path.split("/")

    def strip(mods: list[str]) -> list[str]:
        if not mods:
            return mods
        mods = mods[:-1] + [mods[-1].removesuffix(".rs")]
        return mods[:-1] if mods[-1] in ("mod", "lib", "main") else mods

    if "src" in parts:
        i = len(parts) - 1 - parts[::-1].index("src")
        rest = parts[i + 1:]
        if rest[0] == "bin" and len(rest) > 1:
            return rest[1].removesuffix(".rs"), "::".join(strip(rest[2:]))
        return None, "::".join(strip(rest))
    targets = [i for i, p in enumerate(parts)
               if p in ("tests", "benches", "examples")]
    if targets:
        rest = parts[targets[-1] + 1:]
        if len(rest) == 1:
            return rest[0].removesuffix(".rs"), ""
        return rest[0], "::".join(strip(rest[1:]))
    return None, ""


def snap_matches(snap_path: str, item: Item, path: str) -> bool:
    """insta names a snapshot `<module path>__<name>.snap`, `::` written
    `__`, the name being the macro's string argument or the test name
    without `test_`. The module path must end in the test's own: its
    file's module and the inline `mod`s around it."""
    stem = re.sub(r"(-\d+)?\.snap$", "", snap_path.rsplit("/", 1)[-1])
    module = file_module(path) + item.qual.split("::")[:-1]
    names = set(item.snap_names) | {item.name, item.name.removeprefix("test_")}
    return any(stem == s or stem.endswith("__" + s)
               for s in ("__".join(module + [n]) for n in names))


def _body_diff(before: str, after: str) -> str:
    return "\n".join(difflib.unified_diff(
        before.splitlines(), after.splitlines(), "base", "head", lineterm="",
        n=2))


def helper_call(assertion: str) -> str | None:
    """The function an assertion line calls, when it is a call to an
    `assert_*` helper rather than a macro."""
    m = re.match(r"(?:\w+::)*(assert\w*)\s*\(", assertion)
    return m.group(1) if m else None


def attr_status(before: Item, after: Item) -> str | None:
    """The status a change to a test's attributes gives it, or None when
    they are the same: gaining `ignore` or `should_panic` switches it off,
    any other change but a lost `ignore` changes its meaning (a `#[case]`
    holds inputs, `expected` the message), and losing `ignore` switches
    it back on."""
    if sorted(before.attrs) == sorted(after.attrs):
        return None

    def has(word: str, item: Item) -> bool:
        # The masked text, so a case named "ignore case" is not a switch.
        return any(re.search(rf"\b{word}\b", mask(x)) for x in item.attrs)

    if any(has(w, after) and not has(w, before)
           for w in ("ignore", "should_panic")):
        return "switched off"
    changed = [x for x in before.attrs if x not in after.attrs] + \
        [x for x in after.attrs if x not in before.attrs]
    if has("ignore", before) and not has("ignore", after) and all(
            re.search(r"\bignore\b", mask(x)) for x in changed):
        return "switched on"
    return "meaning changed"


def attr_lines(before: Item, after: Item) -> dict:
    return {"attrs_removed": [x for x in before.attrs if x not in after.attrs],
            "attrs_added": [x for x in after.attrs if x not in before.attrs]}


def classify(base: dict[str, list[Item]], head: dict[str, list[Item]],
             snaps: list[str], helpers: dict[str, Item] | None = None
             ) -> list[dict]:
    """One row per test the change touches. `base` and `head` map a path,
    on the head side, to its test items; `snaps` lists changed `.snap`
    files; `helpers` maps the name of each helper the change adds or edits
    (see `changed_helpers`) to its item. Unchanged tests get no row."""
    helpers = helpers or {}
    before = {(p, i.qual): i for p, items in base.items() for i in items}
    after = {(p, i.qual): i for p, items in head.items() for i in items}
    rows = []

    def row(status, key, item, **extra):
        rows.append({"status": status, "path": key[0], "name": key[1],
                     "line": item.line, "doc": item.doc, **extra})

    added = [k for k in after if k not in before]
    removed = [k for k in before if k not in after]
    for r in list(removed):
        same = [a for a in added if norm(after[a].body) == norm(before[r].body)]
        if same:
            match = same[0]
            added.remove(match)
            removed.remove(r)
            # A moved test whose attributes changed reports that change,
            # so a rename cannot hide a switch-off.
            b_item, a_item = before[r], after[match]
            row(attr_status(b_item, a_item) or "moved", match, a_item,
                moved_from=f"{r[0]}::{r[1]}", **attr_lines(b_item, a_item))
    for k in added:
        i = after[k]
        row("added", k, i, asserts_added=i.asserts, body=i.body,
            attrs=i.attrs,
            snapshots=[s for s in snaps if snap_matches(s, i, k[0])])
    for k in removed:
        i = before[k]
        rows.append({"status": "removed", "path": k[0], "name": k[1],
                     "line": None, "old_line": i.line, "doc": i.doc,
                     "asserts_removed": i.asserts, "body": i.body,
                     "snapshots": [s for s in snaps
                                   if snap_matches(s, i, k[0])]})
    for k in after.keys() & before.keys():
        b, a = before[k], after[k]
        snapped = [s for s in snaps if snap_matches(s, a, k[0])]
        by_attrs = attr_status(b, a)
        # Counted, so dropping one of two identical assertions shows.
        before_n = collections.Counter(b.asserts)
        after_n = collections.Counter(a.asserts)
        lost = list((before_n - after_n).elements())
        new = list((after_n - before_n).elements())
        calls = [helper_call(x) for x in new]
        moved_to = {}
        if lost and new and all(c in helpers for c in calls):
            moved_to = {c: helpers[c].asserts for c in calls if c}
        if by_attrs in ("switched off", "meaning changed"):
            status = by_attrs
        elif moved_to and not snapped:
            status = "assertions moved"
        elif lost or new or snapped:
            status = "meaning changed"
        elif by_attrs:
            status = by_attrs
        elif norm(a.body) != norm(b.body):
            status = "body only"
        elif a.doc != b.doc:
            status = "doc only"
        else:
            continue
        row(status, k, a, doc_before=b.doc if b.doc != a.doc else None,
            **attr_lines(b, a), asserts_removed=lost, asserts_added=new,
            snapshots=snapped, helper_asserts=moved_to,
            diff=_body_diff(b.body, a.body))
    return sorted(rows, key=lambda r: (STATUS_ORDER.index(r["status"]),
                                       r["path"], r["name"]))


# --- building the map ------------------------------------------------------

def git(repo: str, *args: str) -> str:
    """The output of a git command. Bytes that are not UTF-8 (a Latin-1
    fixture in the diff) are replaced, which keeps every newline."""
    return shared_git.run(repo, *args).stdout


def show(repo: str, rev: str, path: str) -> str:
    try:
        return git(repo, "show", f"{rev}:{path}")
    except shared_git.GitError:
        return ""


def file_anchor(pr_url: str | None, path: str, side: str = "",
                line: int | None = None) -> str | None:
    """Link to a file, or a line (side R for head, L for base), on the
    PR's Files page; GitHub names the anchor after the path's SHA-256."""
    if not pr_url:
        return None
    digest = hashlib.sha256(path.encode()).hexdigest()
    return f"{pr_url}/files#diff-{digest}{side}{line or ''}"


def build_map(repo: str, base: str, head: str, test_paths, pr_url=None,
              title=None) -> dict:
    merge_base = git(repo, "merge-base", base, head).strip()
    head_sha = git(repo, "rev-parse", head).strip()
    # The prefixes, `--no-ext-diff`, `--no-relative`, `--no-textconv`,
    # `--submodule=short` and the `-c` settings keep the user's
    # `diff.noprefix`, `diff.mnemonicPrefix`, `diff.external`,
    # `diff.relative`, `diff.suppressBlankEmpty`, `diff.submodule` and
    # textconv drivers from changing the output.
    diffs = parse_diff(git(repo, "-c", "core.quotepath=off",
                           "-c", "diff.suppressBlankEmpty=false", "diff",
                           "--no-color", "--no-ext-diff", "--no-relative",
                           "--no-textconv", "--submodule=short",
                           "--src-prefix=a/", "--dst-prefix=b/", "-M", "-U3",
                           merge_base, head_sha))
    snaps: list[dict]
    code, test_files, snaps = [], [], []
    helpers: dict[str, Item] = {}
    base_tests: dict[str, list[Item]] = {}
    head_tests: dict[str, list[Item]] = {}
    for d in diffs:
        is_test = is_test_path(d.path, test_paths)
        functions = []
        code_diff = d
        if d.path.endswith(".rs") and not d.binary:
            b, b_spans = scan_file(show(repo, merge_base, d.old_path)
                                   if d.status != "A" else "")
            h, h_spans = scan_file(show(repo, head_sha, d.path)
                                   if d.status != "D" else "")
            base_tests[d.path] = [i for i in b if i.is_test]
            head_tests[d.path] = [i for i in h if i.is_test]
            # Helpers: a test file's other functions, and in a code file
            # those of its `cfg(test)` modules.
            old_side, new_side = [
                [i for i in items if not i.is_test
                 and (is_test or i.in_test_module)] for items in (b, h)]
            helpers.update(
                changed_helpers(old_side, new_side, d.added, d.removed))
            if not is_test:
                code_diff = without_test_modules(d, b_spans, h_spans)
                functions = changed_functions(b, h, d.added, d.removed)
        entry = {"path": d.path, "old_path": d.old_path, "status": d.status,
                 "plus": d.plus, "minus": d.minus,
                 "link": file_anchor(pr_url, d.path)}
        if d.path.endswith(".snap"):
            snaps.append({**entry, "hunks": d.hunks})
        if is_test:
            test_files.append(entry)
            continue
        # The lines of an inline `cfg(test)` module count as test lines; a
        # file that changes nothing else is not listed as code.
        test_plus = d.plus - code_diff.plus
        test_minus = d.minus - code_diff.minus
        if test_plus or test_minus:
            test_files.append({**entry, "plus": test_plus, "minus": test_minus})
        if code_diff.plus or code_diff.minus or not (d.plus or d.minus):
            spans = [(i.qual, i.start, i.end) for i in h if not i.is_test] \
                if d.path.endswith(".rs") and not d.binary else []
            code.append({**entry, "plus": code_diff.plus,
                         "minus": code_diff.minus, "role": role(d.path),
                         "functions": functions, "hunks": code_diff.hunks,
                         "binary": d.binary, "added": sorted(code_diff.added),
                         "spans": spans})
    code.sort(key=lambda f: (ROLE_ORDER.index(f["role"]), f["path"]))
    tests = classify(base_tests, head_tests, [s["path"] for s in snaps],
                     helpers)
    for t in tests:
        t["link"] = file_anchor(pr_url, t["path"], "R", t["line"]) \
            if t["line"] else file_anchor(pr_url, t["path"])
    claimed = {s for t in tests for s in t.get("snapshots", [])}
    for s in snaps:
        s["tests"] = [f"{t['path']}::{t['name']}" for t in tests
                      if s["path"] in t.get("snapshots", [])]
        s["claimed"] = s["path"] in claimed
    return {
        "title": title or f"{base}..{head}",
        "pr_url": pr_url,
        "base": merge_base,
        "head": head_sha,
        "test_paths": list(test_paths),
        "code": code,
        "test_files": test_files,
        "tests": tests,
        "snapshots": snaps,
    }


# --- rendering -------------------------------------------------------------

def counts(m: dict) -> dict:
    by_status = {s: sum(t["status"] == s for t in m["tests"])
                 for s in STATUS_ORDER}
    return {
        "code_files": len(m["code"]),
        "code_plus": sum(f["plus"] for f in m["code"]),
        "code_minus": sum(f["minus"] for f in m["code"]),
        "test_files": len(m["test_files"]),
        "test_plus": sum(f["plus"] for f in m["test_files"]),
        "test_minus": sum(f["minus"] for f in m["test_files"]),
        "functions": sum(len(f["functions"]) for f in m["code"]),
        **by_status,
    }


def _cell(text: str) -> str:
    """Source text for a Markdown table cell: a `|` would end the cell."""
    return text.replace("|", "\\|")


def render_md(m: dict) -> str:
    c = counts(m)
    out = [f"# Review map: {m['title']}", "",
           f"`{m['base'][:7]}..{m['head'][:7]}` · {c['code_files']} code files "
           f"(+{c['code_plus']} −{c['code_minus']}) · {c['test_files']} test "
           f"files (+{c['test_plus']} −{c['test_minus']})", "",
           "## 1. Code", ""]
    cov = m.get("coverage")
    out += ["| File | Role | +/− | Functions |" + (" Tested |" if cov else ""),
            "|---|---|---|---|" + ("---|" if cov else "")]
    for f in m["code"]:
        fns = ", ".join(f"{x['kind']} `{_cell(x['name'])}`"
                        for x in f["functions"])
        out.append(f"| `{_cell(f['path'])}` | {f['role']} | +{f['plus']} "
                   f"−{f['minus']} | {fns or '—'} |"
                   + (f" {_md_tested(f, cov['uncovered'] or {})} |"
                      if cov else ""))
    out += ["", "## 2. Tests", ""]
    if m["tests"]:
        out += ["| Status | Test | What it checks |" + (" Covers |" if cov else ""),
                "|---|---|---|" + ("---|" if cov else "")]
        for t in m["tests"]:
            doc = _cell(t["doc"]) if t["doc"] else "_no `///` comment_"
            quiet = _not_covering(t)
            if quiet is not None:
                covers = _cell(quiet[1])
            else:
                covers = (f"{FAILS_AT_HEAD}; " if t.get("fails") else "") + \
                    "; ".join(f"`{_cell(p.rsplit('/', 1)[-1])}` {_ranges(v)}"
                              for p, v in t["covers"].items())
            out.append(f"| {t['status']} | `{_cell(t['path'])}` "
                       f"`{_cell(t['name'])}` | {doc} |"
                       + (f" {covers or '—'} |" if cov else ""))
    else:
        out.append("No test added, removed or changed.")
    loose = [s for s in m["snapshots"] if not s["claimed"]]
    if loose:
        out += ["", "Snapshots whose test is not in the diff:", ""]
        out += [f"- `{s['path']}`" for s in loose]
    return "\n".join(out + _evidence_md(m)) + "\n"


def _evidence_md(m: dict, heading: str = "### {}", text=str,
                 title: str | None = "## 3. Evidence") -> list[str]:
    """Section 3 of the Markdown: the parts of `_evidence_parts`, the same
    the page shows, since the agent reports from the Markdown. The comment
    passes its own `heading` form, `text` escape and no `title`."""
    out = []
    for part in _evidence_parts(m):
        blocks = [heading.format(text(part.heading))]
        if part.intro:
            blocks.append(text(part.intro[0]))
        if part.items:
            blocks.append("\n".join(f"- {text(md)}" for md, _ in part.items))
        elif part.empty:
            blocks.append(text(part.empty))
        if part.note:
            blocks.append(text(part.note))
        out += ["", "\n\n".join(blocks)]
    if not out or title is None:
        return out
    return ["", title] + out


def _md_tested(f: dict, uncovered: dict) -> str:
    if "changed_instrumented" not in f:
        return "—"
    untested = uncovered.get(f["path"])
    return _tested_count(f) + (f"; untested {_ranges(untested)}"
                               if untested else "")


# A file's count when no selected test produced a report: "0 of 0" would
# read as a file with nothing to test. Its own name: the Evidence list's
# NOT_MEASURED names a file, not its lines.
LINES_NOT_MEASURED = "lines not measured"


def _tested_count(f: dict) -> str:
    if f["changed_instrumented"] is None:
        return LINES_NOT_MEASURED
    return (f'{f["changed_tested"]} of {f["changed_instrumented"]} changed '
            'lines tested')


# --- GitHub comment --------------------------------------------------------

# The first line of the map's PR comment, by which a tool finds it to edit.
COMMENT_MARKER = "<!-- review-map -->"
# GitHub refuses a comment body longer than this many characters.
COMMENT_LIMIT = 65536
# The statuses idoud:review-pr ranks, first in STATUS_ORDER: the comment
# opens on them.
PROBLEM_STATUSES = STATUS_ORDER[:3]
# A section with more tests than this lists them per test file.
SPLIT_AT = 10
# The detail a comment over the limit drops, in this order, each with
# what its note says the page has.
DROP_ORDER = (("other", "this list"),
              ("asserts", "their assertions before and after"),
              ("code", "the code table"),
              ("evidence", "the evidence"))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _comment_text(text: str) -> str:
    """Text for the comment: `<`, `>` and `&` outside code spans are
    escaped, so `Vec<String>` shows and the text cannot close a tag, and a
    leading list or heading marker is escaped."""
    text = " ".join(text.split())
    out, at = [], 0
    # A code span: a run of backticks, its text, then a run of the same length.
    for span in re.finditer(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", text):
        out += [html.escape(text[at:span.start()], quote=False), span.group()]
        at = span.end()
    text = "".join(out + [html.escape(text[at:], quote=False)])
    # A leading `#`, `-`, `+`, `*` or `1.` would make a heading or a list.
    return re.sub(r"^([#+*-]|\d+[.)])(?=\s)",
                  lambda x: x[0][:-1] + "\\" + x[0][-1], text)


def _fence(text: str) -> str:
    """Backticks one longer than any run in `text`, so it cannot end a
    code span or block it sits in."""
    return "`" * (1 + max((len(r) for r in re.findall("`+", text)), default=0))


def _code(text: str) -> str:
    """`text` as an inline code span, whatever backticks it holds."""
    fence = _fence(text)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _left_out(what: str) -> list[str]:
    return [f"Left out to fit GitHub's comment limit; the review map page "
            f"has {what}.", ""]


def _assert_diff(t: dict) -> list[str]:
    """A `diff` block of the test's assertions before (`-`) and after (`+`)."""
    lines = [f"- {a}" for a in t.get("asserts_removed", [])]
    if t["status"] != "added":
        lines += [f"+ {a}" for a in t.get("asserts_added", [])]
    for name, inner in t.get("helper_asserts", {}).items():
        lines += [f"+ {a}  // in {name}" for a in inner]
    if not lines:
        return []
    fence = max(_fence("\n".join(lines)), "```", key=len)
    return [f"{fence}diff", *lines, fence]


def _comment_test(t: dict, asserts: bool) -> list[str]:
    name = _code(t["name"])
    if t.get("link"):
        name = f"[{name}]({t['link']})"
    where = _code(f"{t['path']}:{t['line'] or t.get('old_line')}")
    lines = [f"- **{t['status']}** {name} · {where}",
             "  " + (_comment_text(t["doc"]) if t["doc"]
                     else "_no `///` comment_")]
    if t.get("doc_before"):
        lines.append(f"  was: {_comment_text(t['doc_before'])}")
    if t.get("moved_from"):
        lines.append(f"  moved from {_code(t['moved_from'])}")
    lines += [f"  lost {_code(a)}" for a in t.get("attrs_removed", [])]
    lines += [f"  gained {_code(a)}" for a in t.get("attrs_added", [])]
    lines += [f"  snapshot {_code(s.rsplit('/', 1)[-1])} changed"
              for s in t.get("snapshots", [])]
    block = _assert_diff(t) if asserts else []
    if block:
        lines += ["", *(f"  {line}" for line in block)]
    return lines + [""]


def _section(summary: str, body: list[str], open_: bool = False) -> list[str]:
    """A `<details>`; GitHub renders Markdown in it only after a blank
    line."""
    return [f"<details{' open' if open_ else ''}>", f"<summary>{summary}</summary>",
            "", *body, "</details>", ""]


def _test_list(tests: list[dict], asserts: bool) -> list[str]:
    if len(tests) <= SPLIT_AT:
        return [line for t in tests for line in _comment_test(t, asserts)]
    by_file: dict[str, list[dict]] = {}
    for t in tests:
        by_file.setdefault(t["path"], []).append(t)
    return [line for path, group in by_file.items() for line in _section(
        f"<code>{_e(path)}</code> ({len(group)})",
        [x for t in group for x in _comment_test(t, asserts)])]


def _comment_summary(m: dict) -> str:
    c = counts(m)
    code = (f"{_plural(c['code_files'], 'code file')} "
            f"(+{c['code_plus']} −{c['code_minus']})")
    if m["tests"]:
        parts = []
        problems = [f"{c[s]} {s}" for s in PROBLEM_STATUSES if c[s]]
        if problems:
            parts.append("⚠ " + ", ".join(problems))
        rest = [f"{c[s]} {s}" for s in STATUS_ORDER
                if s not in PROBLEM_STATUSES and c[s]]
        if rest:
            parts.append(", ".join(rest))
        tests = f"{_plural(len(m['tests']), 'test')}: {' · '.join(parts)}"
    else:
        tests = "no test changed"
    return (f"<b>Review map</b> · <code>{m['base'][:7]}..{m['head'][:7]}</code>"
            f" · {code} · {tests}")


def _code_table(m: dict) -> list[str]:
    if not m["code"]:
        return ["No code changed.", ""]
    cov = m.get("coverage")
    out = ["| File | Role | +/− | Functions |" + (" Tested |" if cov else ""),
           "|---|---|---|---|" + ("---|" if cov else "")]
    for f in m["code"]:
        fns = ", ".join(f"{x['kind']} `{_cell(x['name'])}`"
                        for x in f["functions"])
        path = f"`{_cell(f['path'])}`"
        if f.get("link"):
            path = f"[{path}]({f['link']})"
        out.append(f"| {path} | {f['role']} | +{f['plus']} −{f['minus']} | "
                   f"{fns or '—'} |"
                   + (f" {_md_tested(f, cov['uncovered'] or {})} |"
                      if cov else ""))
    return out + [""]


def _comment(m: dict, level: int = 0, keep: int | None = None) -> str:
    """The comment with the first `level` items of DROP_ORDER left out,
    and only the first `keep` problem tests when `keep` is set."""
    dropped = dict(DROP_ORDER[:level])
    asserts = "asserts" not in dropped
    problems = [t for t in m["tests"] if t["status"] in PROBLEM_STATUSES]
    rest = [t for t in m["tests"] if t["status"] not in PROBLEM_STATUSES]
    out = [COMMENT_MARKER, "<details>", f"<summary>{_comment_summary(m)}</summary>",
           ""]
    if problems:
        shown = problems[:keep]
        body = _test_list(shown, asserts)
        if not asserts:
            body += _left_out(dropped["asserts"])
        left = len(problems) - len(shown)
        if left:
            body += _left_out(f"the other {_plural(left, 'problem test')}")
        out += _section(f"⚠ Tests to check ({len(problems)})", body,
                        open_=True)
    files = _plural(len(m["code"]), "file")
    out += _section(f"Code ({files})", _left_out(dropped["code"])
                    if "code" in dropped else _code_table(m))
    loose = [s for s in m["snapshots"] if not s["claimed"]]
    if rest or loose:
        body = _left_out(dropped["other"]) if "other" in dropped \
            else _test_list(rest, asserts)
        if loose and "other" not in dropped:
            body += ["Snapshots whose test is not in the diff:", "",
                     *(f"- {_code(s['path'])}" for s in loose), ""]
        title = f"Other tests ({len(rest)})"
        if loose:
            title += f" and {_plural(len(loose), 'snapshot')}"
        out += _section(title, body)
    ev = _evidence_md(m, heading="**{}**", text=_comment_text, title=None)
    if ev:
        out += _section("Evidence", _left_out(dropped["evidence"])
                        if "evidence" in dropped else ev + [""])
    return "\n".join(out + ["</details>"]) + "\n"


def render_comment(m: dict, limit: int = COMMENT_LIMIT) -> str:
    """The map as one GitHub PR comment: closed under a summary line, the
    tests to check open first. Over `limit` characters it drops the detail
    of DROP_ORDER one item at a time, then problem tests from the end,
    and says what it left out."""
    for level in range(len(DROP_ORDER)):
        text = _comment(m, level)
        if len(text) <= limit:
            return text
    problems = sum(t["status"] in PROBLEM_STATUSES for t in m["tests"])
    for keep in range(problems, -1, -1):
        text = _comment(m, len(DROP_ORDER), keep)
        if len(text) <= limit:
            break
    # With no problem test left the comment is its summary and a few
    # notes, far under GitHub's limit.
    return text


PAGE = string.Template(r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>$title_tag</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* Layout: one reading column; the code section first, then the test table. */
:root {
  --bg: #f6f7f9; --surface: #ffffff; --fg: #1d2330; --muted: #5d6676;
  --line: #dde1e8; --accent: #2f5fd0;
  --add-bg: #e6f4ea; --add-fg: #1a6b35; --del-bg: #fbe9e9; --del-fg: #a32727;
  --warn-bg: #fff3d6; --warn-fg: #8a5a00; --code-bg: #f1f3f6;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #12151b; --surface: #1a1e26; --fg: #e3e7ee; --muted: #98a2b3;
  --line: #2c3340; --accent: #7aa2ff;
  --add-bg: #15301f; --add-fg: #7fd69a; --del-bg: #3a1a1c; --del-fg: #ff9a9a;
  --warn-bg: #3a2e10; --warn-fg: #f3c560; --code-bg: #161a21; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #12151b; --surface: #1a1e26; --fg: #e3e7ee; --muted: #98a2b3;
  --line: #2c3340; --accent: #7aa2ff;
  --add-bg: #15301f; --add-fg: #7fd69a; --del-bg: #3a1a1c; --del-fg: #ff9a9a;
  --warn-bg: #3a2e10; --warn-fg: #f3c560; --code-bg: #161a21; color-scheme: dark }
* { box-sizing: border-box }
body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.5 var(--sans);
  padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px)); padding-block: 24px 48px }
main { max-width: 1100px; margin: 0 auto; display: grid; gap: 28px }
a { color: var(--accent) }
code, .mono { font-family: var(--mono); font-size: 13px }
h1 { font-size: 24px; margin: 0; text-wrap: balance }
h2 { font-size: 18px; margin: 0 0 12px; display: flex; gap: 10px; align-items: baseline }
h2 small { color: var(--muted); font-weight: 400; font-size: 13px }
.eyebrow { text-transform: uppercase; letter-spacing: .08em; font-size: 12px; color: var(--muted) }
.meta { color: var(--muted); font-size: 13px; display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px }
.tally { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px }
.pill { display: inline-block; border-radius: 999px; padding: 1px 9px; font-size: 12px;
  border: 1px solid var(--line); background: var(--surface); white-space: nowrap }
.st-removed, .st-switched-off, .fn-removed { background: var(--del-bg); color: var(--del-fg); border-color: transparent }
.st-meaning-changed { background: var(--warn-bg); color: var(--warn-fg); border-color: transparent }
.st-added, .st-switched-on, .fn-added { background: var(--add-bg); color: var(--add-fg); border-color: transparent }
.fn-changed { color: var(--accent) }
.file { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; overflow: hidden }
.file + .file { margin-top: 12px }
.file > summary { cursor: pointer; padding: 10px 14px; display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center }
.file > summary .path { font-family: var(--mono); font-size: 13px; font-weight: 600; min-width: 0; overflow-wrap: anywhere }
.num { font-variant-numeric: tabular-nums; font-size: 12px }
.plus { color: var(--add-fg) } .minus { color: var(--del-fg) }
.fns { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 14px 10px }
.diff { overflow-x: auto; border-top: 1px solid var(--line); background: var(--code-bg) }
.diff table { border-collapse: collapse; width: 100%; font-family: var(--mono); font-size: 12.5px }
.diff td { padding: 0 8px; white-space: pre; vertical-align: top }
.diff td.n { color: var(--muted); text-align: right; user-select: none; width: 1%; font-variant-numeric: tabular-nums }
.diff tr.hh td { color: var(--muted); padding-block: 4px }
.diff tr.add td.t { background: var(--add-bg) } .diff tr.del td.t { background: var(--del-bg) }
.filters { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px }
.filters button { font: inherit; font-size: 12px; cursor: pointer }
.filters button[aria-pressed="false"] { opacity: .45 }
.filters button:focus-visible, summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px }
.tablewrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 8px }
table.tests { border-collapse: collapse; width: 100%; font-size: 14px }
table.tests th { text-align: left; font-size: 12px; color: var(--muted); font-weight: 600; padding: 8px 12px; border-bottom: 1px solid var(--line) }
table.tests td { padding: 10px 12px; border-bottom: 1px solid var(--line); vertical-align: top }
table.tests tr:last-child td { border-bottom: 0 }
.tname { font-family: var(--mono); font-size: 13px; font-weight: 600; overflow-wrap: anywhere }
.tpath { color: var(--muted); font-size: 12px; overflow-wrap: anywhere }
.nodoc { color: var(--muted); font-style: italic }
.asserts { margin: 6px 0 0; padding: 0; list-style: none; display: grid; gap: 3px }
.asserts li { font-family: var(--mono); font-size: 12px; padding: 2px 6px; border-radius: 4px; overflow-wrap: anywhere }
.asserts .a-add { background: var(--add-bg); color: var(--add-fg) }
.asserts .a-del { background: var(--del-bg); color: var(--del-fg) }
.asserts .a-note { color: var(--muted); padding-inline: 0 }
.st-assertions-moved { background: var(--warn-bg); color: var(--warn-fg); border-color: transparent; opacity: .85 }
details.body > summary { cursor: pointer; color: var(--accent); font-size: 12px; margin-top: 6px }
details.body pre { margin: 6px 0 0; padding: 8px; background: var(--code-bg); border-radius: 6px; overflow-x: auto; font-size: 12px }
.empty { color: var(--muted) }
.evidence { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px }
.evidence h3 { font-size: 15px; margin: 14px 0 4px } .evidence h3:first-of-type { margin-top: 0 }
.evidence ul { margin: 6px 0; padding-left: 18px } .evidence ul.plain { list-style: none; padding: 0; display: grid; gap: 4px }
footer { color: var(--muted); font-size: 12px }
@media (prefers-reduced-motion: reduce) { * { transition: none !important } }
$coverage_css</style>
</head>
<body>
<main>
<header>
  <div class="eyebrow">Review map</div>
  <h1>$title</h1>
  <div class="meta">$meta</div>
  <div class="tally">$tally</div>
</header>
<section aria-labelledby="code-h">
  <h2 id="code-h">1 · Changed code <small>$code_note</small></h2>
  $code
</section>
<section aria-labelledby="tests-h">
  <h2 id="tests-h">2 · Tests the change touches <small>$tests_note</small></h2>
  $filters
  $tests
</section>
$snapshots
$evidence
<footer>Built by <code>review_map.py</code> from <span class="mono">$range</span>. Test files: <span class="mono">$test_paths</span>.</footer>
</main>
<script>
document.querySelectorAll(".filters button").forEach(function (b) {
  b.addEventListener("click", function () {
    var on = b.getAttribute("aria-pressed") !== "true";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    document.querySelectorAll('tr[data-status="' + b.dataset.status + '"]')
      .forEach(function (r) { r.hidden = !on; });
  });
});
$coverage_js</script>
</body>
</html>
""")


# Only a page with a coverage run gets these, so a page without one stays
# byte for byte what it was.
COVERAGE_CSS = """.diff td.cov { width: 1%; padding: 0 6px; text-align: center; user-select: none; font-size: 11px; font-variant-numeric: tabular-nums }
.diff td.cov-tested { color: var(--add-fg) }
.diff td.cov-untested { color: var(--del-fg); background: var(--del-bg); font-weight: 700 }
.diff td.cov details { display: inline-block }
.diff td.cov summary { cursor: pointer; list-style: none }
.diff td.cov summary::-webkit-details-marker { display: none }
.diff td.cov summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px }
.diff td.cov details ul { margin: 2px 0; padding: 4px 8px; list-style: none; text-align: left; color: var(--fg); background: var(--surface); border: 1px solid var(--line); border-radius: 6px; font-weight: 400 }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap }
.diff tr:target td.t { background: var(--warn-bg) }
.cov-legend { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; font-size: 13px; color: var(--muted) }
.cov-legend + p { margin: 4px 0 12px }
.mark-tested { color: var(--add-fg); font-family: var(--mono) }
.mark-untested { color: var(--del-fg); background: var(--del-bg); font-family: var(--mono); padding: 0 4px; border-radius: 3px }
.cov-legend button { font: inherit; font-size: 12px; cursor: pointer; color: var(--fg) }
.cov-legend button[aria-pressed="true"] { border-color: var(--accent); color: var(--accent) }
.cov-legend button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px }
"""

COVERAGE_JS = """var onlyUntested = document.getElementById("only-untested");
onlyUntested.addEventListener("click", function () {
  var on = onlyUntested.getAttribute("aria-pressed") !== "true";
  onlyUntested.setAttribute("aria-pressed", on ? "true" : "false");
  document.querySelectorAll("tbody.hunk:not([data-untested])")
    .forEach(function (h) { h.hidden = on; });
});
"""

# In place of the legend when no selected test produced a report.
NO_MARKS = ('<p class="tpath">No selected test ran under coverage, so no '
            'line is marked.</p>')
# In place of the legend when the reports mark no line of the changed code
# (no changed code file is Rust, or none is in a report).
NO_LINE_MARKED = ('<p class="tpath">No changed line is in a coverage report, '
                  'so no line is marked.</p>')

# The marks the legend explains; `_coverage_note` adds the filter or the
# all-clear, and the limit of what "tested" means.
COVERAGE_LEGEND = (
    '<span><span class="mark-tested">✓N</span> N selected tests ran the line '
    '(select ✓N for their names)</span>'
    '<span><span class="mark-untested">✗</span> instrumented, no selected '
    'test ran it</span>'
    '<span>no mark: not instrumented, or removed</span>')
ONLY_UNTESTED_BUTTON = (
    '<button type="button" class="pill" id="only-untested" '
    'aria-pressed="false">only hunks with untested lines</button>')
ALL_TESTED = "<span>every instrumented changed line is tested</span>"
TESTED_MEANS = ("Tested means a selected test (up to --max-tests) ran the "
                "line, not that it asserts what the line does.")


def _coverage_note(m: dict) -> tuple[str, bool]:
    """What the page says above the changed code about the line marks, and
    whether it offers the filter (and so needs its script). The filter is
    offered only when some changed line is untested: with none it would
    hide every hunk."""
    cov = m.get("coverage")
    if cov is None:
        return "", False
    if cov["uncovered"] is None:
        return NO_MARKS, False
    if not any(f.get("line_coverage") for f in m["code"]):
        return NO_LINE_MARKED, False
    filtered = bool(cov["uncovered"])
    # A test that did not run is named on no line, so a line only it runs
    # reads untested: say so next to the marks, not only in Evidence.
    n = len(cov["errors"])
    did_not_run = (f" {n} selected test{'s' if n > 1 else ''} did not run "
                   f"(see Evidence), so a line only "
                   f"{'they run' if n > 1 else 'it runs'} reads ✗."
                   if n else "")
    return ('<div class="cov-legend">' + COVERAGE_LEGEND
            + (ONLY_UNTESTED_BUTTON if filtered else ALL_TESTED) + '</div>'
            f'<p class="tpath">{TESTED_MEANS}{did_not_run}</p>'), filtered


def _e(text) -> str:
    return html.escape(str(text), quote=True)


def _slug(status: str) -> str:
    return status.replace(" ", "-")


def _link(text: str, href: str | None) -> str:
    return f'<a href="{_e(href)}">{text}</a>' if href else text


def _diff_table(hunks: list, path: str | None = None,
                lines: dict | None = None, added=frozenset()) -> str:
    """The diff as a table. With `lines`, a code file's line coverage, each
    head line gets a gutter mark and an anchor, and each hunk is its own
    `tbody` so the page can show only the hunks with untested changed
    lines. A changed line is one of `added`, the file's changed lines as
    its count reads them; any other untested line (context, or a `+` line
    of an inline `cfg(test)` module) keeps its mark but does not count."""
    marked = lines is not None
    out = []
    for h in hunks:
        rows = ['<tr class="hh"><td class="n"></td><td class="n"></td>'
                + ('<td class="n"></td>' if marked else '')
                + f'<td class="t">{_e(h["header"])}</td></tr>']
        untested = False
        for kind, old, new, text in h["lines"]:
            cls = {"+": "add", "-": "del"}.get(kind, "ctx")
            state = lines.get(str(new)) \
                if lines is not None and new else None
            untested |= new in added and bool(
                state and state["state"] == "untested")
            # A caller that passes `lines` passes `path` too.
            anchor = (
                f' id="{_line_id(path, new)}"'  # type: ignore[arg-type]
                if marked and new else "")
            rows.append(f'<tr class="{cls}"{anchor}><td class="n">{old or ""}</td>'
                        f'<td class="n">{new or ""}</td>'
                        + (_mark(state) if marked else "")
                        + f'<td class="t">{_e(kind + text)}</td></tr>')
        if marked:
            rows = ['<tbody class="hunk"'
                    + (' data-untested>' if untested else '>'), *rows,
                    '</tbody>']
        out.append("".join(rows))
    return f'<div class="diff"><table>{"".join(out)}</table></div>'


def _line_id(path: str, line: int) -> str:
    return f'L-{re.sub(r"[^A-Za-z0-9_]+", "-", path)}-{line}'


def _mark(state: dict | None) -> str:
    """The coverage gutter cell of one head line. A tested mark is a
    disclosure, so its test names open by keyboard, tap or click, not only
    on hover; an untested mark carries text a screen reader reads."""
    if not state:
        return '<td class="cov"></td>'
    if state["state"] == "untested":
        return ('<td class="cov cov-untested" title="No selected test runs '
                'this line">✗<span class="sr">untested: no selected test '
                'runs this line</span></td>')
    tests = [short_test(t) for t in state["tests"]]
    label = f'Run by {len(tests)} selected test{"s" if len(tests) > 1 else ""}'
    title = _e(f"{label}:\n" + "\n".join(tests))
    names = "".join(f"<li>{_e(t)}</li>" for t in tests)
    return (f'<td class="cov cov-tested"><details><summary aria-label="{label}" '
            f'title="{title}">✓{len(tests)}</summary><ul>{names}</ul>'
            '</details></td>')


def short_test(key: str) -> str:
    """A test key `<path>::<name>` as `module::name`: the module path of
    its file, or its binary's name for a binary's root file."""
    path, _, name = key.partition("::")
    binary, module = module_path(path)
    return "::".join(p for p in (module or binary, name) if p)


def _asserts(t: dict) -> str:
    items = [f'<li class="a-del">− {_e(a)}</li>' for a in t.get("asserts_removed", [])]
    if t["status"] != "added":
        items += [f'<li class="a-add">+ {_e(a)}</li>' for a in t.get("asserts_added", [])]
    for name, inner in t.get("helper_asserts", {}).items():
        items.append(f'<li class="a-note">in <code>{_e(name)}</code>:</li>')
        items += [f'<li class="a-add">+ {_e(a)}</li>' for a in inner]
    return f'<ul class="asserts">{"".join(items)}</ul>' if items else ""


def _not_covering(t: dict) -> tuple[bool, str] | None:
    """The Covers text of a row that lists no changed line, with whether
    it is a problem (the test did not run, or fails), or None when the row
    lists some. A test whose run failed says so: it must never read as a
    test that ran and covered nothing."""
    if "covers" not in t:
        return False, "not run" if t["status"] != "removed" else ""
    if t.get("error"):
        return True, f"did not run: {t['error']}"
    if t["covers"]:
        return None
    return (True, FAILS_AT_HEAD) if t.get("fails") else (False, "no changed line")


# A selected test that ran and failed: it is a finding, not a tool error.
FAILS_AT_HEAD = "fails at the head"


def _covers(t: dict, pr_url: str | None) -> str:
    quiet = _not_covering(t)
    if quiet is not None:
        bad, text = quiet
        return f'<td class="{"minus" if bad else "nodoc"}">{_e(text)}</td>'
    parts = ([f'<div class="minus">{FAILS_AT_HEAD}</div>']
             if t.get("fails") else [])
    parts += [f'<div>{_link(_e(p.rsplit("/", 1)[-1]), file_anchor(pr_url, p, "R", lines[0]))}'
             f' <span class="mono">{_e(_ranges(lines))}</span></div>'
             for p, lines in t["covers"].items()]
    return f'<td>{"".join(parts)}</td>'


# Said only when no selected test produced a report: then no line is known
# to be instrumented, and an empty uncovered list proves nothing.
NOTHING_RAN = ("No selected test ran under coverage, so nothing is known "
               "about which changed lines the tests run.")
# Said only when at least one selected test produced a report, and every
# changed Rust file is in one.
ALL_RUN = "Every instrumented changed line is run by a selected test."
NOT_MEASURED = "not measured"
UNMEASURED_NOTE = ("A file not measured is in no coverage report: a build "
                   "script, or code the run did not compile (a feature left "
                   "off, a crate no selected test links). No selected test "
                   "is known to run it.")


TEST_FIRST_INTRO = ("The tests added by the test-only commits, run at {}; "
                    "each should fail or not build.")
NO_MUTANTS = "None in the changed code."


def _sentence(note: str) -> str:
    return f"{note[:1].upper()}{note[1:]}."


def _coverage_count(cov: dict) -> str:
    ran = len(cov["selected"]) - len(cov["errors"])
    failed = len(cov.get("failed", {}))
    return (f"{ran} tests run one at a time under coverage"
            + (f", {failed} {'fails' if failed == 1 else 'fail'} at the head"
               if failed else "")
            + (f", {len(cov['errors'])} did not run" if cov["errors"] else "")
            + ".")


def _runs(lines) -> list[list[int]]:
    """Line numbers grouped into runs of consecutive lines."""
    out: list[list[int]] = []
    run: list[int] = []
    for n in sorted(lines):
        if run and n == run[-1] + 1:
            run.append(n)
        else:
            if run:
                out.append(run)
            run = [n]
    if run:
        out.append(run)
    return out


def _run_text(run: list[int]) -> str:
    return f"{run[0]}–{run[-1]}" if len(run) > 1 else str(run[0])


def _ranges(lines) -> str:
    return ", ".join(_run_text(r) for r in _runs(lines))


# The pill of each test-first outcome: green for a test that fails before
# the change, red for one that passes there. Any other outcome (no test
# matched, an unknown exit) means the test did not run, and is neither.
OUTCOME_CLASS = {"fails": "st-added", "does not build": "st-added",
                 "passes": "st-removed"}


def _outcome_class(outcome: str) -> str:
    return OUTCOME_CLASS.get(outcome, "")


def _outcome_text(outcome: str) -> str:
    return outcome if outcome in OUTCOME_CLASS else f"did not run: {outcome}"


@dataclasses.dataclass
class EvidencePart:
    """One part of section 3. `intro` and each item are a (Markdown, HTML)
    pair; `empty` is said in place of the items when there are none."""
    heading: str
    intro: tuple[str, str] | None = None
    items: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    empty: str | None = None
    note: str | None = None
    plain: bool = False


def _evidence_parts(m: dict) -> list[EvidencePart]:
    """The Evidence section once, for both outputs: uncovered changed
    lines, the test-first check and missed mutants, each only when it was
    run."""
    parts = []
    cov = m.get("coverage")
    if cov:
        count = _coverage_count(cov)
        # A file in no report is not known to run: it is listed, and the
        # all-clear is left out.
        unmeasured = cov.get("unmeasured") or []
        parts.append(EvidencePart(
            "Changed lines no selected test runs", intro=(count, _e(count)),
            items=[(f"`{p}` {_ranges(lines)}",
                    _link(_e(p), file_anchor(m["pr_url"], p, "R", lines[0]))
                    + ' <span class="mono">' + ", ".join(
                        f'<a href="#{_line_id(p, r[0])}">{_run_text(r)}</a>'
                        for r in _runs(lines)) + '</span>')
                   for p, lines in (cov["uncovered"] or {}).items()]
            + [(f"`{p}` {NOT_MEASURED}",
                _link(_e(p), file_anchor(m["pr_url"], p))
                + f' <span class="nodoc">{NOT_MEASURED}</span>')
               for p in unmeasured],
            empty=NOTHING_RAN if cov["uncovered"] is None else ALL_RUN,
            note=UNMEASURED_NOTE if unmeasured else None))
        if cov.get("failed"):
            parts.append(EvidencePart(
                "Selected tests that fail at the head",
                items=[(f"`{k}`", f"<code>{_e(k)}</code>")
                       for k in cov["failed"]]))
        if cov["errors"]:
            parts.append(EvidencePart(
                "Selected tests that did not run",
                items=[(f"`{k}`: {e['reason']}",
                        f"<code>{_e(k)}</code>: {_e(e['reason'])}")
                       for k, e in cov["errors"].items()]))
    tf = m.get("test_first")
    if tf:
        sha = tf["commit"][:7] if tf["commit"] else None
        ignored = " (marked #[ignore] there)"
        parts.append(EvidencePart(
            "Before the change", plain=True,
            intro=(TEST_FIRST_INTRO.format(f"`{sha}`"),
                   TEST_FIRST_INTRO.format(f'<span class="mono">{sha}</span>'))
            if sha else None,
            items=[(f"{_outcome_text(r['outcome'])}: `{r['name']}`"
                    + (ignored if r.get("ignored") else ""),
                    f'<span class="pill {_outcome_class(r["outcome"])}">'
                    f'{_e(_outcome_text(r["outcome"]))}</span> '
                    f'<code>{_e(r["name"])}</code>'
                    + (f' <span class="tpath">{_e(ignored.strip())}</span>'
                       if r.get("ignored") else ""))
                   for r in tf["results"]],
            note=_sentence(tf["note"]) if tf["note"] else None))
    mut = m.get("mutants")
    if mut is not None:
        parts.append(EvidencePart(
            "Mutants no test caught", empty=NO_MUTANTS,
            items=[(f"`{x['path']}:{x['line']}`"
                    + (f" in `{x['function']}`" if x.get("function") else "")
                    + f": {x['mutant']}",
                    _link(_e(f"{x['path']}:{x['line']}"),
                          file_anchor(m["pr_url"], x["path"], "R", x["line"]))
                    + (f' in <code>{_e(x["function"])}</code>'
                       if x.get("function") else "")
                    + f': {_e(x["mutant"])}') for x in mut]))
    return parts


def _evidence(m: dict) -> str:
    """Section 3 of the page: the parts of `_evidence_parts`."""
    out = []
    for part in _evidence_parts(m):
        out.append(f"<h3>{_e(part.heading)}</h3>")
        if part.intro:
            out.append(f'<p class="tpath">{part.intro[1]}</p>')
        if part.items:
            out.append(('<ul class="plain">' if part.plain else "<ul>")
                       + "".join(f"<li>{h}</li>" for _, h in part.items)
                       + "</ul>")
        elif part.empty:
            out.append(f"<p>{_e(part.empty)}</p>")
        if part.note:
            out.append(f'<p class="tpath">{_e(part.note)}</p>')
    if not out:
        return ""
    return ('<section aria-labelledby="ev-h" class="evidence"><h2 id="ev-h">3 · '
            'Evidence <small>from running the tests</small></h2>'
            + "".join(out) + '</section>')


def _test_row(t: dict, pr_url: str | None = None, with_covers=False) -> str:
    where = f'{t["path"]}:{t["line"] or t.get("old_line")}'
    name = _link(f'<span class="tname">{_e(t["name"])}</span>', t["link"])
    doc = _e(t["doc"]) if t["doc"] else '<span class="nodoc">no /// comment</span>'
    notes = []
    if t.get("doc_before"):
        notes.append(f'<div class="tpath">was: {_e(t["doc_before"])}</div>')
    if t.get("moved_from"):
        notes.append(f'<div class="tpath">moved from {_e(t["moved_from"])}</div>')
    for a in t.get("attrs_removed", []):
        notes.append(f'<div class="tpath">lost <code>{_e(a)}</code></div>')
    for a in t.get("attrs_added", []):
        notes.append(f'<div class="tpath">gained <code>{_e(a)}</code></div>')
    for s in t.get("snapshots", []):
        notes.append(f'<div class="tpath">snapshot <code>{_e(s.rsplit("/", 1)[-1])}</code> changed</div>')
    code = t.get("diff") or t.get("body") or ""
    label = "test diff" if t.get("diff") else "test body"
    body = (f'<details class="body"><summary>{label}</summary>'
            f'<pre>{_e(code)}</pre></details>') if code else ""
    return (f'<tr data-status="{_e(t["status"])}">'
            f'<td><span class="pill st-{_slug(t["status"])}">{_e(t["status"])}</span></td>'
            f'<td>{name}<div class="tpath">{_e(where)}</div></td>'
            f'<td>{doc}{"".join(notes)}{_asserts(t)}{body}</td>'
            + (_covers(t, pr_url) if with_covers else "") + '</tr>')


def render_html(m: dict) -> str:
    c = counts(m)
    files = []
    for f in m["code"]:
        fns = "".join(
            f'<span class="pill fn-{x["kind"]}">{x["kind"]} '
            f'<code>{_e(x["name"])}</code></span>' for x in f["functions"])
        moved = (f' <span class="tpath">from {_e(f["old_path"])}</span>'
                 if f["status"] == "R" else "")
        path = _link(f'<span class="path">{_e(f["path"])}</span>', f["link"])
        files.append(
            f'<details class="file" open><summary>{path}{moved}'
            f'<span class="pill">{f["role"]}</span>'
            f'<span class="num"><span class="plus">+{f["plus"]}</span> '
            f'<span class="minus">−{f["minus"]}</span></span>'
            + (f'<span class="num">{_tested_count(f)}</span>'
               if "changed_instrumented" in f else "")
            + '</summary>'
            + (f'<div class="fns">{fns}</div>' if fns else "")
            + (_diff_table(f["hunks"], f["path"], f.get("line_coverage"),
                           set(f.get("added", ())))
               if f["hunks"] else "")
            + "</details>")
    present = [s for s in STATUS_ORDER if c[s]]
    filters = "".join(
        f'<button type="button" class="pill st-{_slug(s)}" data-status="{_e(s)}" '
        f'aria-pressed="true">{_e(s)} · {c[s]}</button>' for s in present)
    cov = "coverage" in m
    if m["tests"]:
        rows = "".join(_test_row(t, m["pr_url"], cov) for t in m["tests"])
        tests = ('<div class="tablewrap"><table class="tests"><thead><tr>'
                 '<th>Status</th><th>Test</th><th>What it checks</th>'
                 + ('<th>Covers changed lines</th>' if cov else '')
                 + f'</tr></thead><tbody>{rows}</tbody></table></div>')
    else:
        tests = '<p class="empty">No test added, removed or changed.</p>'
    loose = [s for s in m["snapshots"] if not s["claimed"]]
    snaps = ""
    if loose:
        items = "".join(
            f'<details class="file"><summary><span class="path">{_e(s["path"])}</span>'
            f'<span class="num"><span class="plus">+{s["plus"]}</span> '
            f'<span class="minus">−{s["minus"]}</span></span></summary>'
            f'{_diff_table(s["hunks"])}</details>' for s in loose)
        snaps = ('<section aria-labelledby="snap-h"><h2 id="snap-h">Snapshots '
                 '<small>changed, test not in the diff</small></h2>'
                 f'{items}</section>')
    range_ = f'{m["base"][:7]}..{m["head"][:7]}'
    meta = [f'<span class="mono">{_e(range_)}</span>']
    if m["pr_url"]:
        meta.append(f'<a href="{_e(m["pr_url"])}">{_e(m["pr_url"])}</a>')
    tally = [
        f'<span class="pill">{c["code_files"]} code files · '
        f'<span class="plus">+{c["code_plus"]}</span> '
        f'<span class="minus">−{c["code_minus"]}</span></span>',
        f'<span class="pill">{c["functions"]} functions touched</span>',
        f'<span class="pill">{c["test_files"]} test files · '
        f'<span class="plus">+{c["test_plus"]}</span> '
        f'<span class="minus">−{c["test_minus"]}</span></span>',
    ] + [f'<span class="pill st-{_slug(s)}">{c[s]} {_e(s)}</span>' for s in present]
    legend, filtered = _coverage_note(m)
    return PAGE.substitute(
        title_tag=_e(f"Review map {m['title']}"[:80]),
        title=_e(m["title"]),
        meta="".join(meta),
        tally="".join(tally),
        code_note="without its tests, logic before wiring",
        code=(legend if files else "")
        + ("".join(files) or '<p class="empty">No code changed.</p>'),
        tests_note="problems first",
        filters=f'<div class="filters">{filters}</div>' if present else "",
        tests=tests,
        snapshots=snaps,
        evidence=_evidence(m),
        range=_e(range_),
        test_paths=_e(", ".join(m["test_paths"])),
        coverage_css=COVERAGE_CSS if cov else "",
        coverage_js=COVERAGE_JS if filtered and files else "",
    )


# --- command line ----------------------------------------------------------

def from_pr(repo: str, pr: str) -> tuple[str, str, str, str]:
    """Fetch a PR's base and head; return base ref, head SHA, URL, title."""
    info = github.read("pr", "view", pr, "--json",
                       "url,title,baseRefName,headRefOid", cwd=repo)
    git(repo, "fetch", "-q", "origin", info["baseRefName"],
        f"refs/pull/{pr}/head")
    return (f"origin/{info['baseRefName']}", info["headRefOid"], info["url"],
            f"#{pr} {info['title']}")


def add_line_coverage(code: list[dict], line_coverage: dict) -> None:
    """Give each code file the coverage state of its diff's head lines, and
    count its changed lines: those a report instruments, and of them the
    ones a selected test ran. A file whose states are unknown (no report,
    or none that lists it) gets None for all three."""
    for f in code:
        if f["path"] not in line_coverage:
            continue
        lines = line_coverage[f["path"]]
        if lines is None:
            f.update(line_coverage=None, changed_instrumented=None,
                     changed_tested=None)
            continue
        changed = [lines[str(n)] for n in f["added"] if str(n) in lines]
        f["line_coverage"] = lines
        f["changed_instrumented"] = len(changed)
        f["changed_tested"] = sum(s["state"] == "tested" for s in changed)


def add_evidence(m: dict, a) -> None:
    """Run the opt-in checks and fold their results into the map."""
    import shlex

    import review_evidence as ev
    runner, extra = shlex.split(a.runner), shlex.split(a.cargo_args)

    def log(msg):
        print(msg, file=sys.stderr)

    if a.coverage:
        also = [g.strip() for g in (a.also or "").split(",") if g.strip()]
        selected = ev.select_tests(m, a.repo, also, a.max_tests)
        cov = ev.run_coverage(a.repo, m, selected, runner, extra, log)
        m["coverage"] = {k: v for k, v in cov.items()
                         if k not in ("covers", "line_coverage")}
        add_line_coverage(m["code"], cov["line_coverage"])
        rows = {ev.test_key(t): t for t in m["tests"]}
        for s in selected:
            key = ev.test_key(s)
            hit = cov["covers"].get(key)
            fails = key in cov["failed"]
            if key in rows:
                rows[key]["covers"] = hit or {}
                err = cov["errors"].get(key)
                rows[key]["error"] = err["reason"] if err else None
                rows[key]["fails"] = fails
            elif hit or fails:
                # An unchanged test that fails at the head gets a row even
                # when it runs no changed line: the change broke it.
                m["tests"].append({
                    "status": "runs the change", "path": s["path"],
                    "name": s["name"], "line": s["line"], "doc": s["doc"],
                    "covers": hit or {}, "fails": fails,
                    "reason": s["reason"],
                    "link": file_anchor(m["pr_url"], s["path"], "R", s["line"])})
        m["tests"].sort(key=lambda r: (STATUS_ORDER.index(r["status"]),
                                       r["path"], r["name"]))
    if a.test_first:
        m["test_first"] = ev.test_first(a.repo, m, runner, extra, log)
    if a.mutants:
        m["mutants"] = ev.mutants(a.mutants, m)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--repo", default=".")
    p.add_argument("--pr", help="PR number; sets base, head, link and title")
    p.add_argument("--base", default="origin/main")
    p.add_argument("--head", default="HEAD")
    p.add_argument("--pr-url", help="link files and lines to this PR")
    p.add_argument("--title")
    p.add_argument("--test-paths", help="comma-separated globs of test files")
    p.add_argument("--html", help="write the page here")
    p.add_argument("--md", help="write the Markdown summary here (- for stdout)")
    p.add_argument("--json", help="write the data here (- for stdout)")
    p.add_argument("--comment", help="write the map as a GitHub PR comment "
                                     "here (- for stdout)")
    p.add_argument("--coverage", action="store_true",
                   help="run each selected test alone under cargo-llvm-cov; "
                        "--repo must be checked out at the head")
    p.add_argument("--also", help="comma-separated globs of test files whose "
                                  "tests --coverage also runs")
    p.add_argument("--max-tests", type=int, default=40)
    p.add_argument("--test-first", action="store_true",
                   help="run the tests the PR's leading test-only commits add, "
                        "before the change")
    p.add_argument("--mutants", metavar="DIR",
                   help="read missed.txt from a cargo mutants --in-diff run")
    p.add_argument("--runner", default="",
                   help="prefix for cargo commands, such as 'mise exec --'")
    p.add_argument("--cargo-args", default="",
                   help="extra arguments for the test runs, such as "
                        "--cargo-args='--all-features --locked' (use = "
                        "when it is a single flag)")
    a = p.parse_args(argv)
    base, head, url, title = a.base, a.head, a.pr_url, a.title
    if a.pr:
        try:
            base, head, url, pr_title = from_pr(a.repo, a.pr)
        except (github.ApiError, shared_git.GitError) as e:
            if e.timeout is None:
                raise
            # Name the repo, so the command can be pasted anywhere.
            command = re.sub("^git ", lambda _: f"git -C {a.repo} ", e.command)
            print(f"`{command}` timed out after {e.timeout} s; no map "
                  "was built", file=sys.stderr)
            return 1
        title = title or pr_title
    paths = ([g.strip() for g in a.test_paths.split(",") if g.strip()]
             if a.test_paths else list(DEFAULT_TEST_PATHS))
    m = build_map(a.repo, base, head, paths, url, title)
    if a.coverage or a.test_first or a.mutants:
        add_evidence(m, a)
    outputs = {"html": (a.html, render_html), "md": (a.md, render_md),
               "json": (a.json, lambda d: json.dumps(d, indent=2) + "\n"),
               "comment": (a.comment, render_comment)}
    if not any(target for target, _ in outputs.values()):
        outputs["md"] = ("-", render_md)
    for target, render in outputs.values():
        if not target:
            continue
        text = render(m)
        if target == "-":
            sys.stdout.write(text)
        else:
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
