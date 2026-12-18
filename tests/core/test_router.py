import unittest

from router import classify, numeric_candidate


class RouterTests(unittest.TestCase):
    def test_multilingual_commands(self):
        for phrase, expected in {
            "Stop!": "stop", "रुको।": "stop", "थांब": "stop", "Dobara bolo": "repeat",
            "पुन्हा सांग": "repeat", "पुढचा step": "next", "resume": "resume",
            "धीरे समझाओ": "slow", "Ruko, mid kaise nikala?": "midpoint",
            "formula दाखव": "formula", "revision सुरू कर": "mode",
        }.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(classify(phrase).intent, expected)

    def test_edits(self):
        change = classify("Current half karo")
        self.assertEqual(change.values, {"variable": "I", "operation": "multiply", "factor": 0.5})
        self.assertEqual(classify("Resistance double karo").values["factor"], 2)
        self.assertEqual(classify("Voltage 50 kar do").values["value"], 50)
        self.assertEqual(classify("Resistance 20 ohm kar do").values["unit"], "ohm")
        self.assertEqual(classify("Current 2 MA").values["unit"], "MA")
        self.assertEqual(classify("Current 2 µA").values["unit"], "μA")
        self.assertEqual(classify("Current ५०० milliampere hai").values["value"], 500)
        self.assertEqual(classify("मराठी मध्ये सांग").values, {"value": "mr-IN"})
        self.assertEqual(classify("Resistance वीस ओम कर दो").values["value"], 20)
        self.assertEqual(classify("Resistance वीस ओम कर दो").values["unit"], "ओम")
        self.assertEqual(classify("mass double karo", ("mass",)).values["variable"], "mass")
        self.assertEqual(classify("Current half karo", ("i",)).values["variable"], "i")
        self.assertTrue(numeric_candidate("Voltage kitna hoga?"))
        self.assertTrue(numeric_candidate("Find voltage at 2 A and 10 ohm"))

    def test_false_matches_and_ambiguity(self):
        for phrase in ("Explain stop-and-wait protocol", "Why would resistance double?", "What is current?"):
            self.assertEqual(classify(phrase).intent, "question")
        self.assertEqual(classify("double it").intent, "clarify")
        self.assertEqual(classify("reply in French").intent, "clarify")

    def test_console_next_question_prompt_is_viva_specific(self):
        self.assertEqual(classify("Next question", mode="viva").intent, "next")
        self.assertEqual(classify("पुढचा प्रश्न", mode="viva").intent, "next")
        self.assertEqual(classify("Next question").intent, "question")

    def test_array(self):
        result = classify("Binary search in [1, 4, 9] for 9")
        self.assertEqual(result.values, {"values": [1, 4, 9], "target": 9})
