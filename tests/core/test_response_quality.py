import json
import unittest
from unittest.mock import patch

import app
from contracts import PlaybackReceipt
from math_engine import MathError, calculate, lesson_quantities
from router import classify
from visual_state import ALGORITHM_CODE, build_scene


class ResponseCommandTests(unittest.TestCase):
    def test_contextual_requests_are_recognized(self):
        for question in ("Give me a practical example", "Give me Python code",
                         "Convert it into C++", "Explain its time complexity",
                         "Dry run the same algorithm"):
            with self.subTest(question=question):
                self.assertEqual(classify(question).intent, "followup")
        self.assertEqual(classify("Explain it in simple Hindi").intent, "language")

class FixtureChat:
    name = "fixture"

    def __init__(self, requests):
        self.requests = requests

    async def stream_response(self, messages, max_tokens):
        self.requests.append(messages)
        latest = messages[-1]["content"]
        if '"requested_line"' in latest:
            request = json.loads(latest)
            line = request["requested_line"]
            assert "mid = " in request["lines"][line - 1]
            yield json.dumps({"steps": [{"line": line, "text": "Find the middle index."}]})
        else:
            yield "Fixture teaching response. "
        return

    def get_usage(self):
        return {}

    async def cancel(self):
        pass


class FixtureSpeech:
    async def connect(self, language, pace):
        pass

    async def stream_audio(self, text):
        yield "AAA="

    async def cancel(self):
        pass

    async def close(self):
        pass


class ResponseConversationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.environment = patch.dict("os.environ", {
            "AAROH_CONTEXT_V1": "1", "AAROH_RAG_MODE": "off", "CHAT_PROVIDER": "sarvam",
            "CHAT_FALLBACK_PROVIDER": "",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.voice = app.VoiceConnection(None, {}, None)
        self.state = self.voice.state
        self.requests = []
        for target, attribute, value in (
            (self.voice, "make_chat", lambda *args, **kwargs: FixtureChat(self.requests)),
            (app, "speech_factory", lambda _: FixtureSpeech()),
            (app, "TOKEN_EVAL_MODE", "optimized"),
        ):
            setting = patch.object(target, attribute, value)
            setting.start()
            self.addCleanup(setting.stop)

    async def say(self, text, *, heard=True):
        state = self.state
        state.start_turn(state.turn + 1)
        state.recognition = "idle"
        state.question = text
        await self.voice.respond(state.turn, "en-IN")
        clauses = [clause for clause in state.clauses.values() if clause.samples]
        for clause in clauses:
            if not heard:
                continue
            clause.sent_samples = clause.samples
            clause.end_sent = True
            for terminal, frame in (("start", 0), ("complete", clause.samples)):
                event = PlaybackReceipt(event="playback." + terminal, session=state.id,
                                        turn=state.turn, clause=clause.clause, frame=frame)
                self.assertTrue(state.receipt(event))
        self.voice.discard_output()
        self.assertEqual(state.ledger[state.turn].completion_status, "ok",
                         [(row["code"], row.get("text")) for row in self.voice.control if row["kind"] == "error"])
        return clauses

    async def test_a_kirchhoff_language_example_and_verified_steps(self):
        state = self.state
        await self.say("Explain Kirchhoff's law.")
        topic = state.active_context_id
        await self.say("In Hindi.")
        self.assertEqual(state.language, "hi-IN")
        self.assertEqual(await self.say("Theek."), [])
        await self.say("Give me a practical example.")
        self.assertIn("Kirchhoff", self.requests[-1][-1]["content"])
        self.assertIn("practical example", self.requests[-1][-1]["content"])
        self.assertEqual(state.language, "hi-IN")
        await self.say("In Marathi.")
        self.assertEqual(state.language, "mr-IN")
        await self.say("Give me a numerical example in English.")
        self.assertEqual((state.calculation["value"], state.calculation["unit"]), (3, "ampere"))
        spoken = await self.say("Explain the calculation step by step.")
        self.assertIn("3 ampere", spoken[0].text)
        self.assertIn("I_in", spoken[0].text)
        self.assertEqual(state.language, "en-IN")
        self.assertEqual(state.active_context_id, topic)

    async def test_b_exact_code_conversion_complexity_and_dry_run(self):
        await self.say("Explain binary search.")
        await self.say("Give me Python code.")
        token_requests = len(self.requests)
        await self.say("Explain line 4.")
        self.assertEqual(self.state.current_code["line"], 4)
        self.assertEqual(len(self.requests), token_requests + 1)
        await self.say("Convert it into C++.")
        self.assertEqual(self.state.current_code["lines"], ALGORITHM_CODE["binary search"]["c++"])
        explanation = await self.say("Explain its time complexity.")
        self.assertIn("O(log n)", explanation[0].text)
        steps = await self.say("Dry run the same algorithm.")
        self.assertGreater(len(steps), 1)
        self.assertEqual(steps[-1].scene["result"], "found")
        self.assertEqual(len(self.requests), token_requests + 1)

    async def test_transliterated_code_line_uses_displayed_version(self):
        await self.say("Binary search in Python.")
        await self.say("\u0932\u093e\u0907\u0928 \u096a \u0938\u092e\u091d\u093e\u0913")
        self.assertEqual(self.state.current_code["line"], 4)
        self.assertEqual(json.loads(self.requests[-1][-1]["content"])["requested_line"], 4)

    async def test_c_force_quantities_and_localized_correction(self):
        await self.say("Explain Newton's second law in Hindi.")
        self.assertEqual(self.state.language, "hi-IN")
        topic = self.state.active_context_id
        await self.say("Mass is 5 kg and acceleration is 3 metres per second squared.")
        await self.say("Calculate the force.")
        self.assertEqual((self.state.calculation["value"], self.state.calculation["unit"]), (15, "newton"))
        await self.say("Now change mass to 10 kg.")
        self.assertEqual(self.state.calculation["value"], 30)
        await self.say("Explain the answer in Marathi.")
        self.assertEqual(self.state.language, "mr-IN")
        self.assertEqual(self.state.active_context_id, topic)
        self.assertEqual(len(self.requests), 1)

    async def test_d_current_restored_after_graph_question(self):
        await self.say("Explain Ohm's law.")
        circuit = self.state.active_context_id
        await self.say("Voltage is 12 V and resistance is 4 ohms.")
        await self.say("Now explain graph theory.")
        graph = self.state.active_context_id
        self.assertNotEqual(circuit, graph)
        self.assertEqual(self.state.known_quantities, {})
        await self.say("What is a node?")
        self.assertEqual(self.state.active_context_id, graph)
        await self.say("Go back to the circuit.")
        self.assertEqual(self.state.active_context_id, circuit)
        await self.say("Change resistance to 6 ohms.")
        await self.say("What is the current?")
        self.assertEqual((self.state.calculation["value"], self.state.calculation["unit"]), (2, "ampere"))
        self.assertEqual(self.state.variables["V"]["value"], 12)
        self.assertEqual(len(self.requests), 3)

    async def test_natural_current_request_and_two_corrections_are_verified(self):
        await self.say("Calculate current for 12 volts and 6 ohms.")
        self.assertEqual((self.state.calculation["value"], self.state.calculation["unit"]),
                         (2, "ampere"))
        await self.say("Change resistance to 3 ohms.")
        self.assertEqual(self.state.calculation["value"], 4)
        await self.say("Voltage ko 15 volt kar do.")
        self.assertEqual(self.state.calculation["value"], 5)
        await self.say("Voltage आता 30 V ठेवा.")
        self.assertEqual(self.state.calculation["value"], 10)
        self.assertEqual(self.state.variables["R"]["value"], 3)
        self.assertEqual(self.state.variables["V"]["value"], 30)
        self.assertEqual(self.requests, [])

    async def test_natural_current_request_rejects_incompatible_units(self):
        spoken = await self.say("Calculate current for 12 volts and 6 seconds.")
        self.assertIn("Please", spoken[0].text)
        self.assertIsNone(self.state.calculation)
        self.assertEqual(self.requests, [])

    async def test_e_return_to_derivative_from_integration(self):
        await self.say("Explain derivatives.")
        derivative = self.state.active_context_id
        await self.say("Now integration.")
        self.assertNotEqual(self.state.active_context_id, derivative)
        await self.say("Return to the derivative example.")
        self.assertEqual(self.state.active_context_id, derivative)
        await self.say("Explain it in simple Hindi.")
        self.assertIn("simpler terms", self.requests[-1][-1]["content"])
        await self.say("Give another example.")
        self.assertEqual(self.state.language, "hi-IN")
        self.assertIn("derivatives", self.requests[-1][-1]["content"])


class TrustedCalculationTests(unittest.TestCase):
    def test_unit_checked_numerical_relations(self):
        for target, relation, inputs, unit, expected in (
            ("I", "divide", {"V": (12, "V"), "R": (4, "ohm")}, "ampere", 3),
            ("P", "multiply", {"V": (12, "V"), "I": (3, "A")}, "watt", 36),
            ("I_2", "subtract", {"I_in": (8, "A"), "I_1": (3, "A")}, "ampere", 5),
            ("V_2", "subtract", {"V_in": (9, "V"), "V_1": (4, "V")}, "volt", 5),
            ("F", "multiply", {"m": (5, "kg"), "a": (3, "m/s^2")}, "newton", 15),
            ("W", "multiply", {"F": (5, "N"), "d": (3, "m")}, "joule", 15),
            ("v", "divide", {"d": (20, "m"), "t": (5, "s")}, "m/s", 4),
            ("a", "divide", {"dv": (15, "m/s"), "t": (5, "s")}, "m/s^2", 3),
        ):
            with self.subTest(target=target):
                outcome = calculate({"operation": "calculate", "target": target, "output_unit": unit,
                                     "variables": {key: {"value": value, "unit": units}
                                                   for key, (value, units) in inputs.items()},
                                     "relation": {"op": relation, "args": list(inputs)}})
                self.assertTrue(outcome["verified"])
                self.assertEqual(outcome["value"], expected)

    def test_equally_likely_probability_and_invalid_inputs(self):
        self.assertEqual(calculate({"operation": "probability", "favorable": 3, "outcomes": 4})["value"], .75)
        for outcomes, favorable in ((0, 0), (6, 7), (6, 0.5), (6, -1)):
            with self.subTest(outcomes=outcomes, favorable=favorable), self.assertRaises(MathError):
                calculate({"operation": "probability", "favorable": favorable, "outcomes": outcomes})
        for text in ("Mass is 5 volts", "Time is 0 seconds", "Resistance is -1 ohms"):
            with self.subTest(text=text), self.assertRaises(MathError):
                lesson_quantities(text)
        with self.assertRaises(MathError):
            lesson_quantities("Calculate current for 12 volts and 6 seconds.")


class TrustedProgrammingTests(unittest.TestCase):
    def test_python_templates_on_representative_and_boundary_inputs(self):
        # Only exercise this repository's reviewed deterministic implementations.
        scenarios = {
            "binary search": ("binary_search", [(([1, 3, 7], 3), 1), (([], 2), -1)]),
            "linear search": ("linear_search", [(([3, 1, 3], 3), 0), (([], 2), -1)]),
            "bubble sort": ("bubble_sort", [(([2, -1, 2, 0],), [-1, 0, 2, 2]), (([],), [])]),
            "insertion sort": ("insertion_sort", [(([2, -1, 2, 0],), [-1, 0, 2, 2]), (([],), [])]),
            "sliding window": ("max_window_sum", [(([-3, -2, -5], 2), -5), (([1, 5, 3], 1), 5)]),
            "two pointers": ("sorted_pair_sum", [(([-4, 0, 5, 8], 4), (0, 3)), (([1], 2), None)]),
            "factorial": ("factorial", [((5,), 120), ((0,), 1)]),
            "fibonacci": ("fibonacci", [((10,), 55), ((0,), 0)]),
            "basic recursion": ("sum_prefix", [(([2, -1, 3], 2), 1), (([],), 0)]),
        }
        self.assertEqual(set(scenarios), set(ALGORITHM_CODE))
        for algorithm, (function, samples) in scenarios.items():
            with self.subTest(algorithm=algorithm):
                for language, lines in ALGORITHM_CODE[algorithm].items():
                    scene = build_scene({"type": "code", "title": algorithm, "lines": lines, "line": 1})
                    self.assertEqual(scene["lines"], lines)
                    if language == "c++":
                        self.assertEqual("\n".join(lines).count("{"), "\n".join(lines).count("}"))
                env = {}
                exec(compile("\n".join(ALGORITHM_CODE[algorithm]["python"]), "<reviewed-template>", "exec"), env)
                for args, expected in samples:
                    self.assertEqual(env[function](*args), expected)
