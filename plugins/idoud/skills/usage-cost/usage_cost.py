#!/usr/bin/env python3
"""Count and price Claude Code usage from the local transcripts.

Reads `<root>/**/*.jsonl` (default `~/.claude/projects`) and the sub-agent
`*.meta.json` beside each sub-agent transcript, counts each streamed reply
once, and prices it at API rates. Standard library only.

It prints counts, dollar figures, model names, project directory names and
a coarse sub-agent kind taken from the sub-agent's description. It never
prints message text.
"""
import argparse
import collections
import datetime
import json
import os
import pathlib
import re
import sys

# API list prices in USD per million tokens: (input, output, cache read).
# A 5-minute cache write costs 1.25x the input price, a 1-hour write 2x.
# As of 2026-12-17; source: https://platform.claude.com/docs/en/about-claude/pricing
# (docs.claude.com redirects there). One row per model id, matched exactly, so
# a new id is never priced as its neighbour: it is reported as unpriced until
# its row is added. A dated id (`claude-opus-4-20250514`) and an id with a
# context suffix (`claude-opus-5-5[1m]`) take the row of the id without it.
# Update the date and the rows together.
PRICES_AS_OF = "2026-12-17"
PRICES = {
    "claude-fable-5-2": (8.0, 40.0, 0.2),
    "claude-fable-5-1": (10.0, 50.0, 0.25),
    "claude-fable-5": (10.0, 50.0, 1.0),
    "claude-opus-5-5": (4.0, 20.0, 0.2),
    "claude-opus-5": (5.0, 25.0, 0.5),
    "claude-opus-4-8": (5.0, 25.0, 0.5),
    "claude-opus-4-7": (5.0, 25.0, 0.5),
    "claude-opus-4-6": (5.0, 25.0, 0.5),
    "claude-opus-4-5": (5.0, 25.0, 0.5),
    "claude-opus-4-1": (15.0, 75.0, 1.5),
    "claude-opus-4": (15.0, 75.0, 1.5),
    "claude-sonnet-5-5": (2.0, 10.0, 0.1),
    "claude-sonnet-5": (2.0, 10.0, 0.2),
    "claude-sonnet-4-6": (3.0, 15.0, 0.3),
    "claude-sonnet-4-5": (3.0, 15.0, 0.3),
    "claude-sonnet-4": (3.0, 15.0, 0.3),
    "claude-haiku-5-5": (0.1, 0.5, 0.01),
    "claude-haiku-4-5": (1.0, 5.0, 0.1),
}
# The one length tier on the page: a Haiku 5.5 request whose prompt (input
# plus cache writes plus cache reads) is over 100,000 tokens pays these rows
# instead, for every part of that request. Other models have no tier.
LONG_PROMPT = 100_000
LONG_PRICES = {"claude-haiku-5-5": (0.5, 2.5, 0.05)}
WRITE_5M, WRITE_1H = 1.25, 2.0
PARTS = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")
KINDS = (
    ("review", ("review", "verify finding", "adversar")),
    ("simplify", ("reuse", "simplif", "efficien", "altitude", "cleanup")),
    ("implement", ("implement", "fix", "build", "layer", "write", "add ", "rebase", "split")),
    ("research", ("research", "explore", "find", "investig", "audit", "check", "scan", "survey", "look")),
)
TOP_SESSIONS = 8
NOTE = ("Figures are API-equivalent: every token priced at API list rates. A "
        "subscription plan bills usage differently, so they are not what a plan charges.")


def price_key(model):
    """The PRICES key for a model id, or None: the id itself, else the id without a
    `-YYYYMMDD` date or a `[1m]` suffix."""
    for m in (model, re.sub(r"(-\d{8})?(\[[^\]]*\])?$", "", model)):
        if m in PRICES:
            return m
    return None


def price_of(model):
    key = price_key(model)
    return PRICES[key] if key else None


def kind_of(description):
    d = (description or "").lower()
    for kind, words in KINDS:
        if any(w in d for w in words):
            return kind
    return "other"


def cache_writes(usage):
    """(5-minute, 1-hour) cache write tokens; a reply without the split is all 5-minute."""
    cc = usage.get("cache_creation") or {}
    w5, w1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
    if w5 is None and w1 is None:
        return usage.get("cache_creation_input_tokens") or 0, 0
    return w5 or 0, w1 or 0


def reply_cost(model, usage):
    """Dollars per part for one reply, or None for an unknown model."""
    key = price_key(model)
    if key is None:
        return None
    w5, w1 = cache_writes(usage)
    prices = LONG_PRICES if key in LONG_PRICES and context_of(usage) > LONG_PROMPT else PRICES
    i, o, r = prices[key]
    parts = {
        "input": (usage.get("input_tokens") or 0) * i,
        "output": (usage.get("output_tokens") or 0) * o,
        "cache_write_5m": w5 * i * WRITE_5M,
        "cache_write_1h": w1 * i * WRITE_1H,
        "cache_read": (usage.get("cache_read_input_tokens") or 0) * r,
    }
    return {k: v / 1e6 for k, v in parts.items()}


def context_of(usage):
    return (usage.get("input_tokens") or 0) + sum(cache_writes(usage)) + (usage.get("cache_read_input_tokens") or 0)


def read_meta(path):
    meta = path.with_name(path.name[: -len(".jsonl")] + ".meta.json")
    try:
        return json.loads(meta.read_text())
    except (OSError, ValueError):
        return {}


def replies(path):
    """Yield (message id, request id, day, model, usage, sidechain) per assistant line."""
    try:
        f = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("type") != "assistant":
                continue
            m = d.get("message") or {}
            u = m.get("usage")
            if not isinstance(u, dict):
                continue
            yield (m.get("id"), d.get("requestId"), str(d.get("timestamp") or "")[:10],
                   str(m.get("model") or "?"), u, bool(d.get("isSidechain")))


def blank():
    return {"usd": 0.0, "replies": 0}


def add(table, key, usd):
    table[key]["usd"] += usd
    table[key]["replies"] += 1


def rounded(table):
    return {k: {"usd": round(v["usd"], 6), "replies": v["replies"]} for k, v in table.items()}


def is_subagent(rel):
    return "subagents" in rel[:-1] or rel[-1].startswith("agent-")


def build_report(root, since=None, until=None):
    """A reply can sit in both a main and a sub-agent transcript. It is counted
    once, from the sub-agent transcript (read first, so it wins): a copy in the
    main transcript is dropped. A reply with no message id and no request id
    has nothing to dedupe on and is always counted."""
    root = pathlib.Path(root)
    seen = set()
    parts = dict.fromkeys(PARTS, 0.0)
    total, n = 0.0, 0
    unpriced: collections.Counter[str] = collections.Counter()
    by_day: dict[str, dict]
    by_model: dict[str, dict]
    by_project: dict[str, dict]
    by_role: dict[str, dict]
    by_kind: dict[str, dict]
    by_named: dict[str, dict]
    by_day, by_model, by_project = (collections.defaultdict(blank) for _ in range(3))
    by_role, by_kind, by_named = (collections.defaultdict(blank) for _ in range(3))
    sessions: dict[tuple[str, str], dict] = {}
    found = [(path, path.relative_to(root).parts) for path in root.glob("**/*.jsonl")]
    found = sorted((f for f in found if len(f[1]) >= 2), key=lambda f: (not is_subagent(f[1]), f[1]))
    for path, rel in found:
        project = rel[0]
        sub = is_subagent(rel)
        session = rel[1][: -len(".jsonl")] if len(rel) == 2 else rel[1]
        meta = read_meta(path) if sub else {}
        kind = kind_of(meta.get("description"))
        named = "named" if meta.get("model") and not meta.get("modelNotNamed") else "inherited"
        for mid, rid, day, model, usage, side in replies(path):
            if (since and day < since) or (until and day > until):
                continue
            if mid is not None or rid is not None:
                if (mid, rid) in seen:
                    continue
                seen.add((mid, rid))
            n += 1
            cost = reply_cost(model, usage)
            if cost is None:
                unpriced[model] += 1
                continue
            usd = sum(cost.values())
            total += usd
            for k, v in cost.items():
                parts[k] += v
            role = "subagent" if sub or side else "main"
            add(by_day, day, usd)
            add(by_model, model, usd)
            add(by_project, project, usd)
            add(by_role, role, usd)
            if role == "subagent":
                add(by_kind, kind, usd)
                add(by_named, named, usd)
            s = sessions.setdefault((project, session), {"usd": 0.0, "replies": 0, "ctx": []})
            s["usd"] += usd
            s["replies"] += 1
            if role == "main":
                s["ctx"].append(context_of(usage))
    ranked = sorted(sessions.items(), key=lambda kv: -kv[1]["usd"])
    by_session = [{"project": p, "session": s, "usd": round(v["usd"], 6), "replies": v["replies"],
                   "mean_context": round(sum(v["ctx"]) / len(v["ctx"])) if v["ctx"] else 0,
                   "max_context": max(v["ctx"], default=0)} for (p, s), v in ranked]
    return {
        "prices_as_of": PRICES_AS_OF, "since": since, "until": until,
        "replies": n, "total_usd": round(total, 6),
        "cost_parts": {k: round(v, 6) for k, v in parts.items()},
        "unpriced": dict(unpriced),
        "by_day": rounded(by_day), "by_model": rounded(by_model), "by_project": rounded(by_project),
        "by_role": rounded(by_role), "by_subagent_kind": rounded(by_kind),
        "by_model_named": rounded(by_named),
        "by_session": by_session,
    }


def money(x):
    return f"${x:,.2f}"


def table(title, rows, total, limit=None, out=print, show_replies=True):
    out(f"\n## {title}")
    items = sorted(rows.items(), key=lambda kv: -kv[1]["usd"])
    for k, v in items[:limit]:
        share = v["usd"] / total * 100 if total else 0
        n = f"{v['replies']:6d} replies  " if show_replies else ""
        out(f"{money(v['usd']):>12} {share:5.1f}%  {n}{k}")


def render(rep, out=print):
    total = rep["total_usd"]
    window = " to ".join(x for x in (rep["since"], rep["until"]) if x) or "all days"
    out(f"Usage cost, {window}: {money(total)} over {rep['replies']} replies (prices as of {rep['prices_as_of']})")
    out(NOTE)
    table("cost parts", {k: {"usd": v, "replies": 0} for k, v in rep["cost_parts"].items()}, total, out=out,
          show_replies=False)
    table("day", rep["by_day"], total, out=out)
    table("model", rep["by_model"], total, out=out)
    table("main session against sub-agents", rep["by_role"], total, out=out)
    table("sub-agent kind (from its description)", rep["by_subagent_kind"], total, out=out)
    table("sub-agent spawn named a model?", rep["by_model_named"], total, out=out)
    table("project", rep["by_project"], total, 15, out=out)
    out("\n## costliest sessions (context per main-session turn, tokens)")
    for s in rep["by_session"][:TOP_SESSIONS]:
        out(f"{money(s['usd']):>12}  {s['replies']:5d} replies  mean {s['mean_context'] // 1000}k  "
            f"max {s['max_context'] // 1000}k  {s['project']} {s['session'][:12]}")
    if rep["unpriced"]:
        out("\n## unpriced (no price in the table; counted, not in the total)")
        for m, c in sorted(rep["unpriced"].items(), key=lambda kv: -kv[1]):
            out(f"{c:6d} replies  {m}")


def delta(a, b):
    return f"{'+' if b >= a else '-'}{money(abs(b - a))}"


def window_days(rep):
    """Days the report spans: its --since to --until when both were given, else its first to last day."""
    days = sorted(rep.get("by_day", {}))
    lo, hi = rep.get("since") or (days[0] if days else None), rep.get("until") or (days[-1] if days else None)
    if not lo or not hi:
        return None
    return (datetime.date.fromisoformat(hi) - datetime.date.fromisoformat(lo)).days + 1


def compare(old, new, out=print):
    out(f"\n# Compared with the earlier report (prices as of {old.get('prices_as_of')})")
    if old.get("prices_as_of") != new.get("prices_as_of"):
        out(f"warning: prices differ ({old.get('prices_as_of')} against {new['prices_as_of']}); "
            "part of the change is the price table, not usage")
    a, b = window_days(old), window_days(new)
    if a != b:
        out(f"warning: windows differ ({a} days against {b} days); compare the mean cost per reply and the shares, "
            "not the totals")
    out(f"total: {money(old['total_usd'])} -> {money(new['total_usd'])} ({delta(old['total_usd'], new['total_usd'])}), "
        f"replies {old['replies']} -> {new['replies']}")
    for title, key in (("model", "by_model"), ("main against sub-agents", "by_role"),
                       ("sub-agent kind", "by_subagent_kind"), ("spawn named a model?", "by_model_named")):
        out(f"\n## {title}")
        a, b = old.get(key, {}), new.get(key, {})
        for k in sorted(set(a) | set(b), key=lambda k: -abs(b.get(k, {"usd": 0})["usd"] - a.get(k, {"usd": 0})["usd"])):
            x, y = a.get(k, {"usd": 0})["usd"], b.get(k, {"usd": 0})["usd"]
            out(f"{money(x):>12} -> {money(y):>12}  {delta(x, y):>11}  {k}")
    def mean(r):
        return r["total_usd"] / r["replies"] if r["replies"] else 0

    out(f"\nmean cost per reply: ${mean(old):.4f} -> ${mean(new):.4f}")


def load_report(path):
    try:
        data = json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError) as e:
        sys.exit(f"cannot read {path}: {e}")
    if not isinstance(data, dict) or "total_usd" not in data or "by_model" not in data:
        sys.exit(f"{path} is not a usage-cost --json report")
    return data


def valid_day(s):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise argparse.ArgumentTypeError("use YYYY-MM-DD")
    datetime.date.fromisoformat(s)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"),
                    help="transcripts directory (default ~/.claude/projects)")
    ap.add_argument("--since", type=valid_day, help="first UTC day to count, YYYY-MM-DD")
    ap.add_argument("--until", type=valid_day, help="last UTC day to count, YYYY-MM-DD; days are the UTC date of the reply, not local time")
    ap.add_argument("--json", metavar="FILE", help="write the report as JSON to FILE ('-' for stdout) instead of text")
    ap.add_argument("--compare", metavar="EARLIER.json", help="also compare with an earlier --json report")
    args = ap.parse_args(argv)
    if args.since and args.until and args.since > args.until:
        ap.error("--since is later than --until")
    old = load_report(args.compare) if args.compare else None
    rep = build_report(args.root, args.since, args.until)
    if args.json:
        text = json.dumps(rep, indent=2, sort_keys=True)
        if args.json == "-":
            print(text)
        else:
            pathlib.Path(args.json).write_text(text + "\n")
    else:
        render(rep)
    if old is not None:
        compare(old, rep, out=(lambda t: print(t, file=sys.stderr)) if args.json == "-" else print)
    return 0


if __name__ == "__main__":
    sys.exit(main())
