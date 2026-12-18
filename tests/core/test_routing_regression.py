import unittest

from context_router import resolve_context
from topic_memory import TopicMemory


class MultilingualRoutingRegressionTests(unittest.TestCase):
    def _two_topic_memory(self):
        mem = TopicMemory(max_threads=6)
        t1 = mem.create("circuits", "Ohm's law")
        mem.update(t1["id"], last_question="Explain Ohm's law.")
        t2 = mem.create("complexity", "Binary search")
        mem.update(
            t2["id"],
            last_question="Explain binary search.",
            code_language="python",
            current_code={
                "title": "Binary Search (python)",
                "language": "python",
                "lines": ["def bs(a, x):", "    return -1"],
                "line": 1,
            },
        )
        mem.select(t1["id"])  # t1 active, t2 previous
        return mem, t1, t2

    def test_conversational_prior_vs_bayesian_prior(self):
        mem, t1, t2 = self._two_topic_memory()
        mem.select(t2["id"])  # active=t2, previous=t1

        dec_nav = resolve_context("Go back to the prior question we had.", mem, language="en-IN")
        self.assertEqual(dec_nav["action"], "return")
        self.assertEqual(dec_nav["thread_id"], t1["id"])

        dec_math = resolve_context(
            "In Bayesian statistics, how does the prior probability combine with likelihood?",
            mem,
            language="en-IN",
        )
        self.assertEqual(dec_math["action"], "new")
        self.assertEqual(dec_math["explicit_domain"], "probability")

    def test_named_and_relative_multilingual_returns_and_precedence(self):
        mem, t1, t2 = self._two_topic_memory()
        mem.select(t2["id"])  # active=binary search, previous=Ohm's law

        for phrase in (
            "Take me back to the Ohm's law discussion.",
            "ओम के नियम वाले सवाल पर वापस चलो।",
            "पहले जो प्रश्न चल रहा था वही फिर से खोलो।",
            "पूर्वीचा जो विषय होता त्यावर पुन्हा जा.",
            "pehle wale sawal pe wapas chalte hain.",
            "adhichya topic var parat chalu ya.",
            "ohm's law chya prashnavar parat ja.",
            "Earlier वाला question फिर से खोल दो।",
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="hi-IN")
                self.assertEqual(dec["action"], "return", dec)
                self.assertEqual(dec["thread_id"], t1["id"], dec)
                self.assertEqual(dec["domain"], "circuits", dec)

        mem.select(t1["id"])  # active=Ohm's law, previous=binary search
        dec_bs = resolve_context("आता बायनरी सर्च विषयावर परत जाऊया.", mem, language="mr-IN")
        self.assertEqual(dec_bs["action"], "return")
        self.assertEqual(dec_bs["thread_id"], t2["id"])
        self.assertEqual(dec_bs["domain"], "complexity")

    def test_specific_algorithm_precedence_and_devanagari_cues(self):
        mem, _, _ = self._two_topic_memory()

        dec_graph = resolve_context("ata Dijkstra ani BFS algorithm shikav.", mem, language="mr-IN")
        self.assertEqual(dec_graph["action"], "new")
        self.assertEqual(dec_graph["explicit_domain"], "graph")

        dec_alg = resolve_context("अब एक नया टॉपिक लीनियर अलजेब्रा और मैट्रिक्स रैंक पढ़ाओ।", mem, language="hi-IN")
        self.assertEqual(dec_alg["action"], "new")
        self.assertEqual(dec_alg["explicit_domain"], "algebra")

    def test_same_domain_new_problem_and_viva_resume(self):
        mem, t1, t2 = self._two_topic_memory()
        mem.update(t1["id"], learning_ref={"kind": "viva", "topic": "Ohm's law", "status": "pending"})

        for phrase in (
            "सर्किटचे एक वेगळे उदाहरण घ्या.",
            "ab ek aur naya circuit sawal do.",
            "ek navin circuit problem ghe.",
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="mr-IN")
                self.assertEqual(dec["action"], "new", dec)
                self.assertEqual(dec["domain"], "circuits", dec)

        dec_start = resolve_context(
            "Let us start a second circuit problem with 18 volts and 3 ohms.",
            mem,
            language="en-IN",
        )
        self.assertEqual(dec_start["action"], "new")
        self.assertEqual(dec_start["domain"], "circuits")
        self.assertEqual(dec_start["variables_update"], {
            "V": {"value": 18, "unit": "volt"},
            "R": {"value": 3, "unit": "ohm"},
        })

        mem.select(t2["id"])
        dec_viva = resolve_context("Return to the viva question.", mem, language="en-IN")
        self.assertEqual(dec_viva["action"], "return")
        self.assertEqual(dec_viva["thread_id"], t1["id"])

    def test_multilingual_numerical_extraction_and_algebra_safety(self):
        mem, t1, _ = self._two_topic_memory()

        cases = (
            ("voltage ko 15.5 volt kar do.", {"V": {"value": 15.5, "unit": "volt"}}),
            ("resistance ko 16 ohm bana do.", {"R": {"value": 16, "unit": "ohm"}}),
            ("Voltage आता 50 V ठेवा.", {"V": {"value": 50, "unit": "volt"}}),
            ("प्रतिरोध ६ ओम करा.", {"R": {"value": 6, "unit": "ohm"}}),
            ("resistor madhe -12 volt ghetle tar kay hoil?", {"V": {"value": -12, "unit": "volt"}}),
            ("Use 24 volt ka voltage and 8 ohm resistance.", {
                "V": {"value": 24, "unit": "volt"},
                "R": {"value": 8, "unit": "ohm"},
            }),
        )
        for phrase, expected_vars in cases:
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="hi-IN")
                self.assertEqual(dec["action"], "continue", dec)
                self.assertEqual(dec["thread_id"], t1["id"], dec)
                self.assertEqual(dec.get("variables_update"), expected_vars, dec)

        # Ensure algebraic terms like 5a or 2x do not falsely trigger current updates.
        dec_alg = resolve_context("Solve 5a + 3 = 18 in algebra.", mem, language="en-IN")
        self.assertIsNone(dec_alg.get("variables_update"))

    def test_stem_ambiguity_and_incomplete_utterances(self):
        cold = TopicMemory()

        dec_power = resolve_context("पावर क्या होता है?", cold, language="hi-IN")
        self.assertEqual(dec_power["action"], "clarify")
        self.assertEqual({c["domain"] for c in dec_power["choices"]}, {"circuits", "algebra"})

        dec_ani = resolve_context("ani...", cold, language="mr-IN")
        self.assertEqual(dec_ani["action"], "clarify")

        mem, t1, _ = self._two_topic_memory()
        dec_hmm = resolve_context("Hmm, tell me about...", mem, language="en-IN")
        self.assertEqual(dec_hmm["action"], "clarify")
        self.assertEqual(dec_hmm["thread_id"], t1["id"])

    def test_programming_languages_and_spoken_language_switching(self):
        mem, t1, t2 = self._two_topic_memory()
        mem.select(t2["id"])

        for phrase, expected_code_lang in (
            ("Show the C++ implementation instead.", "c++"),
            ("In C++ त्याचा code दाखव.", "c++"),
            ("Convert it to C# code.", "c#"),
            ("Write the program in Java.", "java"),
            ("Give JavaScript implementation.", "javascript"),
            ("Write it in C.", "c"),
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="mr-IN")
                self.assertEqual(dec["action"], "continue", dec)
                self.assertEqual(dec.get("code_language"), expected_code_lang, dec)
                self.assertIsNone(dec.get("target_language"))

        # Electrical coulomb unit must not trigger C language code request.
        mem.select(t1["id"])
        dec_coulomb = resolve_context("What is 5 coulombs of charge?", mem, language="en-IN")
        self.assertIsNone(dec_coulomb.get("code_language"))

        for phrase, expected_lang, expected_one_turn in (
            ("आणखी एकदा मराठीत सांगा.", "mr-IN", True),
            ("ek baar aur hindi mein samjhao.", "hi-IN", True),
            ("English मध्ये repeat करा please.", "en-IN", True),
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="en-IN")
                self.assertEqual(dec["action"], "language", dec)
                self.assertEqual(dec["target_language"], expected_lang, dec)
                self.assertEqual(dec["one_turn_language"], expected_one_turn, dec)
                self.assertEqual(dec["query"], "Explain Ohm's law.")

        dec_emb = resolve_context("marathit binary search sanga.", mem, language="en-IN")
        self.assertEqual(dec_emb["target_language"], "mr-IN")
        self.assertEqual(dec_emb["explicit_domain"], "complexity")

    def test_acknowledgements_and_reset_negations(self):
        mem, _, _ = self._two_topic_memory()

        for phrase in (
            "हाँ जी बिल्कुल ठीक है।",
            "हो छान समजलं धन्यवाद.",
            "haan bhai theek hai samajh gaya.",
            "ho chan kalala mala.",
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="hi-IN")
                self.assertEqual(dec["action"], "acknowledge", dec)
                self.assertEqual(dec["query"], "")

        # Real questions starting with acknowledgement words must never be swallowed.
        for phrase, expected_domain in (
            ("okay now explain Kirchhoff's law", "circuits"),
            ("haan ab Dijkstra in graph समझाओ", "graph"),
            ("ho explain gradient descent", "ml"),
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="hi-IN")
                self.assertNotEqual(dec["action"], "acknowledge", dec)
                self.assertEqual(dec["domain"], expected_domain, dec)

        self.assertEqual(resolve_context("Clear session and start over.", mem, language="en-IN")["action"], "reset")

        # Negated reset commands must never reset the session.
        for phrase in (
            "do not reset",
            "don't reset the session",
            "please do not clear session and start over",
            "session reset मत करो",
            "reset नको",
        ):
            with self.subTest(phrase=phrase):
                dec = resolve_context(phrase, mem, language="en-IN")
                self.assertNotEqual(dec["action"], "reset", dec)


if __name__ == "__main__":
    unittest.main()
