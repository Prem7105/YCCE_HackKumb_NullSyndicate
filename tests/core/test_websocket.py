import asyncio
import json
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app


class Recognition:
    def __init__(self, stalled=False, questions=None, applied=("keyterms",)):
        self.questions = questions
        self.applied = list(applied)
        self.incoming = asyncio.Queue()
        self.stalled = stalled
        self.closed = False
        self.terms = []
        self.count = 0

    async def connect(self):
        self.incoming.put_nowait({"event": "session.begin"})

    async def send_start(self):
        self.count += 1

    async def send_pcm(self, payload):
        pass

    async def send_end(self):
        if not self.stalled:
            self.incoming.put_nowait({
                "event": "transcript.final", "text": next(self.questions) if self.questions else "Explain flux",
                "language": "mr-IN", "utterance_id": self.count,
            })

    async def update_terms(self, terms):
        self.terms = terms
        self.incoming.put_nowait({"event": "config.updated", "applied": self.applied})

    async def ping(self):
        pass

    async def events(self):
        while True:
            yield await self.incoming.get()

    async def close(self):
        self.closed = True


def until(socket, kind, **expected):
    for _ in range(100):
        packet = socket.receive_json()
        if packet["kind"] == kind and all(packet.get(key) == value for key, value in expected.items()):
            return packet
    raise AssertionError(f"Missing {kind} {expected}")


def utterance(socket, turn):
    socket.send_json({"event": "speech_start", "turn": turn})
    socket.send_bytes(bytes(256))
    socket.send_json({"event": "speech_end", "turn": turn})


async def fake_tutor(output, headers, http, turn, lang, history):
    await output.send_json({"kind": "card", "turn": turn, "text": "Faraday"})
    await output.send_json({"kind": "pcm", "turn": turn, "audio": "AQI="})
    history.append({"role": "assistant", "content": "Magnetic flux describes the field through an area."})


class Speech:
    async def connect(self, language, pace):
        pass

    async def stream_audio(self, text):
        yield "AQI="

    async def close(self):
        pass

    async def cancel(self):
        pass


class WebSocketTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.dict("os.environ", {"CHAT_PROVIDER": "sarvam-legacy", "CHAT_FALLBACK_PROVIDER": ""}).start()
        self.client = TestClient(app.app, base_url="http://localhost")
        self.headers = {"origin": "http://localhost", "host": "localhost"}
        self.providers = []

    def factory(self, headers):
        provider = Recognition()
        self.providers.append(provider)
        return provider

    def test_missing_credentials_and_health(self):
        with patch.dict("os.environ", {"SARVAM_API_KEY": ""}):
            self.assertEqual(self.client.get("/health").status_code, 200)
            self.assertEqual(self.client.get("/ready").status_code, 503)
            self.assertEqual(self.client.get("/").status_code, 200)
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                self.assertEqual(socket.receive_json()["code"], "missing_credentials")

    def test_deployed_origin_requires_exact_https_allowlist(self):
        deployed = {"origin": "https://aaroh.example.org", "host": "internal:8000"}
        with patch.dict("os.environ", {"SARVAM_API_KEY": ""}):
            for allowlist in ("", "http://aaroh.example.org", "https://other.example.org"):
                with patch.dict("os.environ", {"AAROH_ALLOWED_ORIGINS": allowlist}):
                    with self.assertRaises(Exception):
                        with self.client.websocket_connect("/voice", headers=deployed) as socket:
                            socket.receive_json()
            with patch.dict("os.environ", {"AAROH_ALLOWED_ORIGINS": " https://aaroh.example.org/ "}):
                with self.client.websocket_connect("/voice", headers=deployed) as socket:
                    self.assertEqual(socket.receive_json()["code"], "missing_credentials")

    def test_config_update_without_keyterms_is_not_acknowledged(self):
        provider = Recognition(applied=["mode=codemix"])
        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}),              patch.object(app, "recognition_factory", lambda headers: provider):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                until(socket, "ready")
                socket.send_json({"event": "terms", "terms": ["flux"]})
                for _ in range(100):
                    packet = socket.receive_json()
                    self.assertNotEqual(packet["kind"], "ack")
                    if packet["kind"] == "error":
                        break
                self.assertEqual(packet["code"], "terms_unsupported")
                self.assertFalse(packet["fatal"])
                self.assertEqual(packet["revision"], 1)
        self.assertEqual(provider.terms, ["flux"])

    def test_documented_keyterms_value_confirms_update(self):
        provider = Recognition(applied=['keyterms=["flux"]', "mode=codemix"])
        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
             patch.object(app, "recognition_factory", lambda headers: provider):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                until(socket, "ready")
                socket.send_json({"event": "terms", "terms": ["flux"]})
                ack = until(socket, "ack")
                self.assertEqual(ack["terms"], ["flux"])
                self.assertEqual(ack["revision"], 1)

    def test_hosted_origins_are_canonical_and_fail_closed(self):
        with patch.dict("os.environ", {"AAROH_ALLOWED_ORIGINS":
                                        " https://Aaroh.example.org:443/,https://user:pass@evil.test,"
                                        "https://bad.test/path,https://bad.test?x=1"}):
            self.assertEqual(app.deployed_origins(), {"https://aaroh.example.org"})
            headers = {"origin": "https://aaroh.example.org", "host": "internal:8000"}
            with patch.dict("os.environ", {"SARVAM_API_KEY": ""}):
                with self.client.websocket_connect("/voice", headers=headers) as socket:
                    self.assertEqual(socket.receive_json()["code"], "missing_credentials")
                with patch.dict("os.environ", {"AAROH_ALLOWED_ORIGINS": "https://other.test"}):
                    with self.assertRaises(Exception):
                        with self.client.websocket_connect("/voice", headers=headers):
                            pass

    def test_voice_roundtrip_render_receipt_and_disconnect(self):
        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
             patch.object(app, "recognition_factory", self.factory), patch.object(app, "tutor", fake_tutor):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                ready = until(socket, "ready")
                socket.send_json({"event": "terms", "terms": [" flux ", "Flux"]})
                self.assertEqual(until(socket, "ack")["terms"], ["flux"])
                utterance(socket, 1)
                self.assertEqual(until(socket, "transcript.final")["lang"], "mr-IN")
                until(socket, "card")
                pcm = until(socket, "pcm")
                self.assertEqual(pcm["session"], ready["session"])
                self.assertEqual(until(socket, "playback.end")["samples"], 1)
                first_pcm = until(socket, "telemetry", event="pcm.transmitted")
                self.assertEqual(first_pcm["turn"], 1)
                self.assertGreaterEqual(first_pcm["metrics"]["backend_first_pcm_ms"], 0)
                self.assertIsNone(first_pcm["metrics"]["audible_ttfa_ms"])
                self.assertIsNone(first_pcm["metrics"]["measured_cutoff_ms"])
                self.assertIsNone(first_pcm["metrics"]["stale_rendered_frames"])
                mark = {"session": ready["session"], "turn": 1, "clause": pcm["clause"]}
                socket.send_json({**mark, "event": "playback.start", "frame": 100})
                playback = until(socket, "telemetry", event="playback.start")
                self.assertEqual(playback["metrics"]["clock"], "browser_samples")
                self.assertIsNone(playback["metrics"]["render_ttfa_ms"])
                for _ in range(2):
                    socket.send_json({**mark, "event": "playback.complete", "frame": 101})
                socket.send_json({"event": "snapshot"})
                self.assertEqual(len(until(socket, "snapshot")["state"]["completed"]), 1)
                socket.send_json({"event": "reset"})
                self.assertEqual(until(socket, "snapshot")["state"]["completed"], [])
        self.assertTrue(all(provider.closed for provider in self.providers))

    def test_rapid_interruption_rejects_pcm_from_cancelled_generation(self):
        cancelled = threading.Event()

        async def reluctant_tutor(output, headers, http, turn, lang, history):
            if turn == 1:
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    cancelled.set()
                    output.connection.emit("visual", turn=turn, clause=1,
                                           scene={"type": "formula", "title": "Stale", "expression": "Old"})
                    await output.send_json({"kind": "pcm", "audio": "AAA="})
                    return
            await fake_tutor(output, headers, http, turn, lang, history)

        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
             patch.object(app, "recognition_factory", self.factory), patch.object(app, "tutor", reluctant_tutor):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                until(socket, "ready")
                utterance(socket, 1)
                until(socket, "telemetry", event="llm.started")
                socket.send_json({"event": "speech_start", "turn": 2})
                utterance(socket, 3)
                while True:
                    packet = socket.receive_json()
                    self.assertFalse(packet["kind"] == "visual" and packet.get("turn") == 1)
                    if packet["kind"] == "pcm":
                        self.assertEqual(packet["turn"], 3)
                        break
                self.assertTrue(cancelled.is_set())

    def test_native_response_streams_before_generation_finishes_and_cuts_tts(self):
        chats = []
        first_speech_closed = threading.Event()
        first_chat_closed = threading.Event()

        class Chat:
            name = "sarvam"

            def __init__(self):
                chats.append(self)
                self.first = len(chats) == 1

            async def stream_response(self, messages, max_tokens):
                try:
                    yield "Flux describes the magnetic field through an area. "
                    if self.first:
                        await asyncio.sleep(30)
                    yield "A stronger field gives more flux."
                finally:
                    if self.first:
                        first_chat_closed.set()

            def get_usage(self):
                return {"input_tokens": 14}

        speech_connections = []

        class PausedSpeech(Speech):
            def __init__(self):
                speech_connections.append(self)
                self.first = len(speech_connections) == 1

            async def stream_audio(self, text):
                yield "AQI="
                if self.first:
                    await asyncio.sleep(30)

            async def cancel(self):
                if self.first:
                    first_speech_closed.set()

        settings = {"SARVAM_API_KEY": "test-only", "CHAT_PROVIDER": "sarvam"}
        with patch.dict("os.environ", settings), patch.object(app, "recognition_factory", self.factory), \
             patch.object(app, "speech_factory", lambda headers: PausedSpeech()), \
             patch.object(app, "chat_factory", lambda *args: Chat()):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                ready = until(socket, "ready")
                utterance(socket, 1)
                pcm = until(socket, "pcm", turn=1)
                self.assertFalse(first_chat_closed.is_set())
                socket.send_json({"event": "playback.start", "session": ready["session"],
                                  "turn": 1, "clause": pcm["clause"], "frame": 1})
                utterance(socket, 2)
                self.assertEqual(until(socket, "playback.cut")["cancelled_turn"], 1)
                self.assertEqual(until(socket, "pcm")["turn"], 2)
                self.assertTrue(first_chat_closed.wait(1))
                self.assertTrue(first_speech_closed.wait(1))
                socket.send_json({"event": "snapshot"})
                state = until(socket, "snapshot")["state"]
                self.assertEqual(state["usage"]["cancelled_calls"], 1)
                self.assertEqual(len(state["interrupted"]), 1)
                self.assertEqual(state["completed"], [])

    def test_verified_calculation_then_local_edit(self):
        questions = iter(["Calculate voltage for 2 ampere and 10 ohm", "Current half karo"])
        calls = []

        class Chat:
            name = "test"

            async def stream_response(self, messages, max_tokens):
                calls.append(messages)
                yield json.dumps({
                    "kind": "math",
                    "request": {"operation": "calculate", "target": "V",
                                "variables": {"I": {"value": 2, "unit": "ampere"},
                                              "R": {"value": 10, "unit": "ohm"}},
                                "relation": {"op": "multiply", "args": ["I", "R"]}},
                })

            def get_usage(self):
                return {"input_tokens": 40, "output_tokens": 20, "total_tokens": 60}

        def factory(headers):
            return Recognition(questions=questions)

        settings = {"SARVAM_API_KEY": "test-only", "CHAT_PROVIDER": "sarvam"}
        with patch.dict("os.environ", settings), patch.object(app, "recognition_factory", factory), \
             patch.object(app, "speech_factory", lambda headers: Speech()), \
             patch.object(app, "chat_factory", lambda *args: Chat()):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                ready = until(socket, "ready")
                utterance(socket, 1)
                scene = until(socket, "visual", turn=1)
                first = until(socket, "pcm", turn=1)
                self.assertIn("20 V", scene["scene"]["steps"][-1])
                self.assertIn("20 volt", first["text"])
                until(socket, "playback.end", turn=1)
                receipt = {"session": ready["session"], "turn": 1, "clause": first["clause"]}
                socket.send_json({**receipt, "event": "playback.start", "frame": 320})
                socket.send_json({**receipt, "event": "playback.complete", "frame": 321})
                utterance(socket, 2)
                changed = until(socket, "visual", turn=2)
                second = until(socket, "pcm", turn=2)
                self.assertIn("10 V", changed["scene"]["steps"][-1])
                self.assertIn("10 volt", second["text"])
                socket.send_json({"event": "snapshot"})
                snapshot = until(socket, "snapshot")["state"]
                self.assertEqual(snapshot["usage"]["local_bypass"], 1)
                self.assertEqual(snapshot["variables"]["V"]["value"], 20)
                self.assertEqual(len(calls), 1)

    def test_interrupted_scene_resumes_with_fresh_turn(self):
        questions = iter(["Binary search in [1, 4, 9] for 9", "Ruko, mid kaise nikala?", "Resume"])
        settings = {"SARVAM_API_KEY": "test-only", "CHAT_PROVIDER": "sarvam"}
        with patch.dict("os.environ", settings), \
             patch.object(app, "recognition_factory", lambda headers: Recognition(questions=questions)), \
             patch.object(app, "speech_factory", lambda headers: Speech()):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                ready = until(socket, "ready")
                utterance(socket, 1)
                scene = until(socket, "visual", turn=1)
                until(socket, "playback.end", turn=1)
                socket.send_json({
                    "event": "playback.start", "session": ready["session"],
                    "turn": 1, "clause": scene["clause"], "frame": 321,
                })
                utterance(socket, 2)
                midpoint = until(socket, "visual", turn=2)
                self.assertEqual(midpoint["scene"]["type"], "formula")
                until(socket, "playback.end", turn=2)
                current = {"session": ready["session"], "turn": 2, "clause": midpoint["clause"]}
                socket.send_json({**current, "event": "playback.start", "frame": 640})
                socket.send_json({**current, "event": "playback.complete", "frame": 641})
                socket.send_json({
                    "event": "playback.complete", "session": ready["session"],
                    "turn": 1, "clause": scene["clause"], "frame": 322,
                })
                utterance(socket, 3)
                resumed = until(socket, "visual", turn=3)
                self.assertEqual(resumed["scene"], scene["scene"])
                socket.send_json({"event": "snapshot"})
                snapshot = until(socket, "snapshot")["state"]
                self.assertEqual([entry["turn"] for entry in snapshot["completed"]], [2])
                self.assertEqual(len(snapshot["interrupted"]), 1)

    def test_vocab_updates_do_not_block_audio_and_fail_atomically(self):
        class ConfigDelayed(Recognition):
            async def update_terms(self, terms):
                if terms == ["failed"]:
                    return
                await super().update_terms(terms)

        def factory(headers):
            provider = ConfigDelayed()
            self.providers.append(provider)
            return provider

        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
             patch.object(app, "recognition_factory", factory), patch.object(app, "tutor", fake_tutor), \
             patch.object(app, "CONFIG_TIMEOUT", 0.3):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                until(socket, "ready")
                socket.send_json({"event": "terms", "terms": ["flux"], "topic": "Magnetism"})
                ack = until(socket, "ack")
                self.assertEqual((ack["revision"], ack["topic"]), (1, "Magnetism"))
                socket.send_json({"event": "terms", "terms": ["failed"], "topic": "Other"})
                socket.send_json({"event": "terms", "terms": ["rejected while pending"]})
                until(socket, "error", code="terms_pending")
                utterance(socket, 1)
                self.assertEqual(until(socket, "transcript.final")["turn"], 1)
                until(socket, "error", code="terms_timeout")
                until(socket, "telemetry", event="stt.connected")
                self.assertEqual(self.providers[-1].terms, ["flux"])
                socket.send_json({"event": "snapshot"})
                state = until(socket, "snapshot")["state"]
                self.assertEqual(state["keyterms"], ["flux"])
                self.assertEqual(state["vocabulary_topic"], "Magnetism")

    def test_recognition_retries_are_bounded(self):
        class Broken(Recognition):
            async def connect(self):
                raise OSError("temporary failure")

        def factory(headers):
            provider = Broken()
            self.providers.append(provider)
            return provider

        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
             patch.object(app, "recognition_factory", factory), patch.object(app, "MAX_RETRIES", 2):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                event = until(socket, "error", code="stt_unavailable")
                self.assertTrue(event["fatal"])
        self.assertEqual(len(self.providers), 3)
        self.assertTrue(all(provider.closed for provider in self.providers))

    def test_final_timeout_recovers_and_restores_terms(self):
        def factory(headers):
            provider = Recognition(stalled=not self.providers)
            self.providers.append(provider)
            return provider

        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
             patch.object(app, "recognition_factory", factory), patch.object(app, "tutor", fake_tutor), \
             patch.object(app, "FINAL_TIMEOUT", 0.05):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                until(socket, "ready")
                socket.send_json({"event": "terms", "terms": ["flux"]})
                until(socket, "ack")
                utterance(socket, 1)
                until(socket, "error", code="stt_timeout")
                until(socket, "telemetry", event="stt.connected")
                self.assertEqual(self.providers[-1].terms, ["flux"])
                utterance(socket, 2)
                self.assertEqual(until(socket, "transcript.final")["turn"], 2)


class NativeVocabularyTests(unittest.IsolatedAsyncioTestCase):
    """Core's native Saaras client sends bare keyterms and relies on config.updated.applied."""

    async def update(self, event, *, stale=False):
        connection = app.VoiceConnection(None, {}, None)
        connection.state.terms, connection.state.terms_revision = ["old"], 1
        revision = connection.state.begin_terms(["new"], 2)
        provider = Recognition()
        done = await connection.send_config(provider, ["new"], revision=revision)
        self.assertEqual(provider.terms, ["new"])
        provider.incoming.get_nowait()
        epoch = connection.epoch
        reader = asyncio.create_task(connection.recognition_output(provider, epoch, asyncio.Event(), {}))
        await provider.incoming.put(event)
        await asyncio.wait_for(asyncio.shield(done), 1)
        if stale:
            connection.epoch += 1
        accepted = await connection.await_config(done, epoch, revision)
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
        return connection, accepted, [e for e in connection.control if e["kind"] in {"ack", "error"}]

    async def test_documented_key_value_ack_confirms_revision(self):
        connection, accepted, events = await self.update(
            {"event": "config.updated", "applied": ['keyterms=["new"]', "mode=codemix"]})
        self.assertTrue(accepted)
        self.assertEqual((connection.state.terms_revision, connection.state.terms), (2, ["new"]))
        self.assertEqual([(e["kind"], e["revision"], e["terms"]) for e in events], [("ack", 2, ["new"])])
        self.assertEqual(events[0]["session"], connection.state.id)

    async def test_rejected_and_unacknowledged_updates_keep_confirmed_terms(self):
        for event, code in (({"event": "error", "code": "invalid_config", "is_fatal": False}, "terms_rejected"),
                            ({"event": "config.updated", "applied": []}, "terms_unsupported"),
                            ({"event": "config.updated", "applied": ["keyterms_extra=1"]}, "terms_unsupported")):
            with self.subTest(event=event):
                connection, accepted, events = await self.update(event)
                self.assertFalse(accepted)
                self.assertEqual((connection.state.terms_revision, connection.state.terms), (1, ["old"]))
                self.assertIsNone(connection.state.pending_terms)
                self.assertEqual([e["kind"] for e in events], ["error"])
                self.assertEqual(events[0]["code"], code)

    async def test_ack_for_replaced_stream_is_ignored(self):
        connection, accepted, events = await self.update(
            {"event": "config.updated", "applied": ["keyterms"]}, stale=True)
        self.assertFalse(accepted)
        self.assertEqual((connection.state.terms_revision, connection.state.terms), (1, ["old"]))
        self.assertEqual(events, [])
