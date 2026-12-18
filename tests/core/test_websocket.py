import asyncio
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app


class Recognition:
    def __init__(self, stalled=False):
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
                "event": "transcript.final", "text": "Explain flux",
                "language": "mr-IN", "utterance_id": self.count,
            })

    async def update_terms(self, terms):
        self.terms = terms
        self.incoming.put_nowait({"event": "config.updated"})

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
                mark = {"session": ready["session"], "turn": 1, "clause": pcm["clause"]}
                socket.send_json({**mark, "event": "playback.start", "frame": 100})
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
                self.assertEqual(until(socket, "pcm")["turn"], 3)
                self.assertTrue(cancelled.is_set())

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
