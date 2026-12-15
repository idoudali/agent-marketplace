---
name: cross-reference-check
description: >-
  Verify a documentation change is internally consistent: every relative
  markdown link resolves to a real file, every new external link is
  alive, every new file is listed in its folder's README or index, and repeated facts (version numbers, model
  IDs, product names) match across the changed files. Use before
  committing documentation that adds, moves, or renames files, or when
  asked to check for broken links or stale references.
---

# Cross-reference check

## Process

1. List the markdown files changed or added in this diff.
2. For every `[text](path)` link in those files where `path` is not `http(s)://` or `#anchor`, resolve it relative to the linking file's directory and confirm the target exists. Report any that don't.
3. For every new file, confirm at least one existing README or index file (in the same folder or a parent) links to it. A new file nobody links to is an orphan.
4. For every `http(s)://` link the diff adds, check it is alive. With [lychee](https://github.com/lycheeverse/lychee) installed: `git diff -U0 origin/main...HEAD -- '*.md' | grep '^+' | grep -oE 'https?://[^ )>"]+' | sort -u | lychee -` (a repo may ship its own script that lists the added links with cleaner URL parsing; pipe its output to `lychee` the same way). Then judge what the tool cannot: a 403 or 429 is often a bot block, not a dead page; a redirect to a home page or login page usually means the target moved.
5. Pick 2-3 facts that repeat across the changed files and are easy to drift — version numbers, model IDs, tool names, file paths quoted from another file — and grep for every occurrence. Report any that disagree.
6. Do not flag intentional differences (for example, an inline code snippet illustrating syntax vs. a real example file that omits an optional field) — only flag places where the text claims two things match and they don't.

## Output

Four short lists: **Broken links** (`file → target`), **Dead external links** (`file → URL`, status), **Orphaned files** (file with no inbound link), **Inconsistent facts** (fact, and the conflicting files). Empty lists are fine — say so, don't pad.

## Tools

Prefer a script over manual reading for step 2 on more than a handful of files:

```bash
python3 - <<'PY'
import re, pathlib
root = pathlib.Path(".")
link_re = re.compile(r'\[[^\]]*\]\(([^)]+)\)')
for f in root.rglob("*.md"):
    for m in link_re.finditer(f.read_text()):
        target = m.group(1).split("#")[0]
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        if not (f.parent / target).resolve().exists():
            print(f"{f}: broken link -> {target}")
PY
```
