import asyncio
import importlib.util
import json
import unittest
from contextlib import aclosing
from functools import partial
from unittest.mock import patch

from learning import start_viva
from providers.chat import ChatProvider
from providers.core import CoreChat, CoreRecognition, CoreSpeech, grade_viva_record
from providers.core import learning_snapshot, visual_command, viva_question_payload
from providers.tts import BulbulTTS
from test_stt import FakeSocket as STTSocket
from test_tutor_pipeline import FakeHTTP, FakeSocket
from tutor import tutor


class ProviderProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_recognition_keeps_core_mic_loop_free_and_forwards_verified_ack(self):
        socket = STTSocket()

        async def connect(*args, **kwargs):
            return socket

        provider = CoreRecognition({"Api-Subscription-Key": "fake"}, connector=connect)
        self.addAsyncCleanup(provider.close)
        await provider.connect()
        async with aclosing(provider.events()) as events:
            self.assertEqual((await anext(events))["event"], "session.begin")
            await provider.update_terms(["impedance"], session="learner-session", turn=4, revision=2)
            self.assertEqual(await asyncio.wait_for(socket.sent.get(), 1),
                             {"event": "config.update", "keyterms": ["impedance"]})
            next_event = asyncio.create_task(anext(events))
            await provider.send_start()
            await provider.send_pcm(b"\x01\x00")
            await provider.ping()
            await provider.send_end()
            self.assertEqual([socket.sent.get_nowait() for _ in range(4)],
                             [{"event": "speech_start"}, b"\x01\x00", {"event": "ping"},
                              {"event": "speech_end"}])
            self.assertFalse(next_event.done())
            socket.emit("config.updated", applied=["keyterms"])
            self.assertEqual(await asyncio.wait_for(next_event, 1),
                             {"event": "config.updated", "applied": ["keyterms"], "vocabulary": {
                                 "session": "learner-session", "turn": 4, "revision": 2,
                                 "status": "applied", "terms": ["impedance"],
                             }})
            raw_final = "  impedance काय? ₹  "
            socket.emit("transcript.final", utterance_idx=0, text=raw_final, language="mr-IN")
            result = await asyncio.wait_for(anext(events), 1)
            self.assertEqual(result["utterance_id"], "1:0")
            self.assertEqual(result["language"], "mr-IN")
            self.assertEqual(result["text"], raw_final)
            self.assertNotIn("turn", result)

    async def test_unverified_vocabulary_is_never_reported_as_applied(self):
        for raw, status in (({"event": "config.updated", "applied": []}, "unsupported"),
                            ({"event": "error", "code": "invalid_config", "is_fatal": False}, "rejected"),
                            (None, "timeout")):
            with self.subTest(status=status):
                socket = STTSocket()

                async def connect(*args, **kwargs):
                    return socket

                provider = CoreRecognition({"Api-Subscription-Key": "fake"}, connector=connect,
                                           config_timeout=0.06)
                self.addAsyncCleanup(provider.close)
                await provider.connect()
                async with aclosing(provider.events()) as events:
                    await anext(events)
                    await provider.update_terms(["bandwidth"], session="s1", turn=2, revision=3)
                    await asyncio.wait_for(socket.sent.get(), 1)
                    socket.emit("config.updated", applied=["keyterms"])
                    self.assertEqual((await asyncio.wait_for(anext(events), 1))["vocabulary"]["terms"],
                                     ["bandwidth"])
                    await provider.update_terms([], session="s1", turn=3, revision=4)
                    await asyncio.wait_for(socket.sent.get(), 1)
                    if raw is not None:
                        socket.emit(raw["event"], **{key: value for key, value in raw.items() if key != "event"})
                    result = await asyncio.wait_for(anext(events), 1)
                    self.assertEqual(result["event"], "error")
                    self.assertEqual(result["vocabulary"], {
                        "session": "s1", "turn": 3, "revision": 4, "status": status, "terms": None,
                    })
                    self.assertEqual(provider.stt.confirmed_terms, ("bandwidth",))

    async def test_confirmed_empty_vocabulary_is_distinct_from_failure(self):
        socket = STTSocket()

        async def connect(*args, **kwargs):
            return socket

        provider = CoreRecognition({"Api-Subscription-Key": "fake"}, connector=connect)
        self.addAsyncCleanup(provider.close)
        await provider.connect()
        async with aclosing(provider.events()) as events:
            await anext(events)
            await provider.update_terms([], revision=1)
            await asyncio.wait_for(socket.sent.get(), 1)
            socket.emit("config.updated", applied=["keyterms"])
            result = await asyncio.wait_for(anext(events), 1)
            self.assertEqual(result["vocabulary"], {"session": None, "turn": None, "revision": 1,
                                                    "status": "applied", "terms": []})

    async def test_core_chat_budget_deltas_and_usage_shape(self):
        http = FakeHTTP()
        http.sarvam("Potential difference")
        http.packet({"choices": [], "usage": {"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11}})
        http.finish()
        chat = CoreChat(http, {"Api-Subscription-Key": "fake"}, ("sarvam", "sarvam-105b-conversations", "", None))
        messages = [{"role": "system", "content": "Speak Hindi"}, {"role": "user", "content": "Voltage?"}]
        self.assertEqual([text async for text in chat.stream_response(messages, 160)], ["Potential difference"])
        self.assertEqual(http.request[2]["json"]["max_tokens"], 160)
        self.assertEqual(chat.get_usage(), {"input_tokens": 8, "output_tokens": 3, "total_tokens": 11})
        await chat.cancel()

    async def test_core_speech_pace_and_flush(self):
        socket = FakeSocket()
        speech = CoreSpeech({"Api-Subscription-Key": "fake"}, connector=socket.connect)
        self.addAsyncCleanup(speech.close)
        await speech.connect("en-IN", 0.8)
        config = await socket.outgoing()
        self.assertEqual(config["data"]["language_code"], "en-IN")
        self.assertEqual(config["data"]["pace"], 0.8)
        socket.audio()
        socket.final()
        self.assertEqual([audio async for audio in speech.stream_audio("One volt.")], ["AQA="])
        self.assertEqual(await socket.outgoing(), {"type": "text", "data": {"text": "One volt."}})
        self.assertEqual(await socket.outgoing(), {"type": "flush"})
        await speech.cancel()
        self.assertTrue(socket.closed)

    def test_visual_bridge_preserves_math_router_fallback(self):
        self.assertEqual(visual_command("Explain binary search in 2, 5, 8 for 8", None),
                         ("binary_search", {"values": [2, 5, 8], "target": 8}))
        self.assertIsNone(visual_command("Calculate voltage for 3 ampere and 4 ohm", None))
        self.assertEqual(visual_command("why mid?", object()), ("midpoint", {}))


@unittest.skipUnless(importlib.util.find_spec("session"), "requires the detached feature/core checkout")
class ActualCoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_core_confirms_vocabulary_revision_after_provider_ack(self):
        from app import VoiceConnection

        socket = STTSocket()

        async def connect(*args, **kwargs):
            return socket

        headers = {"Api-Subscription-Key": "fake"}
        provider = CoreRecognition(headers, connector=connect)
        self.addAsyncCleanup(provider.close)
        connection = VoiceConnection(None, headers, None)
        await provider.connect()
        started = asyncio.Event()
        reader = asyncio.create_task(connection.recognition_output(provider, connection.epoch, started, {}))
        try:
            await asyncio.wait_for(started.wait(), 1)
            revision = connection.state.begin_terms(["impedance"], 1, "Circuits")
            result = await connection.send_config(provider, ["impedance"])
            await asyncio.wait_for(socket.sent.get(), 1)
            self.assertEqual(connection.state.terms, [])
            self.assertFalse(result.done())
            socket.emit("config.updated", applied=["keyterms"])
            self.assertTrue(await connection.await_config(result, connection.epoch, revision))
            ack = next(event for event in connection.control if event["kind"] == "ack")
            self.assertEqual((ack["revision"], ack["terms"], ack["topic"]), (1, ["impedance"], "Circuits"))
            self.assertEqual(ack["session"], connection.state.id)
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

    def test_receipts_activate_viva_and_hide_private_rubric(self):
        from contracts import PlaybackReceipt
        from session import Session

        state = Session()
        state.start_turn(1)
        state.topic = "Ohm's law"
        interrupted = state.new_clause(1, "Unplayed lesson", topic="Ohm's law")
        interrupted.sent_samples = 2
        self.assertEqual(learning_snapshot(state).completed_concepts, ())
        state.start_turn(2)
        learned = state.new_clause(2, "Sorted lists are required.", topic="Binary search")
        learned.sent_samples = 2
        learned.end_sent = True

        def receipt(kind, clause):
            return state.receipt(PlaybackReceipt(event=f"playback.{kind}", session=state.id,
                                                  turn=clause.turn, clause=clause.clause, frame=16))

        self.assertFalse(receipt("complete", interrupted))
        self.assertTrue(receipt("start", learned))
        self.assertTrue(receipt("complete", learned))
        snapshot = learning_snapshot(state)
        self.assertEqual(snapshot.completed_concepts, ("binary_search",))
        state.set_mode("viva")
        question = start_viva(snapshot).current
        pending = state.new_clause(2, question.prompt, viva_question=viva_question_payload(question))
        pending.sent_samples = 2
        pending.end_sent = True
        self.assertIsNone(state.viva)
        self.assertTrue(receipt("start", pending))
        self.assertTrue(receipt("complete", pending))
        state.viva["used_hint"] = True
        grade = grade_viva_record(state.viva, "sorted")
        self.assertEqual(grade.attempt.outcome, "assisted")
        public = json.dumps(state.snapshot())
        self.assertNotIn("speech_question", public)
        self.assertNotIn("rubric", public)

    async def test_core_legacy_output_gets_text_and_keeps_receipts_in_control(self):
        from app import VoiceConnection
        from contracts import PlaybackReceipt

        socket, http = FakeSocket(), FakeHTTP()
        http.sarvam("Voltage is potential difference.")
        http.finish()
        socket.audio()
        socket.final()
        headers = {"Api-Subscription-Key": "fake"}
        connection = VoiceConnection(None, headers, http)
        state = connection.state
        state.start_turn(1)
        state.question = "What is voltage?"
        run = partial(tutor, chat=ChatProvider(http, "sarvam", "fake"),
                      tts=BulbulTTS(headers, connector=socket.connect))
        with patch("app.tutor", run):
            await connection.legacy_reply(1, "en-IN")
        end = next(event for event in connection.media if event["kind"] == "playback.end")
        self.assertEqual(end["text"], "Voltage is potential difference.")
        self.assertEqual(state.history(), [])
        clause = state.clauses[end["clause"]]
        clause.sent_samples = end["samples"]
        clause.end_sent = True
        for kind in ("playback.start", "playback.complete"):
            self.assertTrue(state.receipt(PlaybackReceipt(event=kind, session=state.id, turn=1,
                                                          clause=clause.clause, frame=16)))
        self.assertEqual(state.history()[-1]["content"], end["text"])

    async def test_registered_chat_and_speech_use_core_ids_and_report_usage(self):
        from app import VoiceConnection

        headers = {"Api-Subscription-Key": "fake"}
        http, socket = FakeHTTP(), FakeSocket()
        http.sarvam("Voltage is potential difference.")
        http.packet({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13}})
        http.finish()
        socket.audio()
        socket.final()
        connection = VoiceConnection(None, headers, http)
        self.addAsyncCleanup(connection.state.close)
        state = connection.state
        state.start_turn(7)
        state.question = "What is voltage?"
        attempts = []
        config = ("sarvam", "sarvam-105b-conversations", "", None)
        chat = CoreChat(http, headers, config, session_id=state.id, turn_id=7, on_attempt=attempts.append)
        with patch("app.chat_factory", return_value=chat), patch(
            "app.speech_factory", return_value=CoreSpeech(headers, connector=socket.connect)
        ):
            await connection.stream_tutor(7, "en-IN", config)
        self.assertEqual([packet["kind"] for packet in connection.media], ["pcm", "playback.end"])
        for packet in connection.media:
            self.assertEqual((packet["session"], packet["turn"], packet["clause"]), (state.id, 7, 1))
        self.assertFalse(state.completed)
        self.assertEqual(state.usage.providers["sarvam"]["total_tokens"], 13)
        self.assertEqual(len(attempts), 1)
        self.assertEqual((attempts[0]["session_id"], attempts[0]["turn_id"], attempts[0]["status"]),
                         (state.id, 7, "ok"))

    def test_visual_adapter_leaves_trusted_calculation_to_core(self):
        from math_engine import calculate
        from router import Intent
        from visual_state import build_scene

        action, values = visual_command("binary search in 2, 5, 8 for 8", None)
        intent = Intent(action, values=values)
        self.assertEqual(build_scene({"type": intent.intent, **intent.values})["mid"], 1)
        result = calculate({"operation": "calculate", "variables": {
            "I": {"value": 3, "unit": "ampere"}, "R": {"value": 4, "unit": "ohm"},
        }, "relation": {"op": "multiply", "args": ["I", "R"]}, "target": "V", "output_unit": "volt"})
        self.assertEqual(result["value"], 12)
