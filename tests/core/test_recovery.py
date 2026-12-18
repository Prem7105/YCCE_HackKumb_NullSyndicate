"""Backend recovery checks using test-only provider link profiles."""
import asyncio
import unittest
from dataclasses import dataclass
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from test_websocket import Recognition, fake_tutor, until, utterance


@dataclass(frozen=True)
class LinkProfile:
    kbps: int
    extra_rtt_ms: int
    jitter_ms: int

    def transfer_delay(self, byte_count: int, packet: int) -> float:
        serialization = byte_count * 8 / (self.kbps * 1_000)
        return serialization + (self.jitter_ms / 1_000 if packet % 2 else 0)


LINK_PROFILES = (
    LinkProfile(kbps=512, extra_rtt_ms=100, jitter_ms=0),
    LinkProfile(kbps=256, extra_rtt_ms=100, jitter_ms=9),
    LinkProfile(kbps=128, extra_rtt_ms=100, jitter_ms=20),
)


class ShapedRecognition(Recognition):
    def __init__(self, profile, *, lose_final=False):
        super().__init__()
        self.profile = profile
        self.packets = 0
        self.lose_final = lose_final

    async def send_pcm(self, payload):
        self.packets += 1
        await asyncio.sleep(self.profile.transfer_delay(len(payload), self.packets))

    async def send_end(self):
        await asyncio.sleep(self.profile.extra_rtt_ms / 1_000)
        if self.lose_final:
            self.incoming.put_nowait(None)
        else:
            await super().send_end()

    async def events(self):
        async for event in super().events():
            if event is None:
                raise OSError("test link dropped")
            yield event


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app.app, base_url="http://localhost")
        self.headers = {"origin": "http://localhost", "host": "localhost"}
        self.settings = {"SARVAM_API_KEY": "test-only", "CHAT_PROVIDER": "sarvam-legacy",
                         "CHAT_FALLBACK_PROVIDER": ""}

    def test_short_utterance_at_each_link_profile(self):
        # Small test transfers verify protocol behavior only. Continuous 16 kHz
        # PCM16 needs 256 kbps upstream before any network overhead.
        for profile in LINK_PROFILES:
            with self.subTest(profile=profile), patch.dict("os.environ", self.settings), \
                 patch.object(app, "recognition_factory", lambda headers: ShapedRecognition(profile)), \
                 patch.object(app, "tutor", fake_tutor):
                with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                    until(socket, "ready")
                    utterance(socket, 1)
                    self.assertEqual(until(socket, "pcm")["turn"], 1)
                    socket.send_json({"event": "ping", "nonce": 32})
                    self.assertEqual(until(socket, "pong")["nonce"], 32)

    def test_reconnect_rejects_old_provider_and_browser_session(self):
        providers = []

        def factory(headers):
            provider = ShapedRecognition(LINK_PROFILES[0], lose_final=not providers)
            providers.append(provider)
            return provider

        with patch.dict("os.environ", self.settings), patch.object(app, "recognition_factory", factory), \
             patch.object(app, "tutor", fake_tutor):
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                original = until(socket, "ready")
                socket.send_json({"event": "terms", "terms": ["flux"]})
                until(socket, "ack")
                utterance(socket, 1)
                until(socket, "error", code="stt_disconnected")
                until(socket, "telemetry", event="stt.connected")
                self.assertTrue(providers[0].closed)
                self.assertEqual(providers[1].terms, ["flux"])
                utterance(socket, 2)
                current = until(socket, "pcm")
                self.assertEqual((current["turn"], current["session"]), (2, original["session"]))
            with self.client.websocket_connect("/voice", headers=self.headers) as socket:
                fresh = until(socket, "ready")
                self.assertNotEqual(fresh["session"], original["session"])
                socket.send_json({"event": "speech_start", "session": original["session"], "turn": 1})
                until(socket, "error", code="invalid_session")
                utterance(socket, 1)
                self.assertEqual(until(socket, "pcm")["session"], fresh["session"])
