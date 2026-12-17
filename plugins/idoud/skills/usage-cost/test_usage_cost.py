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
          cw5=0, cw1=0, cr=0, side=False, req=None):
    return {
        "type": "assistant", "timestamp": f"{day}T10:00:00.000Z",
        "requestId": req or f"req_{mid}", "isSidechain": side,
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

    def test_compare_rejects_a_non_report(self):
        bad = self.h.root / "bad.json"
        bad.write_text("[1]")
        with self.assertRaises(SystemExit):
            self.run_cli("--compare", str(bad))


if __name__ == "__main__":
    unittest.main()
