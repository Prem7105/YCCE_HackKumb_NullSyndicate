from contextlib import contextmanager
import os
import unittest
from unittest.mock import AsyncMock, patch

import app
from contracts import PlaybackReceipt
from math_engine import calculate


CHOICES = [
    {"domain": "circuits", "sense": "circuit_bias", "label": "Electronic biasing"},
    {"domain": "probability", "sense": "statistical_bias", "label": "Sampling bias"},
    {"domain": "ml", "sense": "model_bias", "label": "Learning models"},
]


class ContextRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        settings = patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1", "AAROH_RAG_MODE": "off",
                                           "CHAT_PROVIDER": "sarvam", "CHAT_FALLBACK_PROVIDER": ""})
        settings.start()
        self.addCleanup(settings.stop)

    def connection(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.speak_local = AsyncMock()
        voice.stream_tutor = AsyncMock()
        return voice

    async def say(self, voice, question, language="en-IN"):
        state = voice.state
        state.start_turn(state.turn + 1)
        state.recognition = "idle"
        state.question = question
        await voice.respond(state.turn, language)
        if question != "reset session":
            self.assertEqual(state.ledger[state.turn].completion_status, "ok")

    def receipt(self, state, event, turn, clause=1, frame=10):
        return state.receipt(PlaybackReceipt(event=f"playback.{event}", session=state.id, turn=turn,
                                             clause=clause, frame=frame, samples=4))

    def displayed(self, voice, text="Delivered", complete=True):
        state = voice.state
        clause = state.new_clause(state.turn, text, **voice.speak_local.await_args.kwargs)
        clause.sent_samples = 4
        clause.end_sent = True
        self.assertTrue(self.receipt(state, "start", state.turn, clause.clause))
        if complete:
            self.assertTrue(self.receipt(state, "complete", state.turn, clause.clause, frame=14))
        return clause

    async def test_natural_clarification_keeps_original_question(self):
        groups = (
            ("circuits", ("electronics", "first", "\u092a\u0939\u0932\u093e", "\u0967")),
            ("probability", ("statistics", "second", "\u0926\u0942\u0938\u0930\u093e", "\u0968")),
            ("ml", ("machine learning", "third", "\u0924\u093f\u0938\u0930\u0947", "\u0969")),
        )
        for domain, replies in groups:
            for reply in replies:
                with self.subTest(reply=reply):
                    voice = self.connection()
                    await self.say(voice, "Explain bias.")
                    self.assertTrue(voice.state.pending_clarification)
                    await self.say(voice, reply)
                    self.assertEqual(voice.state.memory.active()["domain"], domain)
                    self.assertEqual(voice.state.last_question, "Explain bias.")
                    voice.stream_tutor.assert_awaited_once()
                    self.assertIsNone(voice.state.pending_clarification)

    async def test_retrieval_clarification_survives_language_and_unmatched_replies(self):
        voice = self.connection()
        payload = {"v": 1, "status": "clarify", "domain": None, "sense": None, "hits": [],
                   "choices": CHOICES, "method": "lexical", "corpus_version": "fixture-1"}
        miss = {**payload, "status": "miss", "choices": []}
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}), \
                patch.object(app, "retrieve_optional", side_effect=[payload, miss]) as retrieve:
            await self.say(voice, "What is drift?")
            state = voice.state
            self.assertEqual(state.memory.active()["pending_clarification"],
                             {"query": "What is drift?", "choices": CHOICES})
            await self.say(voice, "electronics or statistics?")
            self.assertTrue(state.pending_clarification)
            await self.say(voice, "whichever")
            self.assertTrue(state.pending_clarification)
            self.assertEqual(state.last_question, "What is drift?")
            await self.say(voice, "In Hindi.")
            self.assertEqual(state.language, "hi-IN")
            self.assertTrue(state.pending_clarification)
            await self.say(voice, "first")
            self.assertEqual(state.last_question, "What is drift?")
            self.assertEqual(state.memory.active()["domain"], "circuits")
            self.assertEqual(retrieve.call_args.args[0]["query"], "What is drift?")
            self.assertEqual(retrieve.call_args.args[0]["explicit_domain"], "circuits")
            voice.stream_tutor.assert_awaited_once()

    async def test_clarification_can_be_superseded_by_new_question_and_reset(self):
        voice = self.connection()
        await self.say(voice, "Explain bias.")
        await self.say(voice, "Explain Kirchhoff's law.")
        self.assertEqual(voice.state.last_question, "Explain Kirchhoff's law.")
        self.assertIsNone(voice.state.pending_clarification)
        await self.say(voice, "Explain root.")
        await self.say(voice, "reset session")
        self.assertFalse(voice.state.memory.public_snapshot()["threads"])
        self.assertIsNone(voice.state.pending_clarification)

    async def test_binary_examples_reuse_thread_until_explicit_new_problem(self):
        voice = self.connection()
        state = voice.state
        await self.say(voice, "Explain Kirchhoff's law.")
        circuits = state.active_context_id
        await self.say(voice, "Explain binary search.")
        search = state.active_context_id
        self.assertNotEqual(circuits, search)
        for number in (9, 4, 1, 9, 0, 4, 9, 1):
            await self.say(voice, f"Binary search in [1, 4, 9] for {number}.")
            self.assertEqual(state.active_context_id, search)
            self.displayed(voice)
        self.assertEqual(len(state.memory.public_snapshot()["threads"]), 2)
        await self.say(voice, "Back to Kirchhoff.")
        await self.say(voice, "Back to binary search.")
        self.assertEqual(state.active_context_id, search)
        await self.say(voice, "New binary search problem: binary search in [2, 8, 10] for 8.")
        self.assertNotEqual(state.active_context_id, search)
        self.assertEqual(len(state.memory.public_snapshot()["threads"]), 3)

    async def test_language_only_return_restores_exact_displayed_program(self):
        voice = self.connection()
        state = voice.state
        await self.say(voice, "Bubble sort in C++.")
        cpp = state.active_context_id
        self.displayed(voice)
        await self.say(voice, "Now explain binary search.")
        await self.say(voice, "Binary search in Python.")
        python = state.active_context_id
        self.displayed(voice)
        displayed, version = state.current_code, state.code_version
        self.assertEqual(state.memory.get(cpp)["code_language"], "c++")
        self.assertEqual(state.memory.get(python)["code_language"], "python")
        await self.say(voice, "Explain Kirchhoff's law.")
        await self.say(voice, "Return to the Python program.")
        self.assertEqual(state.active_context_id, python)
        self.assertEqual(state.programming_language, "python")
        self.assertEqual((state.current_code, state.code_version), (displayed, version))

    async def test_learning_switch_suspends_grade_in_three_languages(self):
        phrases = ("Now explain binary search.",
                   "\u0905\u092c binary search \u0938\u092e\u091d\u093e\u0913\u0964",
                   "\u0906\u0924\u093e binary search \u0938\u092e\u091c\u093e\u0935\u0942\u0928 \u0938\u093e\u0902\u0917\u093e.")
        for mode in ("viva", "teach_back"):
            for phrase in phrases:
                with self.subTest(mode=mode, phrase=phrase):
                    voice = self.connection()
                    state = voice.state
                    await self.say(voice, "Explain Kirchhoff's law.")
                    circuit = state.active_context_id
                    state.set_mode(mode)
                    state.open_question({"topic": "Circuits", "prompt": "Find the current.",
                                         "expected": {"value": 3, "unit": "ampere"}}, state.turn, 1)
                    question_id = state.viva["id"]
                    voice.learning_reply = AsyncMock()
                    await self.say(voice, "A binary search analogy uses a sorted list.")
                    await self.say(voice, "Open circuit means that charge cannot flow.")
                    self.assertEqual(voice.learning_reply.await_count, 2)
                    self.assertEqual(state.active_context_id, circuit)
                    await self.say(voice, phrase)
                    self.assertNotEqual(state.active_context_id, circuit)
                    self.assertEqual(state.mode, "tutor")
                    self.assertEqual(voice.learning_reply.await_count, 2)
                    await self.say(voice, "Back to Kirchhoff.")
                    self.assertEqual(state.active_context_id, circuit)
                    self.assertEqual(state.mode, mode)
                    self.assertEqual(state.viva["id"], question_id)
                    self.assertEqual(state.viva["status"], "pending")
                    self.assertEqual(state.viva["attempts"], [])

    async def test_named_navigation_leaves_pending_question_with_origin(self):
        voice = self.connection()
        state = voice.state
        await self.say(voice, "Explain binary search.")
        origin = state.active_context_id
        await self.say(voice, "Explain Kirchhoff's law.")
        circuit = state.active_context_id
        state.select_lesson(origin)
        state.set_clarification("Explain bias.", CHOICES)
        await self.say(voice, "stop")
        self.assertTrue(state.pending_clarification)
        await self.say(voice, "Back to Kirchhoff.")
        self.assertEqual(state.active_context_id, circuit)
        self.assertIsNone(state.pending_clarification)
        state.select_lesson(origin)
        self.assertEqual(state.clarification_query, "Explain bias.")
        self.assertEqual(state.pending_clarification, tuple(CHOICES))
        await self.say(voice, "statistics")
        self.assertEqual(state.last_question, "Explain bias.")
        self.assertEqual(state.memory.active()["domain"], "probability")
        self.assertIsNone(state.memory.get(origin)["pending_clarification"])

    async def test_evicted_origin_cannot_be_resurrected_by_receipt(self):
        voice = self.connection()
        state = voice.state
        await self.say(voice, "Explain Kirchhoff's law.")
        origin = state.active_context_id
        clause = state.new_clause(state.turn, "Earlier answer")
        clause.sent_samples = 4
        clause.end_sent = True
        self.assertTrue(self.receipt(state, "start", 1))
        await self.say(voice, "Now explain binary search.")
        for number in range(6):
            self.assertTrue(state.create_lesson(domain="graph", label=f"Graph exercise {number}"))
        self.assertEqual(len(state.memory.public_snapshot()["threads"]), 6)
        self.assertIsNone(state.memory.get(origin))
        self.assertFalse(self.receipt(state, "complete", 1, frame=14))
        self.assertIsNone(state.memory.get(origin))
        self.assertEqual(list(state.completed), [])

    async def test_delayed_completion_syncs_original_memory_immediately(self):
        voice = self.connection()
        state = voice.state
        await self.say(voice, "Explain Kirchhoff's law.")
        origin = state.active_context_id
        first = state.new_clause(state.turn, "First turn")
        first.sent_samples = 4
        first.end_sent = True
        self.assertTrue(self.receipt(state, "start", 1))
        await self.say(voice, "In English.")
        second = state.new_clause(state.turn, "Second turn")
        second.sent_samples = 4
        second.end_sent = True
        self.assertTrue(self.receipt(state, "start", 2))
        self.assertTrue(self.receipt(state, "complete", 2, frame=14))
        await self.say(voice, "Now explain binary search.")
        active = state.active_context_id
        self.assertTrue(self.receipt(state, "complete", 1, frame=14))
        self.assertFalse(self.receipt(state, "complete", 1, frame=14))
        self.assertEqual(state.active_context_id, active)
        self.assertEqual(state.memory.active()["id"], active)
        self.assertEqual([r["answer"] for r in state.memory.get(origin)["recent"]],
                         ["First turn", "Second turn"])
        self.assertEqual(list(state.completed), [])
        self.assertIsNone(state.visible)

    async def test_edit_calculation_restored_from_original_verified_receipt(self):
        voice = self.connection()
        state = voice.state
        await self.say(voice, "Explain Ohm's law.")
        request = {"operation": "calculate", "target": "I",
                   "variables": {"V": {"value": 12, "unit": "volt"}, "R": {"value": 4, "unit": "ohm"}},
                   "relation": {"op": "divide", "args": ["V", "R"]}}
        clause = state.new_clause(state.turn, "3 A", calculation={**calculate(request), "request": request})
        clause.sent_samples = 4
        clause.end_sent = True
        self.assertTrue(self.receipt(state, "start", 1))
        self.assertTrue(self.receipt(state, "complete", 1, frame=14))
        await self.say(voice, "Now explain binary search.")
        await self.say(voice, "Return to Ohm's law.")
        await self.say(voice, "Change resistance to 6 ohms.")
        self.assertEqual(voice.speak_local.await_args.kwargs["calculation"]["value"], 2)

class ContextRecoverySocketTests(unittest.TestCase):
    @contextmanager
    def open_voice(self, questions):
        from fastapi.testclient import TestClient
        from test_websocket import Recognition, Speech, until

        capture = []
        original = app.VoiceConnection

        class RecordingVoice(original):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                capture.append(self)

            async def stream_tutor(self, turn, lang, config):
                await self.speak_local(turn, lang, "Fixture explanation.")

            async def request_json(self, turn, config, instruction, content, route, **kwargs):
                if route != "viva.question":
                    raise AssertionError(route)
                return {
                    "topic": "Circuits", "prompt": "What is the current?", "rubric": "3 amperes",
                    "hint": "Use Ohm's law.",
                    "numeric_request": {"operation": "calculate", "target": "I", "output_unit": "ampere",
                                        "variables": {"V": {"value": 12, "unit": "volt"},
                                                      "R": {"value": 4, "unit": "ohm"}},
                                        "relation": {"op": "divide", "args": ["V", "R"]}},
                }

        headers = {"origin": "http://localhost", "host": "localhost"}
        with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1", "AAROH_RAG_MODE": "off",
                                     "SARVAM_API_KEY": "fixture", "CHAT_PROVIDER": "sarvam",
                                     "CHAT_FALLBACK_PROVIDER": ""}), \
                patch.object(app, "VoiceConnection", RecordingVoice), \
                patch.object(app, "recognition_factory", lambda _: Recognition(questions=iter(questions))), \
                patch.object(app, "speech_factory", lambda _: Speech()):
            with TestClient(app.app, base_url="http://localhost") as client, \
                    client.websocket_connect("/voice", headers=headers) as socket:
                ready = until(socket, "ready")
                self.assertTrue(ready["features"]["context_v1"])
                yield socket, ready["session"], capture[0]

    def hear(self, socket, session, turn, *, complete=True):
        from test_websocket import until, utterance

        utterance(socket, turn)
        packet = until(socket, "playback.end", turn=turn)
        receipt = {"session": session, "turn": turn, "clause": packet["clause"],
                   "samples": packet["samples"]}
        socket.send_json({**receipt, "event": "playback.start", "frame": 10})
        if complete:
            socket.send_json({**receipt, "event": "playback.complete", "frame": 14})
        return receipt

    def snapshot(self, socket, *, existing=False):
        from test_websocket import until

        if not existing:
            socket.send_json({"event": "snapshot"})
        return until(socket, "snapshot")["state"]

    def test_socket_clarification_natural_reply_after_spoken_language_change(self):
        with self.open_voice(["Explain bias.", "In Marathi.", "electronics"]) as (socket, session, voice):
            self.hear(socket, session, 1)
            self.hear(socket, session, 2)
            during = self.snapshot(socket)
            self.assertIsNone(during["context"]["active_id"])
            self.assertEqual(during["context"]["language"], "mr-IN")
            self.hear(socket, session, 3)
            after = self.snapshot(socket)
            self.assertEqual(after["context"]["threads"][0]["domain"], "circuits")
            self.assertEqual(after["completed"][-1]["question"], "Explain bias.")

    def test_socket_binary_array_examples_keep_the_same_topic(self):
        with self.open_voice(["Explain binary search.", "Binary search in [1, 4, 9] for 9.",
                              "Binary search in [1, 4, 9] for 1."]) as (socket, session, voice):
            self.hear(socket, session, 1)
            thread = self.snapshot(socket)["context"]["active_id"]
            for turn in (2, 3):
                self.hear(socket, session, turn)
                view = self.snapshot(socket)
                self.assertEqual(view["context"]["active_id"], thread)
                self.assertEqual(len(view["context"]["threads"]), 1)
                self.assertEqual(view["visible"]["type"], "array")

    def test_socket_program_language_return_restores_code(self):
        from test_websocket import utterance

        questions = ["Bubble sort in C++.", "Now explain binary search.",
                     "Binary search in Python.", "Explain Kirchhoff's law.", "Return to the Python program."]
        with self.open_voice(questions) as (socket, session, voice):
            for turn in (1, 2, 3):
                self.hear(socket, session, turn)
            python = self.snapshot(socket)
            version = voice.state.code_version
            self.hear(socket, session, 4)
            utterance(socket, 5)
            restored = self.snapshot(socket, existing=True)
            self.assertEqual(restored["context"]["active_id"], python["context"]["active_id"])
            self.assertEqual(restored["visible"], python["visible"])
            self.assertEqual(voice.state.programming_language, "python")
            self.assertEqual(voice.state.code_version, version)

    def test_socket_viva_question_survives_new_subject_and_resumes(self):
        from test_websocket import utterance

        questions = ["Explain Kirchhoff's law.", "start viva", "next question",
                     "Now explain binary search.", "Back to Kirchhoff.", "3 amperes."]
        with self.open_voice(questions) as (socket, session, voice):
            for turn in (1, 2, 3):
                self.hear(socket, session, turn)
            before = self.snapshot(socket)
            question_id = before["viva"]["active_question"]
            self.assertTrue(question_id)
            self.hear(socket, session, 4)
            self.assertEqual(self.snapshot(socket)["mode"], "tutor")
            utterance(socket, 5)
            resumed = self.snapshot(socket, existing=True)
            self.assertEqual(resumed["mode"], "viva")
            self.assertEqual(resumed["viva"]["active_question"], question_id)
            self.assertEqual(resumed["viva"]["history"][0]["attempts"], [])
            self.hear(socket, session, 6)
            answered = self.snapshot(socket)
            self.assertEqual(answered["viva"]["counts"]["independent"], 1)

    def test_socket_late_receipt_updates_inactive_memory_before_selection(self):
        questions = ["Explain Kirchhoff's law.", "Now explain binary search."]
        with self.open_voice(questions) as (socket, session, voice):
            receipt = self.hear(socket, session, 1, complete=False)
            first = self.snapshot(socket)["context"]["active_id"]
            self.hear(socket, session, 2)
            second = self.snapshot(socket)["context"]["active_id"]
            socket.send_json({**receipt, "event": "playback.complete", "frame": 14})
            socket.send_json({**receipt, "event": "playback.complete", "frame": 14})
            after = self.snapshot(socket)
            self.assertEqual(after["context"]["active_id"], second)
            self.assertEqual([row["turn"] for row in after["completed"]], [2])
            self.assertEqual(voice.state.memory.get(first)["recent"], [
                {"question": "Explain Kirchhoff's law.", "answer": "Fixture explanation."},
            ])
