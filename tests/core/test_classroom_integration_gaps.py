import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from unittest.mock import patch

import app
from math_engine import calculate
from router import programming_language, topic_navigation


class ClassroomIntegrationGapTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        flags = patch.dict(os.environ, {
            "AAROH_CONTEXT_V1": "1",
            "AAROH_RAG_MODE": "off",
            "TOKEN_EVAL_MODE": "optimized",
        })
        flags.start()
        self.addCleanup(flags.stop)

    def voice_with_circuit(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        thread = state.memory.create(domain="circuits", label="Ohm's law")
        state.activate_lesson(thread, save=False)
        request = {
            "operation": "calculate", "target": "I",
            "relation": {"op": "divide", "args": ["V", "R"]},
            "output_unit": "ampere",
            "variables": {
                "V": {"value": 12, "unit": "volt"},
                "R": {"value": 6, "unit": "ohm"},
            },
        }
        state.last_question = "Calculate current for 12 V and 6 ohms."
        state.calculation = {**calculate(request), "request": request}
        state.known_quantities = dict(request["variables"])
        state.save_lesson()
        voice.speak_calculation = AsyncMock()
        voice.speak_local = AsyncMock()
        voice.stream_tutor = AsyncMock()
        return voice

    async def test_spoken_ohms_law_values_keep_verified_calculation_for_correction(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        thread = state.memory.create(domain="circuits", label="Ohm's law")
        state.activate_lesson(thread, save=False)
        voice.speak_calculation = AsyncMock()
        voice.speak_local = AsyncMock()

        state.start_turn(1)
        state.question = "Voltage is twelve volts and resistor is three ohm."
        intent = app.classify(state.question, tuple(state.variables), mode=state.mode)
        self.assertTrue(await voice.verified_lesson_reply(1, "en-IN", intent))
        first_result = voice.speak_calculation.await_args.args[2]
        first_request = voice.speak_calculation.await_args.args[3]
        self.assertEqual(first_result["value"], 4)
        state.calculation = {**first_result, "request": first_request}
        state.known_quantities = dict(first_request["variables"])

        state.start_turn(2)
        state.question = "Change voltage to 15 volts."
        intent = app.classify(state.question, tuple(state.variables), mode=state.mode)
        self.assertTrue(await voice.verified_lesson_reply(2, "en-IN", intent))
        corrected = voice.speak_calculation.await_args.args[2]
        self.assertEqual(corrected["value"], 5)

    async def test_spoken_circuit_values_take_verified_route_in_normal_turn(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.start_turn(1)
        state.question = "Voltage is twelve volts and resistor is three ohm."
        voice.speak_calculation = AsyncMock()
        voice.run_chat_reply = AsyncMock()

        await voice.respond(1, "en-IN")

        voice.speak_calculation.assert_awaited_once()
        voice.run_chat_reply.assert_not_awaited()
        result = voice.speak_calculation.await_args.args[2]
        self.assertEqual(result["value"], 4)

    async def test_stt_unit_first_current_request_uses_verified_engine(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.start_turn(1)
        state.question = "12 volts and 6 ohm current value."
        voice.speak_calculation = AsyncMock()
        voice.run_chat_reply = AsyncMock()

        await voice.respond(1, "en-IN")

        voice.speak_calculation.assert_awaited_once()
        voice.run_chat_reply.assert_not_awaited()
        result = voice.speak_calculation.await_args.args[2]
        self.assertEqual(result["value"], 2)

    async def test_routed_multilingual_variable_updates_use_verified_engine(self):
        cases = (
            ("Voltage ko 15.5 volt kar do.", 15.5 / 6),
            ("Resistance ko 16 ohm bana do.", 12 / 16),
            ("Voltage आता 50 V ठेवा.", 50 / 6),
            ("प्रतिरोध ६ ओम करा.", 2),
            ("Change resistance from 6 ohms to 3 ohms.", 4),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                voice = self.voice_with_circuit()
                state = voice.state
                state.start_turn(1)
                state.question = text
                intent = app.classify(text, tuple(state.variables), mode=state.mode)
                decision, intent = voice.resolve_lesson("en-IN", intent)
                self.assertTrue(await voice.verified_lesson_reply(1, "en-IN", intent, decision))
                voice.speak_calculation.assert_awaited_once()
                _turn, _language, result, request = voice.speak_calculation.await_args.args
                self.assertAlmostEqual(result["value"], expected)
                self.assertEqual(result["unit"], "ampere")
                self.assertEqual(request["variables"]["R"]["unit"], "ohm")

    def test_programming_language_detection_matches_router_contract(self):
        for text, expected in (
            ("Write the implementation in C.", "c"),
            ("Convert this to C# code.", "c#"),
            ("Write it in C++.", "c++"),
            ("Show the Python implementation.", "python"),
        ):
            with self.subTest(text=text):
                self.assertEqual(programming_language(text), expected)
        self.assertIsNone(programming_language("A charge of 6 coulombs flows."))

    def test_romanized_dijkstra_navigation_is_explicit(self):
        self.assertTrue(topic_navigation("ata Dijkstra ani BFS algorithm shikav."))

    async def test_long_acknowledgement_preserves_integrated_lesson_state(self):
        voice = self.voice_with_circuit()
        state = voice.state
        thread_id = state.active_context_id
        state.last_question = "Explain Ohm's law."
        state.variables = {"V": {"value": 12, "unit": "volt"}}
        state.current_code = {"language": "python", "lines": ["def search(items):", "    return items"]}
        state.programming_language = "python"
        state.code_version = 7
        state.visual_cursor = SimpleNamespace(values=[1, 3, 5], target=3, index=1)
        state.save_lesson()
        before = state.memory.get(thread_id)
        state.start_turn(1)
        state.question = "haan bhai theek hai samajh gaya."

        await voice.respond(1, "hi-IN")

        after = state.memory.get(thread_id)
        self.assertEqual(state.active_context_id, thread_id)
        self.assertEqual(state.last_question, "Explain Ohm's law.")
        self.assertEqual(after["last_question"], before["last_question"])
        self.assertEqual(state.variables, before["variables"])
        self.assertEqual(state.current_code, before["current_code"])
        self.assertEqual(state.code_version, before["code_version"])
        self.assertEqual(state.visual_cursor.values, [1, 3, 5])

    async def test_unsupported_code_language_is_never_substituted(self):
        voice = self.voice_with_circuit()
        state = voice.state
        state.start_turn(1)
        state.question = "Give me binary search code in C#."
        await voice.respond(1, "en-IN")
        self.assertIn("Python and C++", voice.speak_local.await_args.args[2])
        voice.stream_tutor.assert_not_awaited()
        self.assertIsNone(state.programming_language)

    async def test_real_lexical_retrieval_uses_contract_and_reviews_sources(self):
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            thread = state.memory.create(domain="graph", label="Graph theory")
            state.activate_lesson(thread, save=False)
            state.start_turn(1)
            state.question = "Explain a graph node."
            decision = {"action": "continue", "thread_id": thread["id"], "domain": "graph",
                        "domain_hint": "graph", "explicit_domain": None, "query": state.question}
            status = await voice.prepare_context(1, "en-IN", decision, allow_retrieval=True)
            self.assertEqual(status, "resolved")
            self.assertTrue(state.turn_sources)
            self.assertEqual(state.turn_sources[0]["source_id"], "mit-ocw-6006-graph")
            self.assertEqual(state.turn_sources[0]["source_url"].split(":", 1)[0], "https")

            ambiguous = app.VoiceConnection(None, {}, None)
            general = ambiguous.state.memory.create(domain=None, label="General STEM")
            ambiguous.state.activate_lesson(general, save=False)
            ambiguous.state.start_turn(1)
            ambiguous.state.question = "What is a node?"
            clarify_decision = {"action": "continue", "thread_id": general["id"], "domain": None,
                                "domain_hint": None, "explicit_domain": None,
                                "query": ambiguous.state.question}
            status = await ambiguous.prepare_context(
                1, "en-IN", clarify_decision, allow_retrieval=True,
            )
            self.assertEqual(status, "clarify")
            self.assertEqual(ambiguous.state.clarification_query, "What is a node?")
            self.assertEqual(len(ambiguous.state.pending_clarification), 2)

    async def test_lexical_miss_uses_normal_tutor_without_sources(self):
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical", "CHAT_PROVIDER": "sarvam"}), \
                patch.object(app, "configured_chat", return_value=("fixture", None)):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            state.start_turn(1)
            state.question = "Explain the hypothetical quizzical flarble principle."
            voice.run_chat_reply = AsyncMock()

            await voice.respond(1, "en-IN")

            voice.run_chat_reply.assert_awaited_once()
            self.assertEqual(state.turn_sources, [])
            self.assertIsNone(state.pending_clarification)
            context = json.loads(state.turn_context_json)
            self.assertEqual(context["retrieval"]["status"], "miss")
            self.assertEqual(context["retrieval"]["hits"], [])

    async def test_new_turn_clears_previous_retrieval_sources(self):
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            thread = state.memory.create(domain="graph", label="Graph theory")
            state.activate_lesson(thread, save=False)
            state.start_turn(1)
            state.question = "Explain a graph node."
            decision = {"action": "continue", "thread_id": thread["id"], "domain": "graph",
                        "domain_hint": "graph", "explicit_domain": None, "query": state.question}
            self.assertEqual(await voice.prepare_context(1, "en-IN", decision, allow_retrieval=True),
                             "resolved")
            self.assertTrue(state.turn_sources)

            state.start_turn(2)
            state.question = "Explain the hypothetical quizzical flarble principle."
            decision["query"] = state.question
            decision["domain_hint"] = None
            self.assertEqual(await voice.prepare_context(2, "en-IN", decision, allow_retrieval=True), "miss")
            self.assertEqual(state.turn_sources, [])
            self.assertEqual(json.loads(state.turn_context_json)["retrieval"]["hits"], [])

    async def test_active_context_resolves_ambiguous_retrieval_with_reviewed_source(self):
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            circuit = state.memory.create(domain="circuits", label="Electrical circuit")
            state.activate_lesson(circuit, save=False)
            state.start_turn(1)
            state.question = "What is power?"
            intent = app.classify(state.question, tuple(state.variables), mode=state.mode)
            decision, intent = voice.resolve_lesson("en-IN", intent)
            status = await voice.prepare_context(1, "en-IN", decision, allow_retrieval=True)

            self.assertNotEqual(status, "clarify")
            self.assertIsNone(state.pending_clarification)
            self.assertEqual(state.active_context_id, circuit["id"])
            self.assertEqual(state.turn_sources[0]["source_id"], "openstax-up2-9-5")
            retrieval = json.loads(state.turn_context_json)["retrieval"]
            self.assertEqual(retrieval["status"], "resolved")
            self.assertEqual(retrieval["hits"][0]["sense"], "electric_power")
            self.assertEqual(retrieval["choices"], [])

    async def test_retrieval_evidence_precedence_preserves_or_switches_topics_safely(self):
        async def route(query, domain="circuits", *, allow_retrieval=True):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            thread = state.memory.create(domain=domain, label=domain or "General STEM")
            state.activate_lesson(thread, save=False)
            state.start_turn(1)
            state.question = query
            intent = app.classify(query, tuple(state.variables), mode=state.mode)
            decision, intent = voice.resolve_lesson("en-IN", intent)
            if decision is None:
                return voice, None
            status = await voice.prepare_context(1, "en-IN", decision,
                                                 allow_retrieval=allow_retrieval)
            context = json.loads(state.turn_context_json) if state.turn_context_json else {}
            return voice, (status, intent, context)

        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical", "AAROH_CONTEXT_V1": "1"}):
            # A soft active-topic hint resolves only when current-turn evidence
            # leaves the active domain among the actual reviewed candidates.
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            circuit = state.memory.create(domain="circuits", label="Electrical power")
            state.activate_lesson(circuit, save=False)
            state.start_turn(1)
            state.question = "Explain electrical power."
            decision, intent = voice.resolve_lesson(
                "en-IN", app.classify(state.question, tuple(state.variables), mode=state.mode),
            )
            self.assertEqual(await voice.prepare_context(1, "en-IN", decision, allow_retrieval=True),
                             "resolved")
            self.assertEqual(json.loads(state.turn_context_json)["retrieval"]["hits"][0]["sense"],
                             "electric_power")

            state.start_turn(2)
            state.question = "What is power?"
            decision, intent = voice.resolve_lesson(
                "en-IN", app.classify(state.question, tuple(state.variables), mode=state.mode),
            )
            self.assertEqual(decision.get("explicit_domain"), None)
            self.assertEqual(await voice.prepare_context(2, "en-IN", decision, allow_retrieval=True),
                             "resolved")
            self.assertEqual(state.memory.active()["domain"], "circuits")
            self.assertEqual(json.loads(state.turn_context_json)["retrieval"]["hits"][0]["sense"],
                             "electric_power")
            self.assertEqual(json.loads(state.turn_context_json)["retrieval"]["domain"], "circuits")

            # Strong mathematical evidence beats a circuits hint and becomes a
            # separate topic, while the original circuit remains returnable.
            exponent, routed = await route("What is the power of 2 raised to 3?")
            self.assertEqual(routed[0], "resolved")
            self.assertEqual(exponent.state.memory.active()["domain"], "algebra")
            self.assertEqual(exponent.state.turn_context_json is not None, True)
            self.assertEqual(json.loads(exponent.state.turn_context_json)["retrieval"]["hits"][0]["sense"],
                             "exponent")
            self.assertEqual(len(exponent.state.memory.public_snapshot()["threads"]), 2)
            self.assertEqual(routed[2]["retrieval"]["hits"][0]["sense"], "exponent")

            # Out-of-taxonomy meanings and explicit current-turn evidence must
            # never inherit an unrelated electrical card.
            for query in (
                "How does air resistance affect a falling ball?",
                "What is the current in a river?",
                "What is antibiotic resistance?",
            ):
                with self.subTest(query=query):
                    rejected, routed = await route(query, allow_retrieval=False
                                                   if "air resistance" in query else True)
                    self.assertEqual(rejected.state.turn_sources, [])
                    retrieval = routed[2].get("retrieval", {}) if routed else {}
                    self.assertNotIn("linear_resistance_law", [
                        hit.get("sense") for hit in retrieval.get("hits", [])
                    ])
                    self.assertNotIn("openstax-up2-9-4", [
                        hit.get("source_id") for hit in retrieval.get("hits", [])
                    ])

            expected = (
                ("What is a node in a graph?", "graph", "vertex", "mit-ocw-6006-graph"),
                ("Explain bias in machine learning.", "ml", "model_bias", "google-mlcc-params"),
                ("What is a sample in statistics?", "probability", "statistical_sample",
                 "openstax-stats-1-2"),
            )
            for query, domain, sense, source in expected:
                with self.subTest(query=query):
                    voice, routed = await route(query)
                    self.assertEqual(routed[0], "resolved")
                    self.assertEqual(voice.state.memory.active()["domain"], domain)
                    self.assertEqual(routed[2]["retrieval"]["hits"][0]["sense"], sense)
                    self.assertEqual(voice.state.turn_sources[0]["source_id"], source)

            # Current multilingual meanings are checked against the real corpus
            # in native Devanagari and mixed Romanized speech.
            from stem_rag import retrieve

            multilingual = (
                ("विद्युत शक्ति क्या है?", "hi-IN", "circuits", "electric_power"),
                ("आता गणितातील घातांक काय?", "mr-IN", "algebra", "exponent"),
                ("Machine learning madhla bias explain kara.", "en-IN", "ml", "model_bias"),
                ("ML ka bias samjhao.", "hi-IN", "ml", "model_bias"),
                ("Graph madhla node samjhao.", "hi-IN", "graph", "vertex"),
                ("Graph madhla node samja.", "mr-IN", "graph", "vertex"),
                ("Statistics madhla sample kay aahe?", "mr-IN", "probability",
                 "statistical_sample"),
            )
            for query, language, hint, sense in multilingual:
                with self.subTest(query=query):
                    result = retrieve({"v": 1, "query": query, "language": language,
                                       "domain_hint": hint, "explicit_domain": None,
                                       "recent_concepts": [], "limit": 2})
                    self.assertEqual(result["status"], "resolved")
                    self.assertEqual(result["sense"], sense)

    async def test_exponent_followup_uses_verified_result_after_topic_switch(self):
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            circuit = state.memory.create(domain="circuits", label="Electrical power")
            state.activate_lesson(circuit, save=False)
            state.start_turn(1)
            state.question = "What is the power of 2 raised to 3?"
            intent = app.classify(state.question, tuple(state.variables), mode=state.mode)
            decision, intent = voice.resolve_lesson("en-IN", intent)
            self.assertEqual(await voice.prepare_context(1, "en-IN", decision, allow_retrieval=True),
                             "resolved")
            self.assertEqual(state.memory.active()["domain"], "algebra")
            voice.speak_calculation = AsyncMock()

            self.assertTrue(await voice.verified_lesson_reply(1, "en-IN", intent, decision))
            _, _, result, request = voice.speak_calculation.await_args.args
            self.assertEqual(result["value"], 8)
            self.assertEqual(result["unit"], "dimensionless")
            self.assertEqual(request["relation"]["op"], "power")
            self.assertEqual(state.memory.get(circuit["id"])["domain"], "circuits")

    async def test_explicit_domain_and_unsupported_meanings_override_stale_context(self):
        cases = (
            ("What is mathematical power?", "algebra"),
            ("What is signal power?", "signals"),
            ("Explain electrical power.", "circuits"),
            ("Explain bias in machine learning.", "ml"),
            ("What is a node in a graph?", "graph"),
            ("What is a node in an electrical circuit?", "circuits"),
            ("What is air resistance?", None),
            ("What is gravitational weight?", None),
        )
        for query, expected_domain in cases:
            with self.subTest(query=query):
                voice = app.VoiceConnection(None, {}, None)
                state = voice.state
                circuit = state.memory.create(domain="circuits", label="Electrical circuit")
                state.activate_lesson(circuit, save=False)
                state.question = query
                intent = app.classify(query, tuple(state.variables), mode=state.mode)
                decision, _ = voice.resolve_lesson("en-IN", intent)
                active = state.memory.active()
                self.assertEqual(active["domain"], expected_domain)
                if query in {"What is air resistance?", "What is gravitational weight?"}:
                    self.assertEqual(decision.get("reason"), "unsupported_external_sense")

    async def test_rag_bias_clarification_preserves_query_and_selects_electronics(self):
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}):
            voice = app.VoiceConnection(None, {}, None)
            state = voice.state
            state.start_turn(1)
            state.question = "Explain bias."
            general = state.memory.create(domain=None, label="Explain bias")
            state.activate_lesson(general, save=False)
            decision = {"action": "continue", "thread_id": general["id"], "domain": None,
                        "domain_hint": None, "explicit_domain": None, "query": state.question}

            status = await voice.prepare_context(1, "en-IN", decision, allow_retrieval=True)
            self.assertEqual(status, "clarify")
            original_query = state.clarification_query
            self.assertEqual(original_query, "Explain bias.")
            self.assertEqual(len(state.pending_clarification), 3)
            self.assertEqual(state.turn_sources, [])

            state.turn_context_json = None
            state.question = "electronics"
            intent = app.classify(state.question, tuple(state.variables), mode=state.mode)
            selected, intent = voice.resolve_lesson("en-IN", intent)
            self.assertEqual(state.question, original_query)
            self.assertEqual(state.memory.active()["domain"], "circuits")
            self.assertEqual(selected["explicit_domain"], "circuits")
            self.assertEqual(intent.intent, "question")

            status = await voice.prepare_context(1, "en-IN", selected, allow_retrieval=True)
            self.assertEqual(status, "resolved")
            self.assertEqual(state.turn_sources[0]["source_id"], "openstax-up2-9-4")

    async def test_navigation_cues_suspend_and_restore_pending_viva(self):
        phrases = (
            "Now explain binary search.",
            "अब binary search समझाओ।",
            "Ab binary search samjhao.",
            "आता binary search समजावून सांगा.",
            "Ata binary search samjawa.",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertTrue(topic_navigation(phrase))
                voice = self.voice_with_circuit()
                state = voice.state
                circuit_id = state.active_context_id
                state.mode = "viva"
                state.open_question({"prompt": "State Ohm's law.", "expected": "V equals I times R."}, 1, 1)
                question_id = state.viva["id"]
                state.save_lesson()
                state.question = phrase
                intent = app.classify(phrase, tuple(state.variables), mode=state.mode)
                decision, _ = voice.resolve_lesson("en-IN", intent)
                self.assertNotEqual(state.active_context_id, circuit_id)
                self.assertEqual(state.mode, "tutor")
                self.assertEqual(state.lesson_states[circuit_id]["viva"]["attempts"], [])

                state.question = "Return to Ohm's law."
                intent = app.classify(state.question, tuple(state.variables), mode=state.mode)
                voice.resolve_lesson("en-IN", intent)
                self.assertEqual(state.active_context_id, circuit_id)
                self.assertEqual(state.mode, "viva")
                self.assertEqual(state.viva["id"], question_id)
                self.assertEqual(state.viva["attempts"], [])

    def test_answer_that_mentions_another_subject_is_not_navigation(self):
        self.assertFalse(topic_navigation("The graph node has two edges."))
        self.assertFalse(topic_navigation("The voltage source is now 12 volts."))


if __name__ == "__main__":
    unittest.main()
