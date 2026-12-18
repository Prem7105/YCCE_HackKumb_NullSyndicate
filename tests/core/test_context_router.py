import unittest

from context_router import match_clarification_choice, resolve_context
from topic_memory import TopicMemory

# Reproducible 33-case multilingual baseline fixture from the independent audit.
ORIGINAL_33_PROBES = (
    ("return_hi", "hi-IN", "पहले वाला समझाओ", "return", "t2", None, None, None, False),
    ("return_hi", "hi-IN", "पिछले सवाल पर वापस जाओ", "return", "t2", None, None, None, False),
    ("return_hi", "hi-IN", "बाइनरी सर्च पर वापस जाओ", "return", "t2", None, None, None, False),
    ("return_hi", "hi-IN", "पिछला टॉपिक खोलो", "return", "t2", None, None, None, False),
    ("return_mr", "mr-IN", "मागचा प्रश्न पुन्हा सांग", "return", "t2", None, None, None, False),
    ("return_mr", "mr-IN", "आधीच्या विषयावर परत जा", "return", "t2", None, None, None, False),
    ("return_mr", "mr-IN", "मागील प्रश्नावर जा", "return", "t2", None, None, None, False),
    ("return_hinglish", "hi-IN", "pehle wala question", "return", "t2", None, None, None, False),
    ("return_hinglish", "hi-IN", "pichle topic pe wapas jao", "return", "t2", None, None, None, False),
    ("return_minglish", "mr-IN", "magcha prashna punha sang", "return", "t2", None, None, None, False),
    ("lang_hi", "hi-IN", "फिर से हिंदी में समझाओ", "language", "t1", None, "hi-IN", None, False),
    ("lang_hi", "hi-IN", "हिंदी में बताओ", "language", "t1", None, "hi-IN", None, False),
    ("lang_hi", "hi-IN", "एक बार फिर हिंदी में बोलो", "language", "t1", None, "hi-IN", None, False),
    ("lang_mr", "mr-IN", "मराठीत समजावून सांगा", "language", "t1", None, "mr-IN", None, False),
    ("lang_mr", "mr-IN", "मराठी मध्ये पुन्हा सांग", "language", "t1", None, "mr-IN", None, False),
    ("lang_hinglish", "hi-IN", "hindi mein dubara samjhao", "language", "t1", None, "hi-IN", None, False),
    ("lang_minglish", "mr-IN", "marathi madhe punha sanga", "language", "t1", None, "mr-IN", None, False),
    ("lang_minglish", "mr-IN", "mala marathit samjavun sang", "language", "t1", None, "mr-IN", None, False),
    ("followup_hi", "hi-IN", "इसका उदाहरण दो", "continue", "t1", None, None, None, False),
    ("followup_mr", "mr-IN", "याचे उदाहरण द्या", "continue", "t1", None, None, None, False),
    ("followup_hinglish", "hi-IN", "iska numerical example do", "continue", "t1", None, None, None, False),
    ("followup_minglish", "mr-IN", "tyacha formula sang", "continue", "t1", None, None, None, False),
    ("code_hi", "hi-IN", "लाइन 4 समझाओ", "continue", "t1", None, None, 4, False),
    ("code_hinglish", "hi-IN", "line 4 samjhao", "continue", "t1", None, None, 4, False),
    ("code_mr", "mr-IN", "चौथी ओळ समजावून सांग", "continue", "t1", None, None, 4, False),
    ("num_hi", "hi-IN", "रेजिस्टेंस 6 ओम कर दो", "continue", "t1", None, None, None, True),
    ("num_mr", "mr-IN", "रेझिस्टन्स 6 ओम करा", "continue", "t1", None, None, None, True),
    ("ack_hi", "hi-IN", "जी हाँ ठीक है", "acknowledge", "t1", None, None, None, False),
    ("ack_mr", "mr-IN", "हो बरोबर आहे", "acknowledge", "t1", None, None, None, False),
    ("ack_hinglish", "hi-IN", "haan samajh aa gaya", "acknowledge", "t1", None, None, None, False),
    ("ack_minglish", "mr-IN", "ho samajla", "acknowledge", "t1", None, None, None, False),
    ("override_hi", "hi-IN", "अब ग्राफ में नोड क्या है?", "new", None, "graph", None, None, False),
    ("override_mr", "mr-IN", "आता graph मध्ये node म्हणजे काय?", "new", None, "graph", None, None, False),
)

# 110 independently varied multilingual test cases across categories & languages.
# Each tuple: (language_tag, category, utterance, expected_action, expected_domain, expected_target_lang, expected_line, expect_vars)
EXPANDED_MULTILINGUAL_CASES = (
    # --- Devanagari STEM recognition & overrides (EN/HI/MR/Mixed) ---
    ("hi-IN", "stem_hi", "बायनरी सर्च क्या है?", "switch", "complexity", None, None, False),
    ("hi-IN", "stem_hi", "विद्युत धारा कैसे मापते हैं?", "continue", "circuits", None, None, False),
    ("hi-IN", "stem_hi", "विद्युत प्रवाह और वोल्टेज का संबंध बताओ", "continue", "circuits", None, None, False),
    ("hi-IN", "stem_hi", "डेरिवेटिव कैसे निकालते हैं?", "new", "calculus", None, None, False),
    ("hi-IN", "stem_hi", "इंटिग्रेशन का एक उदाहरण दो", "new", "calculus", None, None, False),
    ("hi-IN", "stem_hi", "संभाव्यता और bayes theorem समझाओ", "new", "probability", None, None, False),
    ("hi-IN", "stem_hi", "एल्गोरिदम की समय जटिलता बताओ", "switch", "complexity", None, None, False),
    ("mr-IN", "stem_mr", "प्रतिरोधकता आणि प्रतिरोध यातील फरक सांगा", "continue", "circuits", None, None, False),
    ("mr-IN", "stem_mr", "आता ग्राफ मध्ये नोड म्हणजे काय", "new", "graph", None, None, False),
    ("mr-IN", "stem_mr", "मशीन लर्निंग मध्ये ओव्हरफिटिंग म्हणजे काय?", "new", "ml", None, None, False),
    ("mr-IN", "stem_mr", "फ्रिक्वेन्सी आणि नायक्विस्ट दर सांगा", "new", "signals", None, None, False),
    ("mr-IN", "stem_mr", "बीजगणित मधील बहुपद समजावून सांगा", "new", "algebra", None, None, False),
    ("en-IN", "stem_en", "Explain electrical resistivity vs resistance", "continue", "circuits", None, None, False),
    ("en-IN", "stem_en", "What is a vertex in graph theory?", "new", "graph", None, None, False),
    ("en-IN", "stem_en", "Explain gradient descent in neural networks", "new", "ml", None, None, False),
    ("en-IN", "stem_en", "Plot the graph of a function using slope", "new", "calculus", None, None, False),
    ("mixed", "stem_mixed", "पायथन में binary search का code दो", "switch", "complexity", None, None, False),
    ("mixed", "stem_mixed", "KCL मध्ये current आणि voltage कसे काढायचे?", "continue", "circuits", None, None, False),
    ("mixed", "stem_mixed", "Calculus में partial derivative समझाओ", "new", "calculus", None, None, False),
    ("mixed", "stem_mixed", "Probability मध्ये variance कसा काढतात?", "new", "probability", None, None, False),

    # --- Flexible topic return (EN/HI/MR/Hinglish/Minglish) ---
    ("en-IN", "return_en", "previous wala topic", "return", "complexity", None, None, False),
    ("en-IN", "return_en", "go back to the earlier example", "return", "complexity", None, None, False),
    ("en-IN", "return_en", "return to the earlier question", "return", "complexity", None, None, False),
    ("en-IN", "return_en", "go back to binary search", "return", "complexity", None, None, False),
    ("hi-IN", "return_hi", "पिछले प्रश्न पर वापस जाओ", "return", "complexity", None, None, False),
    ("hi-IN", "return_hi", "पहले वाले विषय पर चलो", "return", "complexity", None, None, False),
    ("hi-IN", "return_hi", "पिछला सवाल फिर से बताओ", "return", "complexity", None, None, False),
    ("hi-IN", "return_hi", "बायनरी सर्च को फिर से खोलो", "return", "complexity", None, None, False),
    ("mr-IN", "return_mr", "आधीचे उदाहरण पुन्हा सांग", "return", "complexity", None, None, False),
    ("mr-IN", "return_mr", "मागील विषयाकडे परत जा", "return", "complexity", None, None, False),
    ("mr-IN", "return_mr", "बाइनरी सर्च वर परत जा", "return", "complexity", None, None, False),
    ("mr-IN", "return_mr", "पूर्वीचा प्रश्न सांगा", "return", "complexity", None, None, False),
    ("hinglish", "return_hinglish", "pichhla question wapas kholo", "return", "complexity", None, None, False),
    ("hinglish", "return_hinglish", "pehla wala topic batao", "return", "complexity", None, None, False),
    ("hinglish", "return_hinglish", "binary search pe wapas jao", "return", "complexity", None, None, False),
    ("minglish", "return_minglish", "adhichya prashnavar parat ja", "return", "complexity", None, None, False),
    ("minglish", "return_minglish", "magchya topic var ja", "return", "complexity", None, None, False),
    ("minglish", "return_minglish", "magil vishay punha sanga", "return", "complexity", None, None, False),

    # --- Language switching with adverbs, fillers, word orders ---
    ("en-IN", "lang_en", "Please explain that again in Marathi", "language", "circuits", "mr-IN", None, False),
    ("en-IN", "lang_en", "Can you switch back to auto", "language", "circuits", "auto", None, False),
    ("en-IN", "lang_en", "Speak in English please", "language", "circuits", "en-IN", None, False),
    ("en-IN", "lang_en", "Repeat that in Hindi please", "language", "circuits", "hi-IN", None, False),
    ("hi-IN", "lang_hi", "कृपया हिंदी में दोबारा समझाओ", "language", "circuits", "hi-IN", None, False),
    ("hi-IN", "lang_hi", "अंग्रेजी में बताइए", "language", "circuits", "en-IN", None, False),
    ("hi-IN", "lang_hi", "मराठी में बोलो", "language", "circuits", "mr-IN", None, False),
    ("hi-IN", "lang_hi", "यह उत्तर फिर से हिंदी में बताओ", "language", "circuits", "hi-IN", None, False),
    ("mr-IN", "lang_mr", "कृपया मराठीत पुन्हा समजावून सांगा", "language", "circuits", "mr-IN", None, False),
    ("mr-IN", "lang_mr", "इंग्रजीत सांगा", "language", "circuits", "en-IN", None, False),
    ("mr-IN", "lang_mr", "हे उत्तर हिंदीत सांग", "language", "circuits", "hi-IN", None, False),
    ("mr-IN", "lang_mr", "मला इंग्रजीमध्ये सांग", "language", "circuits", "en-IN", None, False),
    ("hinglish", "lang_hinglish", "ek baar phir hindi mein bolo", "language", "circuits", "hi-IN", None, False),
    ("hinglish", "lang_hinglish", "english mein dobara samjhao please", "language", "circuits", "en-IN", None, False),
    ("minglish", "lang_minglish", "ekda punha marathit sanga", "language", "circuits", "mr-IN", None, False),
    ("minglish", "lang_minglish", "parat english madhe sang", "language", "circuits", "en-IN", None, False),

    # --- Python vs spoken language disambiguation ---
    ("en-IN", "code_en", "In Python", "continue", "circuits", None, None, False),
    ("hi-IN", "code_hi", "पायथन में", "continue", "circuits", None, None, False),
    ("mr-IN", "code_mr", "पायथन मध्ये", "continue", "circuits", None, None, False),

    # --- Ordinals & line references (EN/HI/MR + digits) ---
    ("en-IN", "ordinal_en", "third line", "continue", "circuits", None, 3, False),
    ("en-IN", "ordinal_en", "line number four", "continue", "circuits", None, 4, False),
    ("en-IN", "ordinal_en", "explain the fifth line", "continue", "circuits", None, 5, False),
    ("hi-IN", "ordinal_hi", "चौथी लाइन समझाओ", "continue", "circuits", None, 4, False),
    ("hi-IN", "ordinal_hi", "पहली लाइन बताओ", "continue", "circuits", None, 1, False),
    ("hi-IN", "ordinal_hi", "तीसरी लाइन क्या करती है", "continue", "circuits", None, 3, False),
    ("hi-IN", "ordinal_hi", "लाइन ४ समझाओ", "continue", "circuits", None, 4, False),
    ("mr-IN", "ordinal_mr", "दुसरी ओळ समजावून सांग", "continue", "circuits", None, 2, False),
    ("mr-IN", "ordinal_mr", "पहिली ओळ सांग", "continue", "circuits", None, 1, False),
    ("mr-IN", "ordinal_mr", "तिसरी ओळ समजाव", "continue", "circuits", None, 3, False),
    ("mr-IN", "ordinal_mr", "पाचवी ओळ सांग", "continue", "circuits", None, 5, False),

    # --- Numerical corrections & Devanagari digits/units ---
    ("hi-IN", "num_hi", "प्रतिरोध १० ओम कर दो", "continue", "circuits", None, None, True),
    ("hi-IN", "num_hi", "वोल्टेज २४ वोल्ट है", "continue", "circuits", None, None, True),
    ("hi-IN", "num_hi", "करंट -2.5 एम्पियर कर दो", "continue", "circuits", None, None, True),
    ("mr-IN", "num_mr", "व्होल्टेज १५ व्होल्ट करा", "continue", "circuits", None, None, True),
    ("mr-IN", "num_mr", "रेझिस्टन्स ७.५ ओम ठेवा", "continue", "circuits", None, None, True),
    ("hinglish", "num_hinglish", "voltage 12 volt kar do", "continue", "circuits", None, None, True),
    ("hinglish", "num_hinglish", "resistance 8.5 ohm kar do", "continue", "circuits", None, None, True),
    ("en-IN", "num_en", "Set resistance to 10.5 ohms", "continue", "circuits", None, None, True),
    ("en-IN", "num_en", "V = -5 volts", "continue", "circuits", None, None, True),

    # --- Multi-word acknowledgements (pure vs ack + follow-up) ---
    ("en-IN", "ack_en", "okay understood", "acknowledge", "circuits", None, None, False),
    ("en-IN", "ack_en", "yes got it thanks", "acknowledge", "circuits", None, None, False),
    ("hi-IN", "ack_hi", "अच्छा समझ गया", "acknowledge", "circuits", None, None, False),
    ("hi-IN", "ack_hi", "हाँ ठीक है धन्यवाद", "acknowledge", "circuits", None, None, False),
    ("mr-IN", "ack_mr", "ठीक आहे समजलं", "acknowledge", "circuits", None, None, False),
    ("mr-IN", "ack_mr", "हो कळलं धन्यवाद", "acknowledge", "circuits", None, None, False),
    ("hinglish", "ack_hinglish", "achha samajh gaya", "acknowledge", "circuits", None, None, False),
    ("hinglish", "ack_hinglish", "theek hai samajh aaya", "acknowledge", "circuits", None, None, False),
    ("minglish", "ack_minglish", "ho barobar ahe", "acknowledge", "circuits", None, None, False),
    ("minglish", "ack_minglish", "bara samajle", "acknowledge", "circuits", None, None, False),

    # --- Acknowledgement + follow-up MUST NOT be swallowed as acknowledge ---
    ("hi-IN", "ack_followup", "ठीक है अब दूसरा example दो", "continue", "circuits", None, None, False),
    ("hi-IN", "ack_followup", "हाँ, इसका एक उदाहरण दो", "continue", "circuits", None, None, False),
    ("mr-IN", "ack_followup", "हो, याचे दुसरे उदाहरण द्या", "continue", "circuits", None, None, False),
    ("en-IN", "ack_followup", "okay now give me Python code", "continue", "circuits", None, None, False),
    ("hinglish", "ack_followup", "theek hai ab graph me node kya hai", "new", "graph", None, None, False),

    # --- Similar-sounding / false-positive traps & negative cases ---
    ("en-IN", "trap_en", "What is the current line?", "continue", "circuits", None, None, False),
    ("en-IN", "trap_en", "Explain air resistance in physics", "continue", "circuits", None, None, False),
    ("en-IN", "trap_en", "Previous step", "continue", "circuits", None, None, False),
    ("mr-IN", "trap_mr", "मागची पायरी सांग", "continue", "circuits", None, None, False),
    ("hi-IN", "trap_hi", "पिछला step दिखाओ", "continue", "circuits", None, None, False),
    ("en-IN", "trap_en", "   ", "clarify", None, None, None, False),
    ("hi-IN", "trap_hi", "और", "clarify", "circuits", None, None, False),
    ("mr-IN", "trap_mr", "आणि", "clarify", "circuits", None, None, False),

    # --- Ambiguous STEM words in unrelated active context ("circuits") ---
    ("en-IN", "ambig_en", "Explain gradient.", "clarify", None, None, None, False),
    ("en-IN", "ambig_en", "What is a sample?", "clarify", None, None, None, False),
    ("en-IN", "ambig_en", "What is weight?", "clarify", None, None, None, False),
    ("en-IN", "ambig_en", "What is a root?", "clarify", None, None, None, False),
    ("en-IN", "ambig_en", "What is a function?", "clarify", None, None, None, False),
    ("en-IN", "ambig_en", "Explain frequency.", "clarify", None, None, None, False),
    ("hi-IN", "ambig_hi", "ग्रेडियंट क्या है?", "clarify", None, None, None, False),
    ("mr-IN", "ambig_mr", "फ्रिक्वेन्सी म्हणजे काय?", "clarify", None, None, None, False),

    # --- Ambiguous STEM words resolved by matching active context ("circuits") ---
    ("en-IN", "ambig_ctx", "What is a node?", "continue", "circuits", None, None, False),
    ("en-IN", "ambig_ctx", "Explain power.", "continue", "circuits", None, None, False),
    ("en-IN", "ambig_ctx", "Explain bias.", "continue", "circuits", None, None, False),
    ("en-IN", "ambig_ctx", "Explain field.", "continue", "circuits", None, None, False),
)


class ContextRouterTests(unittest.TestCase):
    def _fixture_memory(self):
        mem = TopicMemory(max_threads=6)
        t1 = mem.create("circuits", "Ohm's law")
        mem.update(t1["id"], last_question="Explain Ohm's law")
        t2 = mem.create("complexity", "Binary search")
        mem.update(
            t2["id"],
            last_question="Explain binary search",
            current_code={"title": "BS", "language": "python", "lines": ["a=1", "b=2", "c=3", "d=4"]},
        )
        mem.select(t1["id"])  # t1 active, t2 previous
        return mem, t1, t2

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

    def test_original_33_multilingual_probes_reproducible(self):
        mem, _, _ = self._fixture_memory()
        for category, lang, phrase, exp_action, exp_tid, exp_dom, exp_tlang, exp_line, expect_vars in ORIGINAL_33_PROBES:
            with self.subTest(category=category, phrase=phrase):
                dec = resolve_context(phrase, mem, language=lang)
                self.assertEqual(dec["action"], exp_action)
                if exp_tid is not None:
                    self.assertEqual(dec["thread_id"], exp_tid)
                if exp_dom is not None:
                    self.assertEqual(dec["domain"], exp_dom)
                if exp_tlang is not None:
                    self.assertEqual(dec.get("target_language"), exp_tlang)
                if exp_line is not None:
                    self.assertEqual(dec.get("code_line"), exp_line)
                if expect_vars:
                    self.assertTrue(dec.get("variables_update"))

    def test_expanded_110_plus_multilingual_cases(self):
        self.assertGreaterEqual(len(EXPANDED_MULTILINGUAL_CASES), 100)
        mem, _, _ = self._fixture_memory()
        for lang, category, phrase, exp_action, exp_dom, exp_tlang, exp_line, expect_vars in EXPANDED_MULTILINGUAL_CASES:
            with self.subTest(lang=lang, category=category, phrase=phrase):
                dec = resolve_context(phrase, mem, language="en-IN" if lang in {"en-IN", "mixed", "hinglish", "minglish"} else lang)
                self.assertEqual(dec["action"], exp_action, f"phrase={phrase!r} dec={dec}")
                if exp_dom is not None:
                    self.assertEqual(dec["domain"], exp_dom, f"phrase={phrase!r} dec={dec}")
                if exp_tlang is not None:
                    self.assertEqual(dec.get("target_language"), exp_tlang, f"phrase={phrase!r} dec={dec}")
                if exp_line is not None:
                    self.assertEqual(dec.get("code_line"), exp_line, f"phrase={phrase!r} dec={dec}")
                if expect_vars:
                    self.assertTrue(dec.get("variables_update"), f"phrase={phrase!r} dec={dec}")

    def test_resistivity_vs_resistance_and_devanagari_variables(self):
        mem, t1, _ = self._fixture_memory()
        d_res = resolve_context("प्रतिरोधकता क्या होती है?", mem, language="hi-IN")
        self.assertEqual(d_res["action"], "continue")
        self.assertEqual(d_res["domain"], "circuits")
        self.assertIsNone(d_res.get("variables_update"))

        d_r_edit = resolve_context("प्रतिरोध १० ओम कर दो", mem, language="hi-IN")
        self.assertEqual(d_r_edit["action"], "continue")
        self.assertEqual(d_r_edit["thread_id"], t1["id"])
        self.assertEqual(d_r_edit["variables_update"]["R"], {"value": 10, "unit": "ohm"})

        d_dec = resolve_context("करंट -2.5 एम्पियर कर दो", mem, language="hi-IN")
        self.assertEqual(d_dec["variables_update"]["I"], {"value": -2.5, "unit": "ampere"})

    def test_language_switch_vs_python_and_one_turn_flag(self):
        mem, t1, _ = self._fixture_memory()
        d_py = resolve_context("In Python", mem, language="en-IN")
        self.assertNotEqual(d_py["action"], "language")
        self.assertEqual(d_py.get("code_language"), "python")

        d_one = resolve_context("Please explain that again in Marathi", mem, language="en-IN")
        self.assertEqual(d_one["action"], "language")
        self.assertEqual(d_one["target_language"], "mr-IN")
        self.assertTrue(d_one["one_turn_language"])
        self.assertEqual(d_one["thread_id"], t1["id"])

        d_pers = resolve_context("switch language to Hindi", mem, language="en-IN")
        self.assertEqual(d_pers["action"], "language")
        self.assertEqual(d_pers["target_language"], "hi-IN")
        self.assertFalse(d_pers["one_turn_language"])

    def test_public_match_clarification_choice_helper(self):
        bias_choices = [
            {"domain": "circuits", "sense": "circuit_bias", "label": "Electronics / circuit biasing"},
            {"domain": "probability", "sense": "statistical_bias", "label": "Statistics / sampling bias"},
            {"domain": "ml", "sense": "model_bias", "label": "Machine learning model bias"},
        ]
        self.assertEqual(match_clarification_choice("electronics", bias_choices)["domain"], "circuits")
        self.assertEqual(match_clarification_choice("statistics", bias_choices)["domain"], "probability")
        self.assertEqual(match_clarification_choice("machine learning", bias_choices)["domain"], "ml")
        self.assertEqual(match_clarification_choice("first", bias_choices)["domain"], "circuits")
        self.assertEqual(match_clarification_choice("दूसरा", bias_choices)["domain"], "probability")
        self.assertEqual(match_clarification_choice("तिसरे", bias_choices)["domain"], "ml")
        self.assertEqual(match_clarification_choice("2", bias_choices)["domain"], "probability")
        self.assertEqual(match_clarification_choice("sampling", bias_choices)["domain"], "probability")

        # Generic or ambiguous replies must return None.
        self.assertIsNone(match_clarification_choice("bias", bias_choices))
        self.assertIsNone(match_clarification_choice("electronics or ml", bias_choices))
        self.assertIsNone(match_clarification_choice("unrelated", bias_choices))
        self.assertIsNone(match_clarification_choice("", bias_choices))
        self.assertIsNone(match_clarification_choice("electronics", []))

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

        self.assertEqual(resolve_context("What is current?", cold, language="en-IN")["domain"], "circuits")
        self.assertEqual(resolve_context("Explain resistance.", cold, language="en-IN")["domain"], "circuits")

        comp = TopicMemory()
        tc = comp.create("complexity", "Binary search")
        comp.update(tc["id"], last_question="Binary search")
        d_curr_idx = resolve_context("What is the current mid index?", comp, language="en-IN")
        self.assertEqual(d_curr_idx["action"], "continue")
        self.assertEqual(d_curr_idx["domain"], "complexity")

        d_bias_in_comp = resolve_context("Explain bias.", comp, language="en-IN")
        self.assertEqual(d_bias_in_comp["action"], "clarify")

        circ = TopicMemory()
        t_circ = circ.create("circuits", "Circuit A")
        d_node_circ = resolve_context("What is a node?", circ, language="en-IN")
        self.assertEqual(d_node_circ["action"], "continue")
        self.assertEqual(d_node_circ["thread_id"], t_circ["id"])
        self.assertEqual(d_node_circ["domain"], "circuits")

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
