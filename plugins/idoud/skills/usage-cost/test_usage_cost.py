"""Tests for usage_cost.py on synthetic transcripts: one count per streamed
reply, cache write TTLs, sub-agents with and without a named model, an
unknown model, --since, the --json round trip, compare mode and privacy."""
import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import usage_cost as uc  # noqa: E402

SECRET = "the quick brown fox 4f9a"
M = 1_000_000


def reply(mid, model="claude-opus-5-5", day="2026-12-01", inp=0, out=0,
          cw5=0, cw1=0, cr=0, side=False, req="", ts=None):
    return {
        "type": "assistant", "timestamp": ts or f"{day}T10:00:00.000Z",
        "requestId": f"req_{mid}" if req == "" else req, "isSidechain": side,
        "message": {
            "id": mid, "model": model,
            "content": [{"type": "text", "text": SECRET}],
            "usage": {"input_tokens": inp, "output_tokens": out,
                      "cache_read_input_tokens": cr,
                      "cache_creation_input_tokens": cw5 + cw1,
                      "cache_creation": {"ephemeral_5m_input_tokens": cw5,
                                         "ephemeral_1h_input_tokens": cw1}},
        },
    }


class Home:
    """A throwaway projects directory."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)

    def close(self):
        self._tmp.cleanup()

    def main(self, rows, project="-proj-a", session="s1"):
        p = self.root / project / f"{session}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    def sub(self, rows, meta, project="-proj-a", session="s1", agent="agent-1"):
        d = self.root / project / session / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{agent}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        if meta is not None:
            (d / f"{agent}.meta.json").write_text(json.dumps(meta))

    def report(self, **kw):
        return uc.build_report(self.root, **kw)


# Rates from https://platform.claude.com/docs/en/about-claude/pricing, read
# 2026-12-17: model id -> (input, output, cache read) per million tokens.
PAGE = {
    "claude-fable-5-2": (8, 40, 0.2), "claude-fable-5-1": (10, 50, 0.25), "claude-fable-5": (10, 50, 1),
    "claude-opus-5-5": (4, 20, 0.2), "claude-opus-5": (5, 25, 0.5),
    "claude-opus-4-8": (5, 25, 0.5), "claude-opus-4-7": (5, 25, 0.5), "claude-opus-4-6": (5, 25, 0.5),
    "claude-opus-4-5": (5, 25, 0.5), "claude-opus-4-1": (15, 75, 1.5), "claude-opus-4": (15, 75, 1.5),
    "claude-sonnet-5-5": (2, 10, 0.1), "claude-sonnet-5": (2, 10, 0.2), "claude-sonnet-4-6": (3, 15, 0.3),
    "claude-sonnet-4-5": (3, 15, 0.3), "claude-sonnet-4": (3, 15, 0.3),
    "claude-haiku-5-5": (0.1, 0.5, 0.01), "claude-haiku-4-5": (1, 5, 0.1),
}
HAIKU_LONG = (0.5, 2.5, 0.05)


def one_m(**kw):
    u = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
         "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 0}}
    u.update(kw)
    return u


class PriceTableTest(unittest.TestCase):
    def test_every_row_matches_the_pricing_page(self):
        """Each model id is priced at its own row: input, output, 5m and 1h writes, reads.
        10,000 tokens of each, so the prompt stays under Haiku 5.5's 100,000 tier."""
        n, f = 10_000, 10_000 / M
        for model, (i, o, r) in PAGE.items():
            with self.subTest(model=model):
                c = uc.reply_cost(model, one_m(input_tokens=n, output_tokens=n, cache_read_input_tokens=n))
                self.assertAlmostEqual(c["input"], i * f)
                self.assertAlmostEqual(c["output"], o * f)
                self.assertAlmostEqual(c["cache_read"], r * f)
                c = uc.reply_cost(model, one_m(cache_creation={"ephemeral_5m_input_tokens": n,
                                                               "ephemeral_1h_input_tokens": n}))
                self.assertAlmostEqual(c["cache_write_5m"], i * 1.25 * f)
                self.assertAlmostEqual(c["cache_write_1h"], i * 2 * f)

    def test_table_has_no_row_the_page_lacks(self):
        self.assertEqual(set(uc.PRICES), set(PAGE))

    def test_a_longer_id_is_not_priced_as_its_prefix(self):
        """fable-5-1 is not fable-5; opus-4-1 and opus-4 are not the $5 Opus 4.5 to 4.8."""
        self.assertEqual(uc.price_of("claude-fable-5-1")[2], 0.25)
        self.assertEqual(uc.price_of("claude-opus-4-1")[:2], (15, 75))
        self.assertEqual(uc.price_of("claude-sonnet-5-5")[2], 0.1)
        self.assertEqual(uc.price_of("claude-opus-5-5")[0], 4)

    def test_dated_variant_takes_its_base_row(self):
        for dated, base in (("claude-opus-4-20250514", "claude-opus-4"),
                            ("claude-opus-4-1-20250805", "claude-opus-4-1"),
                            ("claude-sonnet-4-5-20250929", "claude-sonnet-4-5"),
                            ("claude-haiku-4-5-20251001", "claude-haiku-4-5"),
                            ("claude-opus-5-5[1m]", "claude-opus-5-5")):
            with self.subTest(dated=dated):
                self.assertEqual(uc.price_of(dated), uc.price_of(base))
                self.assertIsNotNone(uc.price_of(dated))

    def test_an_id_with_no_row_is_unpriced_not_a_neighbour(self):
        for m in ("claude-opus-5-6", "claude-fable-5-3", "claude-opus", "<synthetic>", "gpt-x"):
            with self.subTest(m=m):
                self.assertIsNone(uc.price_of(m))

    def test_haiku_5_5_over_100k_prompt_pays_the_long_rates(self):
        """The prompt is input plus cache writes plus cache reads; over 100,000 is the 5x tier."""
        i, o, r = HAIKU_LONG
        short = one_m(input_tokens=100_000, output_tokens=M, cache_read_input_tokens=0)
        self.assertAlmostEqual(uc.reply_cost("claude-haiku-5-5", short)["output"], 0.5)
        long_ = one_m(input_tokens=1, output_tokens=M, cache_read_input_tokens=100_000,
                      cache_creation={"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 0})
        c = uc.reply_cost("claude-haiku-5-5", long_)
        self.assertAlmostEqual(c["output"], o)
        self.assertAlmostEqual(c["cache_read"], 100_000 * r / M)
        w = one_m(cache_read_input_tokens=1, cache_creation={"ephemeral_5m_input_tokens": 100_000,
                                                              "ephemeral_1h_input_tokens": 1})
        self.assertAlmostEqual(uc.reply_cost("claude-haiku-5-5", w)["cache_write_5m"], 100_000 * i * 1.25 / M)

    def test_other_models_have_no_length_tier(self):
        big = one_m(output_tokens=M, cache_read_input_tokens=900_000)
        self.assertAlmostEqual(uc.reply_cost("claude-opus-5-5", big)["output"], 20)


class CountTest(unittest.TestCase):
    def setUp(self):
        self.h = Home()
        self.addCleanup(self.h.close)

    def test_streamed_reply_counts_once(self):
        """A reply streamed as several lines with one message id and request id is one reply."""
        r = reply("m1", out=100)
        self.h.main([r, r, reply("m1", out=100)])
        rep = self.h.report()
        self.assertEqual(rep["replies"], 1)
        self.assertAlmostEqual(rep["total_usd"], 100 * 20 / M)

    def test_same_id_new_request_is_a_new_reply(self):
        """The key is message id and request id, as in the hand count."""
        self.h.main([reply("m1", out=1, req="a"), reply("m1", out=1, req="b")])
        self.assertEqual(self.h.report()["replies"], 2)

    def test_cache_write_ttls_priced_apart(self):
        """5-minute writes cost 1.25x input, 1-hour writes 2x, reads the cache-read rate."""
        self.h.main([reply("m1", inp=M, cw5=M, cw1=M, cr=M)])
        rep = self.h.report()
        parts = rep["cost_parts"]
        self.assertAlmostEqual(parts["input"], 4.0)
        self.assertAlmostEqual(parts["cache_write_5m"], 5.0)
        self.assertAlmostEqual(parts["cache_write_1h"], 8.0)
        self.assertAlmostEqual(parts["cache_read"], 0.2)
        self.assertAlmostEqual(rep["total_usd"], 17.2)

    def test_old_usage_without_ttl_split_is_a_5m_write(self):
        row = reply("m1")
        row["message"]["usage"] = {"input_tokens": 0, "output_tokens": 0,
                                   "cache_creation_input_tokens": M}
        self.h.main([row])
        self.assertAlmostEqual(self.h.report()["cost_parts"]["cache_write_5m"], 5.0)

    def test_unknown_model_is_reported_unpriced(self):
        """It is counted, listed by name, and adds nothing to the total."""
        self.h.main([reply("m1", model="claude-zzz-9", out=M), reply("m2", out=M)])
        rep = self.h.report()
        self.assertEqual(rep["replies"], 2)
        self.assertEqual(rep["unpriced"], {"claude-zzz-9": 1})
        self.assertAlmostEqual(rep["total_usd"], 20.0)

    def test_since_and_until_filter_by_reply_day(self):
        self.h.main([reply("m1", day="2026-11-30", out=M), reply("m2", day="2026-12-02", out=M),
                     reply("m3", day="2026-12-05", out=M)])
        self.assertEqual(self.h.report(since="2026-12-01")["replies"], 2)
        self.assertEqual(self.h.report(since="2026-12-01", until="2026-12-03")["replies"], 1)
        self.assertEqual(sorted(self.h.report()["by_day"]),
                         ["2026-11-30", "2026-12-02", "2026-12-05"])


class DuplicateTest(unittest.TestCase):
    def setUp(self):
        self.h = Home()
        self.addCleanup(self.h.close)

    def test_reply_in_main_and_subagent_file_counts_once_as_subagent(self):
        """The sub-agent transcript is the source of truth: a copy in the main
        transcript is dropped, whatever the file order or the copy's isSidechain."""
        for session in ("a", "z"):
            h = Home()
            self.addCleanup(h.close)
            h.main([reply("m1", out=M, side=False), reply("m2", out=M)], session=session)
            h.sub([reply("m1", out=M, side=True)], {"description": "Review", "model": "sonnet"},
                  session=session)
            rep = h.report()
            self.assertEqual(rep["replies"], 2)
            self.assertEqual(rep["by_role"]["subagent"]["replies"], 1)
            self.assertEqual(rep["by_role"]["main"]["replies"], 1)
            self.assertEqual(rep["by_subagent_kind"]["review"]["replies"], 1)

    def test_replies_without_any_id_are_each_counted(self):
        """No message id and no request id: nothing to dedupe on, so no collapsing."""
        rows = [reply("x", out=M) for _ in range(3)]
        for r in rows:
            r["message"].pop("id")
            r.pop("requestId")
        self.h.main(rows)
        self.assertEqual(self.h.report()["replies"], 3)

    def test_day_is_the_utc_day_of_the_reply(self):
        """A reply one second before UTC midnight is the earlier day, one at midnight the next."""
        self.h.main([reply("m1", out=M, ts="2026-12-01T23:59:59.999Z"),
                     reply("m2", out=M, ts="2026-12-02T00:00:00.000Z")])
        self.assertEqual(sorted(self.h.report()["by_day"]), ["2026-12-01", "2026-12-02"])
        self.assertEqual(self.h.report(since="2026-12-02")["replies"], 1)
        self.assertEqual(self.h.report(until="2026-12-01")["replies"], 1)

    def test_help_says_utc(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit):
            uc.main(["--help"])
        self.assertIn("UTC", buf.getvalue())


class SubagentTest(unittest.TestCase):
    def setUp(self):
        self.h = Home()
        self.addCleanup(self.h.close)

    def test_main_versus_subagent(self):
        self.h.main([reply("m1", out=M)])
        self.h.sub([reply("s1", out=M, side=True)], {"description": "Review the diff", "model": "sonnet"})
        rep = self.h.report()
        self.assertEqual(rep["by_role"]["main"]["replies"], 1)
        self.assertEqual(rep["by_role"]["subagent"]["replies"], 1)
        self.assertEqual(rep["by_session"][0]["session"], "s1")

    def test_named_and_unnamed_model(self):
        """A meta with a model and no modelNotNamed was named; modelNotNamed or no model was inherited."""
        self.h.sub([reply("s1", out=M, side=True)],
                   {"description": "Reuse pass", "model": "sonnet"}, agent="agent-1")
        self.h.sub([reply("s2", out=M, side=True)],
                   {"description": "Reuse pass", "model": "claude-opus-5-5", "modelNotNamed": True}, agent="agent-2")
        self.h.sub([reply("s3", out=M, side=True)],
                   {"description": "Reuse pass"}, agent="agent-3")
        self.h.sub([reply("s4", out=M, side=True)], None, agent="agent-4")
        named = self.h.report()["by_model_named"]
        self.assertEqual(named["named"]["replies"], 1)
        self.assertEqual(named["inherited"]["replies"], 3)

    def test_kind_from_description(self):
        self.assertEqual(uc.kind_of("Simplify: reuse angle"), "simplify")
        self.assertEqual(uc.kind_of("Review PR 12"), "review")
        self.assertEqual(uc.kind_of("Implement the parser"), "implement")
        self.assertEqual(uc.kind_of("Explore the repo"), "research")
        self.assertEqual(uc.kind_of("zzz"), "other")
        self.h.sub([reply("s1", out=M, side=True)], {"description": "Simplify: reuse"})
        self.assertIn("simplify", self.h.report()["by_subagent_kind"])


class ContextTest(unittest.TestCase):
    def test_mean_and_max_context_of_costliest_sessions(self):
        h = Home()
        self.addCleanup(h.close)
        h.main([reply("m1", inp=10, cw5=90, cr=0, out=1), reply("m2", inp=10, cw5=0, cr=290, out=1)])
        top = h.report()["top_sessions"][0]
        self.assertEqual(top["mean_context"], 200)
        self.assertEqual(top["max_context"], 300)


class OutputTest(unittest.TestCase):
    def setUp(self):
        self.h = Home()
        self.addCleanup(self.h.close)
        self.h.main([reply("m1", out=M, inp=5)], project="-proj-priv")
        self.h.sub([reply("s1", out=M, side=True)], {"description": "Review the diff", "model": "opus"},
                   project="-proj-priv")

    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = uc.main(["--root", str(self.h.root), *args])
        return code, buf.getvalue()

    def test_text_never_prints_message_text_and_states_api_equivalence(self):
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertNotIn(SECRET, out)
        self.assertIn("-proj-priv", out)
        self.assertIn("API-equivalent", out)
        self.assertIn("subscription", out)

    def test_json_round_trip(self):
        code, out = self.run_cli("--json", "-")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertNotIn(SECRET, out)
        self.assertEqual(data, json.loads(json.dumps(data)))
        self.assertAlmostEqual(data["total_usd"], self.h.report()["total_usd"])
        self.assertIn("prices_as_of", data)

    def test_compare_reports_the_change(self):
        path = self.h.root / "earlier.json"
        _, out = self.run_cli("--json", "-")
        path.write_text(out)
        self.h.main([reply("m9", out=M)], project="-proj-priv", session="s9")
        code, out = self.run_cli("--compare", str(path))
        self.assertEqual(code, 0)
        self.assertIn("Compared with", out)
        self.assertIn("+$20.00", out)
        self.assertNotIn(SECRET, out)

    def earlier(self, **changes):
        _, out = self.run_cli("--json", "-", "--since", "2026-12-01", "--until", "2026-12-03")
        data = json.loads(out)
        data.update(changes)
        path = self.h.root / "earlier.json"
        path.write_text(json.dumps(data))
        return path

    def test_compare_warns_on_a_different_price_date(self):
        path = self.earlier(prices_as_of="2026-01-01")
        _, out = self.run_cli("--compare", str(path), "--since", "2026-12-01", "--until", "2026-12-03")
        self.assertIn("warning: prices differ", out)

    def test_compare_warns_on_a_different_window_length(self):
        path = self.earlier()
        _, out = self.run_cli("--compare", str(path), "--since", "2026-12-01", "--until", "2026-12-10")
        self.assertIn("warning: windows differ", out)

    def test_compare_of_like_windows_has_no_warning(self):
        path = self.earlier()
        _, out = self.run_cli("--compare", str(path), "--since", "2026-12-01", "--until", "2026-12-03")
        self.assertNotIn("warning", out)

    def test_since_after_until_is_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli("--since", "2026-12-05", "--until", "2026-12-01")

    def test_compare_rejects_a_non_report(self):
        bad = self.h.root / "bad.json"
        bad.write_text("[1]")
        with self.assertRaises(SystemExit):
            self.run_cli("--compare", str(bad))


if __name__ == "__main__":
    unittest.main()
