import unittest
import os
from unittest.mock import AsyncMock, patch

import app
from math_engine import calculate, describe_result, spoken_ohm_voltage_request
from router import classify, numeric_candidate


class FinalDemoRequestTests(unittest.TestCase):
    def test_natural_code_requests(self):
        requests = (
            "Write binary search in Python.",
            "Now write binary search in C++.",
            "Show binary search in Python.",
            "Give me binary search in Python.",
            "Python mein binary search likho.",
            "Binary search ka Python code do.",
            "Write the same thing in C++.",
        )
        for request in requests:
            with self.subTest(request=request):
                self.assertTrue(app.code_requested(request))

    def test_conceptual_and_explanation_requests_do_not_generate_code(self):
        for request in (
            "Explain binary search in Python.",
            "What is Python binary search?",
            "Explain this code line by line.",
        ):
            with self.subTest(request=request):
                self.assertFalse(app.code_requested(request))
        self.assertEqual(classify("Explain this code line by line.").intent, "code_explain")

    def test_natural_math_requests_reach_structured_adapter(self):
        for request in (
            "Ek resistor 6 ohm ka hai aur current 2 ampere, voltage batao.",
            "Resistance 6 ohm current 2 ampere voltage?",
            "करंट २ एम्पियर और रेजिस्टेंस ६ ओम है, वोल्टेज बताओ।",
            "प्रतिरोध ६ ओम आणि विद्युत प्रवाह २ अँपिअर आहे, विभवांतर सांगा.",
            "Find the product of these matrices.",
            "Find the inverse of this matrix.",
            "Transpose this matrix.",
            "Add these two matrices.",
        ):
            with self.subTest(request=request):
                self.assertTrue(numeric_candidate(request))

    def test_spoken_clauses_omit_list_numbers(self):
        self.assertEqual(app.extract_clause("1. Identify the junction. ")[0],
                         "1. Identify the junction.")
        self.assertEqual(app.spoken_text("1. Identify the junction."), "Identify the junction.")

    def test_named_ohm_quantities_use_verified_calculation(self):
        requests = (
            "Ek resistor 6 ohm ka hai aur current 2 ampere, voltage batao.",
            "Resistance 6 ohm current 2 ampere voltage?",
            "करंट २ एम्पियर और रेजिस्टेंस ६ ओम है, वोल्टेज बताओ।",
            "प्रतिरोध ६ ओम आणि विद्युत प्रवाह २ अँपिअर आहे, विभवांतर सांगा.",
        )
        for question in requests:
            with self.subTest(question=question):
                request = spoken_ohm_voltage_request(question)
                self.assertIsNotNone(request)
                result = calculate(request)
                self.assertEqual((result["value"], result["unit"]), (12, "volt"))
        self.assertIsNone(spoken_ohm_voltage_request("Current 2 ampere, voltage?"))
        self.assertIsNone(spoken_ohm_voltage_request("Resistance 6 meters current 2 ampere voltage?"))

    def test_matrix_speech_uses_rows_while_scene_keeps_numbers(self):
        result = calculate({"operation": "matrix", "action": "multiply",
                            "left": [[1, 2], [3, 4]], "right": [[5, 6], [7, 8]]})
        self.assertEqual(result["value"], [["19", "22"], ["43", "50"]])
        self.assertEqual(describe_result(result, "en-IN"),
                         "The resulting matrix has first row 19 and 22, and second row 43 and 50.")


class FinalDemoConversationTests(unittest.IsolatedAsyncioTestCase):
    async def test_natural_binary_search_request_displays_trusted_code(self):
        with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1"}):
            voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.state.question = "Write binary search in Python."
        voice.speak_local = AsyncMock()
        with patch.object(app, "USE_INDIC_ADAPTERS", False), patch.object(
                app, "TOKEN_EVAL_MODE", "optimized"):
            await voice.respond(1, "en-IN")
        scene = voice.speak_local.await_args.kwargs["scene"]
        self.assertEqual(scene["type"], "code")
        self.assertIn("binary search", scene["title"].lower())
        self.assertIn("python", scene["title"].lower())
        self.assertTrue(any("mid" in line for line in scene["lines"]))

    async def test_natural_voltage_request_uses_trusted_result(self):
        with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1"}):
            voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.state.question = "Resistance 6 ohm current 2 ampere voltage?"
        voice.speak_local = AsyncMock()
        with patch.object(app, "USE_INDIC_ADAPTERS", False), patch.object(
                app, "TOKEN_EVAL_MODE", "optimized"):
            await voice.respond(1, "en-IN")
        self.assertEqual(voice.speak_local.await_args.kwargs["calculation"]["value"], 12)

    async def test_same_algorithm_can_switch_to_cpp(self):
        with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1"}):
            voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.state.question = "Write the same thing in C++."
        voice.state.current_code = {"type": "code", "title": "Binary search (python)",
                                    "lines": ["def binary_search(values, target):", "    return -1"],
                                    "line": 1}
        voice.speak_local = AsyncMock()
        intent = classify(voice.state.question)
        self.assertTrue(await voice.trusted_code_reply(1, "en-IN", intent))
        scene = voice.speak_local.await_args.kwargs["scene"]
        self.assertIn("c++", scene["title"].lower())
        self.assertTrue(any("mid" in line for line in scene["lines"]))

    async def test_matrix_without_entries_asks_for_values(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.state.question = "Find the product of these matrices."
        voice.request_json = AsyncMock()
        voice.speak_local = AsyncMock()
        await voice.structured_reply(1, "en-IN", ("sarvam", "fixture", "", None))
        voice.request_json.assert_not_awaited()
        self.assertIn("quantit", voice.speak_local.await_args.args[2].lower())


if __name__ == "__main__":
    unittest.main()
