import unittest

from context_router import resolve_context
from topic_memory import TopicMemory


class ContextRouterTests(unittest.TestCase):
    def test_task2_full_conversation_routing(self):
        mem = TopicMemory()

        d1 = resolve_context("Explain Ohm's law.", mem, language="en-IN")
        self.assertEqual(d1["action"], "new")
        self.assertEqual(d1["explicit_domain"], "circuits")
        t1 = mem.create(domain=d1["domain"], label="Ohm's law")
        mem.update(t1["id"], last_question=d1["query"], formula="V = I * R")

        d2 = resolve_context("Voltage is 12 volts and resistance is 4 ohms.", mem, language="en-IN")
        self.assertEqual(d2["action"], "continue")
        self.assertEqual(d2["thread_id"], t1["id"])
        self.assertEqual(d2["variables_update"]["V"]["value"], 12)
        self.assertEqual(d2["variables_update"]["R"]["value"], 4)
        mem.update(t1["id"], variables=d2["variables_update"])

        d3 = resolve_context("Now explain binary search.", mem, language="en-IN")
        self.assertEqual(d3["action"], "new")
        self.assertEqual(d3["explicit_domain"], "complexity")
        t2 = mem.create(domain=d3["domain"], label="Binary search")
        mem.update(t2["id"], last_question=d3["query"])

        d4 = resolve_context("Give me Python code.", mem, language="en-IN")
        self.assertEqual(d4["action"], "continue")
        self.assertEqual(d4["thread_id"], t2["id"])
        self.assertEqual(d4["code_language"], "python")
        mem.update(
            t2["id"],
            current_code={
                "title": "Binary search",
                "language": "python",
                "lines": ["def bs(a, x):", "    lo, hi = 0, len(a)-1", "    while lo <= hi:", "        mid = (lo + hi) // 2"],
                "line": 1,
            },
        )

        d5 = resolve_context("Explain line 4.", mem, language="en-IN")
        self.assertEqual(d5["action"], "continue")
        self.assertEqual(d5["thread_id"], t2["id"])
        self.assertEqual(d5["code_line"], 4)

        d6 = resolve_context("Return to Ohm's law.", mem, language="en-IN")
        self.assertEqual(d6["action"], "return")
        self.assertEqual(d6["thread_id"], t1["id"])
        mem.select(t1["id"])
        self.assertEqual(mem.active()["variables"]["V"]["value"], 12)

        d7 = resolve_context("Change resistance to 6 ohms.", mem, language="en-IN")
        self.assertEqual(d7["action"], "continue")
        self.assertEqual(d7["thread_id"], t1["id"])
        self.assertEqual(d7["variables_update"]["R"], {"value": 6, "unit": "ohm"})

        d8 = resolve_context("Return to the Python program.", mem, language="en-IN")
        self.assertEqual(d8["action"], "return")
        self.assertEqual(d8["thread_id"], t2["id"])
        restored = mem.select(t2["id"])
        self.assertEqual(restored["code_version"], 1)
        self.assertEqual(len(restored["current_code"]["lines"]), 4)

    def test_same_subject_different_problem_creates_new_thread(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Ohm's law")
        mem.update(
            t1["id"],
            last_question="Voltage is 12 volts and resistance is 4 ohms",
            variables={"V": {"value": 12, "unit": "volt"}, "R": {"value": 4, "unit": "ohm"}},
        )
        d_new = resolve_context(
            "Now solve another circuit problem: voltage is 24 volts and resistance is 8 ohms.",
            mem,
            language="en-IN",
        )
        self.assertEqual(d_new["action"], "new")
        self.assertEqual(d_new["domain"], "circuits")
        self.assertIsNone(d_new["thread_id"])

        # Switching away to complexity then asking a distinct subtopic (Kirchhoff) creates new, not Ohm's law.
        t2 = mem.create("complexity", "Binary search")
        mem.update(t2["id"], last_question="Explain binary search")
        d_kcl = resolve_context("Now explain Kirchhoff's laws.", mem, language="en-IN")
        self.assertEqual(d_kcl["action"], "new")
        self.assertEqual(d_kcl["explicit_domain"], "circuits")

    def test_multilingual_return_and_followup_phrases(self):
        mem = TopicMemory()
        t1 = mem.create("circuits", "Ohm's law")
        mem.update(t1["id"], last_question="Explain Ohm's law")
        t2 = mem.create("complexity", "Binary search")
        mem.update(
            t2["id"],
            last_question="Explain binary search",
            current_code={"title": "BS", "language": "python", "lines": ["x = 1", "y = 2", "z = 3", "w = 4"]},
        )
        mem.select(t1["id"])  # active=t1, previous=t2

        for phrase in (
            "previous topic",
            "go back to the previous question",
            "पहले वाला समझाओ",
            "पिछले सवाल पर वापस जाओ",
            "मागचा प्रश्न पुन्हा सांग",
            "आधीच्या विषयावर परत जा",
            "pehle wala question",
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="hi-IN")
                self.assertEqual(dec["action"], "return")
                self.assertEqual(dec["thread_id"], t2["id"])

        for phrase in ("back to binary search", "Back to binary search, explain line 4 in Hindi"):
            dec = resolve_context(phrase, mem, language="hi-IN")
            self.assertEqual(dec["action"], "return")
            self.assertEqual(dec["thread_id"], t2["id"])

        dec_line_hi = resolve_context("Back to binary search, explain line 4 in Hindi", mem, language="en-IN")
        self.assertEqual(dec_line_hi["code_line"], 4)
        self.assertEqual(dec_line_hi["target_language"], "hi-IN")

        mem.select(t2["id"])  # active=t2, previous=t1
        dec_circ = resolve_context("return to the circuit", mem, language="en-IN")
        self.assertEqual(dec_circ["action"], "return")
        self.assertEqual(dec_circ["thread_id"], t1["id"])

        for phrase in ("same example", "iska answer", "tyacha example"):
            dec_f = resolve_context(phrase, mem, language="mr-IN")
            self.assertEqual(dec_f["action"], "continue")
            self.assertEqual(dec_f["thread_id"], t2["id"])

    def test_language_only_switches_and_acknowledgements(self):
        mem = TopicMemory()
        t1 = mem.create("graph", "Graph theory")
        mem.update(t1["id"], last_question="What is a vertex?")

        for phrase, expected_lang in [
            ("again in Hindi", "hi-IN"),
            ("मराठीत समजावून सांगा", "mr-IN"),
            ("in English", "en-IN"),
            ("Hindi mein bataiye", "hi-IN"),
        ]:
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="en-IN")
                self.assertEqual(dec["action"], "language")
                self.assertEqual(dec["thread_id"], t1["id"])
                self.assertEqual(dec["target_language"], expected_lang)
                self.assertEqual(dec["query"], "What is a vertex?")

        for ack in ("okay", "theek", "ठीक", "ठीक है", "yes", "हो", "thanks", "hmm"):
            with self.subTest(ack=ack):
                dec = resolve_context(ack, mem, language="hi-IN")
                self.assertEqual(dec["action"], "acknowledge")
                self.assertEqual(dec["thread_id"], t1["id"])
                self.assertEqual(dec["query"], "")

        # Ensure resolve_context was strictly read-only.
        self.assertEqual(mem.active()["last_question"], "What is a vertex?")

    def test_stem_disambiguation_cold_contextual_and_override(self):
        cold = TopicMemory()
        ambiguous_prompts = [
            ("What is a node?", {"circuits", "graph"}),
            ("Explain power.", {"circuits", "algebra"}),
            ("Explain bias.", {"circuits", "probability", "ml"}),
            ("What is gradient?", {"calculus", "ml"}),
            ("What is frequency?", {"signals", "probability"}),
            ("Explain sample.", {"signals", "probability"}),
            ("What is weight?", {"ml", "graph"}),
            ("What is a root?", {"algebra", "graph"}),
            ("Explain field.", {"circuits", "algebra"}),
            ("What is a function?", {"algebra", "complexity"}),
            ("Explain graph.", {"graph", "calculus"}),
        ]
        for prompt, expected_domains in ambiguous_prompts:
            with self.subTest(prompt=prompt):
                dec = resolve_context(prompt, cold, language="en-IN")
                self.assertEqual(dec["action"], "clarify")
                self.assertEqual({c["domain"] for c in dec["choices"]}, expected_domains)

        # Current and resistance resolve to circuits when asked as electrical STEM concepts,
        # but "current step/mid/line" inside complexity must NOT jump to circuits.
        self.assertEqual(resolve_context("What is current?", cold, language="en-IN")["domain"], "circuits")
        self.assertEqual(resolve_context("Explain resistance.", cold, language="en-IN")["domain"], "circuits")

        comp = TopicMemory()
        tc = comp.create("complexity", "Binary search")
        comp.update(tc["id"], last_question="Binary search")
        d_curr_idx = resolve_context("What is the current mid index?", comp, language="en-IN")
        self.assertEqual(d_curr_idx["action"], "continue")
        self.assertEqual(d_curr_idx["domain"], "complexity")

        # Ambiguous term "bias" inside unrelated domain ("complexity") still clarifies.
        d_bias_in_comp = resolve_context("Explain bias.", comp, language="en-IN")
        self.assertEqual(d_bias_in_comp["action"], "clarify")

        # Matching active domain disambiguates "node" to circuits.
        circ = TopicMemory()
        t_circ = circ.create("circuits", "Circuit A")
        d_node_circ = resolve_context("What is a node?", circ, language="en-IN")
        self.assertEqual(d_node_circ["action"], "continue")
        self.assertEqual(d_node_circ["thread_id"], t_circ["id"])
        self.assertEqual(d_node_circ["domain"], "circuits")

        # Explicit domain override beats active circuits context ("अब graph में node क्या है?").
        d_override = resolve_context("अब graph में node क्या है?", circ, language="hi-IN")
        self.assertEqual(d_override["action"], "new")
        self.assertEqual(d_override["explicit_domain"], "graph")
        self.assertEqual(d_override["domain"], "graph")

    def test_pending_clarification_resolution_and_unicode_identifiers(self):
        mem = TopicMemory()
        t_pend = mem.create(domain=None, label="Clarify node")
        clarify_dec = resolve_context("What is a node?", mem, language="en-IN")
        self.assertEqual(clarify_dec["action"], "clarify")
        mem.update(t_pend["id"], pending_clarification={"query": "What is a node?", "choices": clarify_dec["choices"]})

        resolved = resolve_context("graph", mem, language="en-IN")
        self.assertEqual(resolved["action"], "continue")
        self.assertEqual(resolved["thread_id"], t_pend["id"])
        self.assertEqual(resolved["explicit_domain"], "graph")
        self.assertEqual(resolved["query"], "What is a node?")

        # Preserves programming identifiers and NFKC symbols without corrupting them.
        dec_id = resolve_context("Explain binary_search(arr, target) with a[mid] and −1", mem, language="en-IN")
        self.assertIn("binary_search(arr, target)", dec_id["query"])
        self.assertIn("a[mid]", dec_id["query"])

    def test_reset_and_missing_optional_inputs(self):
        mem = TopicMemory()
        mem.create("circuits", "C1")
        self.assertEqual(resolve_context("session reset karo", mem, language="hi-IN")["action"], "reset")
        self.assertEqual(resolve_context("", mem, language="en-IN")["action"], "clarify")
        self.assertEqual(resolve_context("   ", None, language="en-IN")["action"], "clarify")
        self.assertEqual(resolve_context("Explain Ohm's law", None, language="en-IN")["domain"], "circuits")


if __name__ == "__main__":
    unittest.main()
