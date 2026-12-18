import unittest

from context_engine import build_context
from context_router import resolve_context
from topic_memory import TopicMemory


REQUIRED_CONTEXT_KEYS = {
    "thread_id",
    "domain",
    "query",
    "summary",
    "recent",
    "variables",
    "formula",
    "math_request",
    "current_code",
    "visual_cursor",
    "retrieval",
}


class ContextEngineTests(unittest.TestCase):
    def test_build_context_is_read_only_and_bounded(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Circuit A")
        mem.update(
            t1["id"],
            last_question="Explain Ohm's law",
            recent=[
                {"question": "Q1", "answer": "A1"},
                {"question": "Q2", "answer": "A2"},
            ],
            summary={"concept": "Ohm's law"},
            variables={"V": {"value": 12, "unit": "volt"}, "R": {"value": 4, "unit": "ohm"}},
            formula="V = I * R",
            math_request={"operation": "calculate", "target": "I"},
            visual_cursor={"step": 1},
        )
        rev_before = mem.public_snapshot()["revision"]
        decision = resolve_context("Change resistance to 6 ohms.", mem, language="en-IN")
        retrieval = {
            "v": 1,
            "status": "resolved",
            "domain": "circuits",
            "sense": "ohm_law",
            "hits": [
                {
                    "card_id": "circuits.ohm.v1",
                    "domain": "circuits",
                    "sense": "ohm_law",
                    "text": "V = I * R relates voltage, current, and resistance.",
                    "source_id": "reviewed-circuits-01",
                    "source_label": "Circuits glossary",
                    "source_url": "https://example.org/ohm",
                }
            ],
            "choices": [],
            "method": "lexical",
            "corpus_version": "fixture-1",
        }

        ctx = build_context(mem, decision, retrieval=retrieval)
        self.assertTrue(REQUIRED_CONTEXT_KEYS.issubset(ctx.keys()))
        self.assertEqual(ctx["thread_id"], t1["id"])
        self.assertEqual(ctx["domain"], "circuits")
        self.assertEqual(ctx["variables"]["V"]["value"], 12)
        self.assertEqual(ctx["formula"], "V = I * R")
        self.assertEqual(len(ctx["recent"]), 2)
        self.assertEqual(ctx["retrieval"]["status"], "resolved")
        self.assertEqual(len(ctx["sources"]), 1)
        self.assertEqual(mem.public_snapshot()["revision"], rev_before)

        # Mutating returned context must not mutate memory or input retrieval.
        ctx["variables"]["V"]["value"] = 999
        ctx["recent"].append({"question": "X"})
        ctx["retrieval"]["hits"].clear()
        self.assertEqual(mem.get(t1["id"])["variables"]["V"]["value"], 12)
        self.assertEqual(len(retrieval["hits"]), 1)

    def test_new_topic_does_not_leak_previous_thread_state(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Circuit A")
        mem.update(
            t1["id"],
            variables={"V": {"value": 12, "unit": "volt"}},
            formula="V = I * R",
            current_code={"title": "Unused", "lines": ["a = 1"]},
        )
        decision = resolve_context("अब graph में node क्या है?", mem, language="hi-IN")
        self.assertEqual(decision["action"], "new")
        ctx = build_context(mem, decision)
        self.assertIsNone(ctx["thread_id"])
        self.assertEqual(ctx["domain"], "graph")
        self.assertEqual(ctx["variables"], {})
        self.assertIsNone(ctx["formula"])
        self.assertIsNone(ctx["current_code"])
        self.assertEqual(ctx["recent"], [])

    def test_stale_thread_id_never_leaks_active_thread(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Circuit A")
        mem.update(t1["id"], variables={"V": {"value": 12, "unit": "volt"}})
        stale_decision = {
            "action": "switch",
            "thread_id": "t999",
            "domain": "graph",
            "explicit_domain": None,
            "query": "Switch",
            "confidence": 0.9,
            "choices": [],
        }
        ctx = build_context(mem, stale_decision)
        self.assertTrue(ctx["stale"])
        self.assertIsNone(ctx["thread_id"])
        self.assertEqual(ctx["variables"], {})

    def test_malformed_and_missing_retrieval_responses(self):
        mem = TopicMemory()
        decision = resolve_context("Explain Ohm's law", mem, language="en-IN")

        for bad_retrieval in [
            None,
            "invalid",
            123,
            {"status": "unknown_status", "hits": "not-a-list", "choices": 42},
            {
                "status": "resolved",
                "domain": "graphs",
                "hits": [
                    "bad-hit",
                    {
                        "card_id": "c1",
                        "text": "x" * 900,
                        "source_id": "s1",
                        "source_label": "L1",
                        "source_url": "javascript:alert(1)",
                    },
                    {"card_id": "c2", "text": "Second hit", "source_url": "https://safe.example/doc"},
                    {"card_id": "c3", "text": "Third hit must be dropped"},
                ],
                "choices": [{"domain": "graph", "label": "Graph"}, "bad", {}, {"label": "C2"}, {"label": "C3"}, {"label": "C4"}],
                "method": "evil_method",
            },
        ]:
            with self.subTest(bad_retrieval=bad_retrieval):
                ctx = build_context(mem, decision, retrieval=bad_retrieval)
                self.assertIn(ctx["retrieval"]["status"], {"resolved", "clarify", "miss", "unavailable"})
                self.assertLessEqual(len(ctx["retrieval"]["hits"]), 2)
                self.assertLessEqual(len(ctx["retrieval"]["choices"]), 3)
                for hit in ctx["retrieval"]["hits"]:
                    self.assertLessEqual(len(hit["text"]), 480)
                    if hit["source_url"] is not None:
                        self.assertTrue(hit["source_url"].startswith("https://"))

        # Status "resolved" with empty/invalid hits downgrades to "miss".
        ctx_empty_resolved = build_context(mem, decision, retrieval={"status": "resolved", "hits": []})
        self.assertEqual(ctx_empty_resolved["retrieval"]["status"], "miss")

    def test_long_conversation_simulation_bounded_and_deterministic(self):
        def run_sim():
            mem = TopicMemory(max_threads=6)
            history_ids = []
            for turn in range(120):
                if turn % 15 == 0:
                    q = f"Now explain circuit problem {turn} with voltage {10 + turn} volts and resistance 5 ohms."
                elif turn % 15 == 3:
                    q = "Now explain binary search."
                elif turn % 15 == 4:
                    q = "Give me Python code."
                elif turn % 15 == 5:
                    q = "Explain line 2."
                elif turn % 15 == 7:
                    q = "okay"
                elif turn % 15 == 9:
                    q = "again in Hindi"
                elif turn % 15 == 11:
                    q = "previous topic"
                else:
                    q = f"Follow-up question {turn} on current topic"

                dec = resolve_context(q, mem, language="en-IN")
                if dec["action"] == "new":
                    t = mem.create(domain=dec["domain"], label=f"Topic {turn}")
                    mem.update(t["id"], last_question=dec["query"])
                    history_ids.append(t["id"])
                elif dec["action"] in {"switch", "return"} and dec["thread_id"]:
                    mem.select(dec["thread_id"])
                elif dec["action"] == "continue" and dec["thread_id"]:
                    updates = {}
                    if dec.get("code_language"):
                        updates["current_code"] = {
                            "title": "Code",
                            "language": dec["code_language"],
                            "lines": ["def f():", "    return 1", "    pass"],
                            "line": 1,
                        }
                    if dec.get("variables_update"):
                        updates["variables"] = dec["variables_update"]
                    updates["recent"] = [
                        {"question": f"Q{turn - 1}", "answer": f"A{turn - 1}"},
                        {"question": f"Q{turn}", "answer": f"A{turn}"},
                    ]
                    mem.update(dec["thread_id"], **updates)
                ctx = build_context(mem, dec)
                self.assertLessEqual(len(ctx["recent"]), 2)
                self.assertLessEqual(len(mem.public_snapshot()["threads"]), 6)
            return mem.public_snapshot(), history_ids

        snap1, ids1 = run_sim()
        snap2, ids2 = run_sim()
        self.assertEqual(snap1, snap2)
        self.assertEqual(ids1, ids2)


if __name__ == "__main__":
    unittest.main()
