import asyncio
import json
import os
from copy import deepcopy
from threading import Event
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app
from contracts import ContextSelect, PlaybackReceipt, parse_client
from visual_state import SearchCursor


class MemoryDouble:
    def __init__(self, max_threads):
        self.limit = max_threads
        self.revision = 0
        self.active_id = None
        self.threads = {}

    def active(self):
        return self.get(self.active_id)

    def get(self, thread_id):
        return deepcopy(self.threads.get(thread_id))

    def create(self, domain=None, label=None):
        thread_id = f"topic-{self.revision}"
        self.threads[thread_id] = {"id": thread_id, "label": label, "domain": domain}
        if len(self.threads) > self.limit:
            del self.threads[next(iter(self.threads))]
        return self.select(thread_id)

    def select(self, thread_id):
        if thread_id not in self.threads:
            raise ValueError("Unknown thread")
        self.active_id = thread_id
        self.revision += 1
        return self.active()

    def update(self, thread_id, **fields):
        self.revision += 1
        self.threads[thread_id].update(deepcopy(fields))
        return self.get(thread_id)

    def public_snapshot(self):
        return {"revision": self.revision, "active_id": self.active_id, "threads": [
            {key: thread[key] for key in ("id", "domain", "label")} for thread in self.threads.values()
        ]}

    def reset(self):
        self.revision += 1
        self.active_id = None
        self.threads.clear()


def resolve(text, memory, *, language, mode):
    if text == "ambiguous problem":
        return {"action": "clarify", "choices": ["Circuits", "Programming"]}
    if text.startswith("Explain "):
        return {"action": "new", "domain": "circuits" if "Kirchhoff" in text else "programming", "query": text}
    return {"action": "continue", "query": text}


def build(memory, decision, *, retrieval):
    return {"query": decision["query"], "thread_id": decision.get("thread_id"),
            "current_code": (memory.active() or {}).get("current_code"), "retrieval": retrieval}


API = (MemoryDouble, resolve, build)


def receipt(state, event, turn, clause=1):
    return state.receipt(PlaybackReceipt(event=f"playback.{event}", session=state.id,
                                        turn=turn, clause=clause, frame=4, offset=0, samples=4))


class ClassroomContextTests(unittest.IsolatedAsyncioTestCase):
    def voice(self):
        connection = app.VoiceConnection(None, {}, None, context_api=API)
        connection.stream_tutor = AsyncMock()
        connection.speak_local = AsyncMock()
        return connection

    async def say(self, connection, text, lang="en-IN"):
        state = connection.state
        state.start_turn(state.turn + 1)
        state.question = text
        state.recognition = "idle"
        await connection.respond(state.turn, lang)

    async def test_restore_context_isolation_and_eviction(self):
        voice, other = self.voice(), self.voice()
        state = voice.state
        await self.say(voice, "Explain Kirchhoff")
        first = state.active_context_id
        state.formula = "I_in = I_1 + I_2"
        state.variables = {"I_1": {"value": 2, "unit": "ampere"}}
        state.viva = {"id": "1:1", "hint_pending": False}
        state.mode = "viva"
        state.create_lesson(domain="circuits", label="Second problem")
        second = state.active_context_id
        self.assertIsNone(state.formula)
        self.assertIsNone(state.viva)
        self.assertIsNone(other.state.memory.active())
        state.select_lesson(first)
        self.assertEqual(state.variables["I_1"]["unit"], "ampere")
        self.assertEqual(state.formula, "I_in = I_1 + I_2")
        self.assertEqual(state.mode, "viva")
        self.assertEqual(state.viva["id"], "1:1")
        state.select_lesson(second)
        for number in range(20):
            state.create_lesson(domain="circuits", label=f"Circuit {number}")
        self.assertEqual(len(state.memory.public_snapshot()["threads"]), 6)
        self.assertLessEqual(len(state.lesson_states), 6)
        await state.close()
        self.assertEqual(state.memory.public_snapshot()["threads"], [])

    async def test_language_preference_and_verified_example(self):
        voice = self.voice()
        state = voice.state
        await self.say(voice, "Explain Kirchhoff's law")
        first = state.active_context_id
        for text in ("In Hindi", "Theek", "Give me an example"):
            await self.say(voice, text)
        self.assertEqual(voice.stream_tutor.await_count, 3)
        self.assertEqual(voice.stream_tutor.await_args.args[1], "hi-IN")
        await self.say(voice, "Mala Marathit sang")
        self.assertEqual(voice.stream_tutor.await_args.args[1], "mr-IN")
        await self.say(voice, "Now give me a numerical example in English")
        self.assertEqual((state.active_context_id, state.preference), (first, "en-IN"))
        args, kwargs = voice.speak_local.await_args
        self.assertIn("5 A", args[2])
        self.assertEqual(kwargs["calculation"]["value"], 3)
        self.assertEqual(kwargs["calculation"]["unit"], "ampere")
        self.assertIsNone(state.calculation)

    async def test_code_restore_and_exact_artifact(self):
        voice = self.voice()
        state = voice.state
        await self.say(voice, "Explain binary search")
        for text, expected in [("Write it in Python", "def binary_search"), ("Change it to C++", "#include")]:
            await self.say(voice, text)
            scene = voice.speak_local.await_args.kwargs["scene"]
            self.assertTrue(scene["lines"][0].startswith(expected))
            clause = state.new_clause(state.turn, "Code", scene=scene)
            clause.sent_samples = 4
            self.assertTrue(receipt(state, "start", state.turn))
        self.assertEqual(state.code_version, 2)
        await self.say(voice, "Return to previous code")
        self.assertEqual(voice.speak_local.await_args.kwargs["scene"]["lines"], state.previous_code["lines"])
        voice.explain_code = AsyncMock()
        await self.say(voice, "Explain line 4")
        voice.explain_code.assert_awaited_once_with(state.turn, "en-IN", 4)
        self.assertEqual(state.current_code["lines"][0], "#include <vector>")

    async def test_late_receipt_is_bound_to_original_topic(self):
        voice = self.voice()
        state = voice.state
        await self.say(voice, "Explain Kirchhoff")
        first = state.active_context_id
        clause = state.new_clause(1, "Delivered", formula="I_in = I_1 + I_2",
                                  viva_question={"prompt": "Private"})
        clause.sent_samples = 4
        clause.end_sent = True
        self.assertTrue(receipt(state, "start", 1))
        await self.say(voice, "Explain binary search")
        self.assertTrue(receipt(state, "complete", 1))
        self.assertFalse(receipt(state, "complete", 1))
        self.assertEqual(list(state.completed), [])
        self.assertIsNone(state.viva)
        self.assertIsNone(state.formula)
        state.select_lesson(first)
        self.assertEqual([row["text"] for row in state.completed], ["Delivered"])
        self.assertIsNone(state.viva)

    async def test_vocabulary_and_context_change_are_independent(self):
        voice = self.voice()
        state = voice.state
        state.create_lesson(domain="programming", label="Search")
        first = state.active_context_id
        state.visual_cursor = SearchCursor.start([1, 2, 3], 3)
        state.create_lesson(domain="circuits", label="Current")
        self.assertEqual(state.begin_terms(["voltage"], 4, "Vocabulary hints"), 4)
        state.select_lesson(first)
        self.assertFalse(state.confirm_terms(3))
        self.assertTrue(state.confirm_terms(4))
        self.assertEqual(state.topic, "Search")
        self.assertEqual(state.visual_cursor.target, 3)
        self.assertEqual(state.terms, ["voltage"])

    async def test_switch_errors_and_no_synthetic_turn(self):
        voice = self.voice()
        state = voice.state
        state.create_lesson(label="First")
        first = state.active_context_id
        state.create_lesson(label="Second")
        revision = state.public_context()["revision"]
        switch = ContextSelect(event="context.select", session=state.id, turn=0,
                               context_revision=revision, thread_id=first)
        state.recognition = "speaking"
        voice.control_event(switch)
        self.assertEqual(voice.control[-2]["code"], "context_busy")
        self.assertEqual(voice.control[-1]["turn"], 0)
        self.assertEqual(voice.control[-1]["state"]["context"]["v"], 1)
        state.recognition = "idle"
        voice.control_event(switch)
        self.assertEqual(state.active_context_id, first)
        self.assertEqual(state.turn, 0)
        self.assertEqual(voice.control[-1]["kind"], "snapshot")
        self.assertFalse(voice.media)
        voice.control_event(switch)
        self.assertEqual(voice.control[-2]["code"], "context_stale")
        for invalid in ({"context_revision": "1"}, {"thread_id": "bad id"}, {"session": None}):
            with self.assertRaises(ValueError):
                parse_client(json.dumps({**switch.model_dump(), **invalid}))

    async def test_clarify_and_reset_cleanup(self):
        voice = self.voice()
        await self.say(voice, "Explain Kirchhoff")
        first = voice.state.active_context_id
        await self.say(voice, "ambiguous problem")
        self.assertEqual(voice.state.active_context_id, first)
        self.assertEqual(voice.state.pending_clarification, ("Circuits", "Programming"))
        self.assertEqual(voice.stream_tutor.await_count, 1)
        await self.say(voice, "reset session")
        self.assertIsNone(voice.state.active_context_id)
        self.assertEqual(voice.state.memory.public_snapshot()["threads"], [])
        self.assertIsNone(voice.state.pending_clarification)

    async def test_retrieval_reuses_one_frozen_context(self):
        voice = self.voice()
        state = voice.state
        state.start_turn(1)
        state.question = "Capacitance"
        state.create_lesson(domain="circuits", label="Capacitor")
        response = {
            "v": 1, "status": "resolved", "domain": "circuits", "sense": "capacitance",
            "hits": [{"card_id": "c.capacitance.v1", "domain": "circuits", "sense": "capacitance",
                      "text": "Capacitance is charge per unit voltage.", "source_id": "ref",
                      "source_label": "Capacitors", "source_url": None}],
            "choices": [], "method": "lexical", "corpus_version": "fixture-1",
        }
        with patch.dict(os.environ, {"AAROH_RAG_MODE": "lexical"}), patch.object(app, "retrieve_optional", return_value=response) as fetch:
            await voice.prepare_context(1, "mr-IN", {"explicit_domain": "circuits"}, allow_retrieval=True)
            response["hits"][0]["source_label"] = "Changed"
            await voice.prepare_context(1, "mr-IN", None, allow_retrieval=True)
        fetch.assert_called_once_with({"v": 1, "query": "Capacitance", "language": "mr-IN", "domain_hint": "circuits",
                                      "explicit_domain": "circuits", "recent_concepts": [], "limit": 2})
        self.assertEqual(json.loads(state.turn_context_json)["retrieval"]["hits"][0]["source_label"], "Capacitors")
        self.assertEqual(state.public_context()["sources"], [])
        clause = state.new_clause(1, "Reviewed response")
        clause.sent_samples = 4
        self.assertTrue(receipt(state, "start", 1))
        self.assertEqual(state.public_context()["sources"], [
            {"source_id": "ref", "source_label": "Capacitors", "source_url": None},
        ])

    async def test_retrieval_timeout_and_cancellation(self):
        voice = self.voice()
        state = voice.state
        state.start_turn(1)
        state.create_lesson(domain="circuits", label="Capacitor")
        release = Event()
        started = Event()

        def slow(request):
            started.set()
            release.wait(2)
            return {"status": "resolved"}

        try:
            with patch.dict(os.environ, {"AAROH_RAG_MODE": "hybrid"}), patch.object(app, "retrieve_optional", side_effect=slow):
                with patch.object(app, "RAG_TIMEOUT", .01):
                    status = await voice.prepare_context(1, "en-IN", None, allow_retrieval=True)
                self.assertEqual(status, "unavailable")
                state.start_turn(2)
                task = state.register(voice.prepare_context(2, "en-IN", None, allow_retrieval=True))
                await asyncio.sleep(0)
                state.start_turn(3)
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue(started.is_set())
                self.assertIsNone(state.turn_context_json)
        finally:
            release.set()

    async def test_missing_retrieval_and_context_are_optional(self):
        with patch.dict("sys.modules", {"stem_rag": None, "topic_memory": None}), patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1"}):
            self.assertIsNone(app.retrieve_optional({}))
            self.assertIsNone(app.context_services())
            self.assertNotIn("context", app.VoiceConnection(None, {}, None).state.snapshot())


class StartupSmokeTests(unittest.TestCase):
    def test_health_and_missing_credentials_with_both_flags(self):
        for enabled in ("0", "1"):
            with self.subTest(enabled=enabled), patch.dict(os.environ, {"SARVAM_API_KEY": "", "AAROH_CONTEXT_V1": enabled}):
                with TestClient(app.app) as client:
                    self.assertEqual(client.get("/health").status_code, 200)
                    response = client.get("/ready")
                    self.assertEqual(response.status_code, 503)
                    self.assertFalse(response.json()["live_provider_verified"])
                    with client.websocket_connect("/voice", headers={"host": "localhost", "origin": "http://localhost"}) as ws:
                        self.assertEqual(ws.receive_json()["code"], "missing_credentials")

class ContextWebSocketTests(unittest.TestCase):
    def test_two_sockets_publish_only_their_own_context(self):
        from test_websocket import Recognition, Speech, until, utterance

        recognizers = iter([
            Recognition(questions=iter(["Explain Kirchhoff", "Explain binary search"])),
            Recognition(questions=iter(["Explain graphs"])),
        ])

        async def answer(connection, turn, lang, config):
            await connection.speak_local(turn, lang, "Mock explanation")

        def ask(socket, session, turn):
            utterance(socket, turn)
            end = until(socket, "playback.end")
            mark = {"session": session, "turn": turn, "clause": end["clause"], "frame": 40}
            socket.send_json({**mark, "event": "playback.start"})
            socket.send_json({**mark, "event": "playback.complete", "samples": end["samples"]})
            socket.send_json({"event": "snapshot", "session": session})
            return until(socket, "snapshot")["state"]["context"]

        headers = {"origin": "http://localhost", "host": "localhost"}
        with patch.dict(os.environ, {"SARVAM_API_KEY": "test-only", "CHAT_PROVIDER": "sarvam",
                                     "CHAT_FALLBACK_PROVIDER": "", "AAROH_RAG_MODE": "off"}), \
                patch.object(app, "context_services", return_value=API), \
                patch.object(app, "recognition_factory", side_effect=lambda headers: next(recognizers)), \
                patch.object(app, "speech_factory", return_value=Speech()), \
                patch.object(app.VoiceConnection, "stream_tutor", answer):
            with TestClient(app.app, base_url="http://localhost") as client, \
                    client.websocket_connect("/voice", headers=headers) as left, \
                    client.websocket_connect("/voice", headers=headers) as right:
                left_ready, right_ready = until(left, "ready"), until(right, "ready")
                self.assertTrue(left_ready["features"]["context_v1"])
                left_session, right_session = left_ready["session"], right_ready["session"]
                self.assertNotEqual(left_session, right_session)
                first = ask(left, left_session, 1)
                other = ask(right, right_session, 1)
                latest = ask(left, left_session, 2)
                self.assertNotEqual(first["active_id"], latest["active_id"])
                self.assertEqual([item["label"] for item in other["threads"]], ["Explain graphs"])
                switch = {"event": "context.select", "session": left_session, "turn": 2,
                          "thread_id": first["active_id"], "context_revision": latest["revision"]}
                right.send_json(switch)
                right.send_json({"event": "snapshot"})
                self.assertEqual(until(right, "snapshot")["state"]["context"], other)
                left.send_json(switch)
                switched = until(left, "snapshot")
                self.assertEqual(switched["turn"], 2)
                self.assertEqual(switched["state"]["context"]["active_id"], first["active_id"])
                self.assertEqual(switched["state"]["completed"][0]["turn"], 1)

class RealMemoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1", "AAROH_RAG_MODE": "off"}):
            self.voice = app.VoiceConnection(None, {}, None)
        self.state = self.voice.state
        self.voice.stream_tutor = AsyncMock()
        self.voice.speak_local = AsyncMock()

    async def say(self, text, language="en-IN"):
        state = self.state
        state.start_turn(state.turn + 1)
        state.recognition = "idle"
        state.question = text
        with patch.dict(os.environ, {"CHAT_PROVIDER": "sarvam", "CHAT_FALLBACK_PROVIDER": ""}):
            await self.voice.respond(state.turn, language)

    def deliver(self, *, complete=True):
        state = self.state
        args, details = self.voice.speak_local.await_args
        clause = state.new_clause(state.turn, args[2], **details)
        clause.sent_samples = 4
        clause.end_sent = True
        self.assertTrue(receipt(state, "start", state.turn))
        if complete:
            self.assertTrue(receipt(state, "complete", state.turn))
        return clause

    async def test_topic_switch_code_and_quantity_with_real_router(self):
        state = self.state
        self.assertEqual(type(state.memory).__module__, "topic_memory")
        await self.say("Explain Kirchhoff's law")
        circuit = state.active_context_id
        await self.say("In Hindi")
        await self.say("Theek")
        await self.say("Now give me a numerical example in English")
        self.deliver()
        self.assertEqual(state.variables["I_1"], {"value": 2, "unit": "ampere"})

        await self.say("Binary search in Python")
        program = state.active_context_id
        self.assertNotEqual(circuit, program)
        displayed = self.deliver(complete=False).scene["lines"]
        self.assertEqual(state.memory.get(program)["current_code"]["lines"], displayed)
        self.assertEqual(state.memory.get(program)["recent"], [])
        self.assertEqual(state.memory.get(circuit)["recent"][0]["answer"],
                         state.lesson_states[circuit]["completed"][0]["text"])

        await self.say("Back to Kirchhoff. What was the current if 6 coulombs passed in 2 seconds?")
        self.assertEqual(state.active_context_id, circuit)
        self.assertEqual(self.deliver().calculation["value"], 3)
        self.assertEqual(state.variables["Q"]["unit"], "coulomb")
        self.assertIsNone(state.current_code)

        self.voice.explain_code = AsyncMock()
        await self.say("Back to binary search, explain line 4 in Hindi")
        self.assertEqual(state.active_context_id, program)
        self.assertEqual(state.current_code["lines"], displayed)
        self.voice.explain_code.assert_awaited_once_with(state.turn, "hi-IN", 4)
        self.assertEqual(state.preference, "hi-IN")

    async def test_cold_ambiguity_and_chosen_sense(self):
        await self.say("What is a node?")
        self.assertIsNone(self.state.active_context_id)
        self.assertTrue(self.state.pending_clarification)
        self.voice.stream_tutor.assert_not_awaited()
        await self.say("Graph")
        self.assertEqual(self.state.memory.active()["domain"], "graph")
        self.assertEqual(self.state.last_question, "What is a node?")

    async def test_same_subject_problems_and_viva_grade_remain_independent(self):
        state = self.state
        await self.say("Explain Kirchhoff's law")
        first = state.active_context_id
        state.set_mode("viva")
        state.open_question({"topic": "Kirchhoff", "prompt": "How much current?",
                             "expected": {"value": 3, "unit": "ampere"}}, state.turn, 1)
        state.create_lesson(domain="circuits", label="Second circuit")
        second = state.active_context_id
        self.assertNotEqual(first, second)
        self.assertIsNone(state.viva)
        self.assertEqual(state.memory.get(first)["learning_ref"]["status"], "pending")
        state.select_lesson(first)
        self.voice.learning_reply = AsyncMock(side_effect=lambda *args, **kwargs:
                                              state.record_answer("3 A", "correct", "fixture"))
        await self.say("3 A")
        self.assertEqual(state.viva["status"], "independent")
        self.assertIsNone(state.record_answer("3 A", "correct", "fixture"))
        self.assertNotIn("expected", state.public_viva()["history"][0])
        state.select_lesson(second)
        self.assertEqual(state.public_viva()["history"], [])

    async def test_translation_retains_preference_and_original_code(self):
        state = self.state
        await self.say("Binary search in Python")
        code = self.deliver().scene
        await self.say("In Hindi")
        await self.say("Translate that into Marathi")
        self.assertEqual(self.voice.stream_tutor.await_args.args[1], "mr-IN")
        self.assertEqual(state.preference, "hi-IN")
        self.assertEqual(state.current_code, code)
        await self.say("Give time complexity")
        self.assertEqual(self.voice.stream_tutor.await_args.args[1], "hi-IN")
        self.assertEqual(state.active_context_id, state.memory.active()["id"])

class RetrievalContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_hybrid_request_can_return_lexical_clarification_and_resolve_next_turn(self):
        from types import SimpleNamespace

        voice = app.VoiceConnection(None, {}, None, context_api=API)
        voice.speak_local = AsyncMock()
        voice.stream_tutor = AsyncMock()
        state = voice.state
        ambiguous = {"v": 1, "status": "clarify", "domain": None, "sense": None, "hits": [],
                     "choices": [{"domain": "circuits", "sense": "junction", "label": "Circuit junction"},
                                 {"domain": "graph", "sense": "vertex", "label": "Graph vertex"}],
                     "method": "lexical", "corpus_version": "fixture-1"}
        miss = {**ambiguous, "status": "miss", "choices": []}
        fake_retriever = SimpleNamespace(retrieve=unittest.mock.Mock(side_effect=[ambiguous, miss]))
        with patch.dict("sys.modules", {"stem_rag": fake_retriever}), \
                patch.dict(os.environ, {"AAROH_RAG_MODE": "hybrid", "CHAT_PROVIDER": "sarvam",
                                        "CHAT_FALLBACK_PROVIDER": ""}):
            for turn, text in enumerate(("What is a node?", "Graph vertex"), 1):
                state.start_turn(turn)
                state.recognition = "idle"
                state.question = text
                await voice.respond(turn, "en-IN")
        self.assertIn("Graph vertex", voice.speak_local.await_args.args[2])
        voice.stream_tutor.assert_awaited_once()
        self.assertEqual(fake_retriever.retrieve.call_args.args[0]["query"], "What is a node?")
        self.assertEqual(fake_retriever.retrieve.call_args.args[0]["explicit_domain"], "graph")

    async def test_optional_warmup_runs_on_worker(self):
        from threading import get_ident
        from types import SimpleNamespace

        event_loop_id = get_ident()
        called = []
        fake = SimpleNamespace(warmup=lambda: called.append(get_ident()) or {
            "method": "lexical", "corpus_version": "fixture-1",
        })
        with patch.dict("sys.modules", {"stem_rag": fake}):
            await app.warm_retrieval()
        self.assertEqual(len(called), 1)
        self.assertNotEqual(called[0], event_loop_id)

    def test_rag_rejects_unsafe_sources_or_unreviewed_shape(self):
        from contracts import RetrievalResult, ReviewedSource

        for url in ("javascript:alert(1)", "http://example.com", "https://user@example.com"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                ReviewedSource.model_validate({"source_id": "card", "source_label": "Card", "source_url": url})
        with self.assertRaises(ValueError):
            RetrievalResult.model_validate({"v": 1, "status": "resolved", "domain": "graph",
                                            "sense": "vertex", "hits": [], "choices": [],
                                            "method": "lexical", "corpus_version": "fixture-1"})
