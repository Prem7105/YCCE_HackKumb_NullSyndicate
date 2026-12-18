import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from websockets.datastructures import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

import app


def invalid_status(status):
    return InvalidStatus(Response(status, "Provider Error", Headers(), b""))


class ErrorRecognition:
    def __init__(self, error):
        self.error = error
        self.closed = False

    async def connect(self):
        raise self.error

    async def close(self):
        self.closed = True


class EventRecognition:
    def __init__(self, event):
        self.event = event

    async def events(self):
        yield self.event

    async def update_terms(self, terms):
        pass


class ErrorSpeech:
    def __init__(self, error):
        self.error = error
        self.closed = False

    async def connect(self, language, pace):
        raise self.error

    async def close(self):
        self.closed = True

    async def cancel(self):
        pass


class Socket:
    def __init__(self, message):
        self.message = message

    async def send(self, message):
        pass

    async def recv(self):
        return self.message


class ProviderStageFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_stt_handshake_permanent_errors_stop_without_reconnect(self):
        expected = {
            401: "stt_credentials",
            402: "stt_quota_exceeded",
            404: "stt_configuration",
            429: "stt_rate_limited",
        }
        for status, code in expected.items():
            with self.subTest(status=status):
                providers = []

                def factory(_headers):
                    provider = ErrorRecognition(invalid_status(status))
                    providers.append(provider)
                    return provider

                with patch.object(app, "recognition_factory", factory):
                    voice = app.VoiceConnection(None, {}, None)
                    voice.fatal_sent.set()
                    await voice.recognition()

                errors = [item for item in voice.control if item["kind"] == "error"]
                self.assertEqual(errors[-1]["code"], code)
                self.assertEqual(errors[-1]["stage"], "stt")
                self.assertEqual(errors[-1]["status"], status)
                self.assertEqual(len(providers), 1)

    async def test_stt_transient_handshake_outage_has_bounded_recovery(self):
        providers = []

        def factory(_headers):
            provider = ErrorRecognition(invalid_status(503))
            providers.append(provider)
            return provider

        with patch.object(app, "recognition_factory", factory), \
             patch.object(app.asyncio, "sleep", new=AsyncMock()):
            voice = app.VoiceConnection(None, {}, None)
            voice.fatal_sent.set()
            await voice.recognition()

        self.assertLessEqual(len(providers), app.MAX_RETRIES + 1)
        errors = [item for item in voice.control if item["kind"] == "error"]
        self.assertEqual(errors[-1]["code"], "stt_unavailable")
        self.assertEqual(errors[-1]["stage"], "stt")

    async def test_stt_in_band_quota_credentials_and_rate_limit_are_distinct(self):
        cases = [
            ({"code": "quota_exceeded", "status_code": 402}, "stt_quota_exceeded"),
            ({"code": "invalid_subscription_key", "status_code": 403}, "stt_credentials"),
            ({"code": "rate_limited", "status_code": 429}, "stt_rate_limited"),
            ({"code": "invalid_model", "status_code": 400}, "stt_configuration"),
        ]
        for details, expected in cases:
            with self.subTest(expected=expected):
                voice = app.VoiceConnection(None, {}, None)
                event = {"event": "error", "is_fatal": True, **details}
                with self.assertRaises(app.ProviderFailure) as raised:
                    await voice.recognition_output(
                        EventRecognition(event), voice.epoch, asyncio.Event(), {}
                    )
                self.assertEqual(raised.exception.code, expected)
                self.assertTrue(raised.exception.fatal)
                self.assertEqual(raised.exception.stage, "stt")

    async def test_stt_in_band_timeout_and_server_outage_remain_recoverable(self):
        for status, expected in [(408, "stt_timeout"), (503, "stt_unavailable")]:
            with self.subTest(status=status):
                event = {"event": "error", "status_code": status, "is_fatal": True}
                with self.assertRaises(app.ProviderFailure) as raised:
                    await app.VoiceConnection(None, {}, None).recognition_output(
                        EventRecognition(event), 0, asyncio.Event(), {},
                    )
                self.assertEqual(raised.exception.code, expected)
                self.assertFalse(raised.exception.fatal)
                self.assertEqual(raised.exception.status, status)

    async def test_tts_handshake_and_in_band_failures_are_stage_specific(self):
        voice = app.VoiceConnection(None, {}, None)
        speech = ErrorSpeech(invalid_status(402))
        with patch.object(app, "speech_factory", return_value=speech):
            with self.assertRaises(app.ProviderFailure) as raised:
                await voice.speech_worker(asyncio.Queue(), "en-IN", 1.0)
        self.assertEqual((raised.exception.code, raised.exception.stage, raised.exception.status),
                         ("tts_quota_exceeded", "tts.connect", 402))

        cases = [(402, "tts_quota_exceeded"), (401, "tts_credentials"),
                 (429, "tts_rate_limited"), (422, "tts_configuration"),
                 (503, "tts_unavailable")]
        for status, expected in cases:
            with self.subTest(status=status):
                speech = app.SarvamSpeech({})
                speech.socket = Socket(json.dumps({
                    "type": "error", "data": {"code": status, "message": "private diagnostic"},
                }))
                with self.assertRaises(app.ProviderFailure) as raised:
                    async for _ in speech.stream_audio("short test"):
                        pass
                failure = app.provider_failure(raised.exception, "tts")
                self.assertEqual((failure.code, failure.stage, failure.status),
                                 (expected, "tts", status))
                self.assertNotIn("private diagnostic", str(failure))

    async def test_chat_quota_and_auth_failures_are_distinct(self):
        for status, expected in [(402, "chat_quota_exceeded"), (401, "chat_credentials"),
                                 (429, "chat_rate_limited"), (503, "chat_unavailable")]:
            with self.subTest(status=status):
                def respond(_request):
                    return httpx.Response(status, text="private provider response")

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    chat = app.StreamingChat(client, {}, ("gemini", "fixture", "test-only", None))
                    with self.assertRaises(Exception) as raised:
                        async for _ in chat.stream_response(
                            [{"role": "system", "content": "short"},
                             {"role": "user", "content": "question"}], 32,
                        ):
                            pass
                failure = app.provider_failure(raised.exception, "llm")
                self.assertEqual((failure.code, failure.stage, failure.status),
                                 (expected, "llm", status))
                self.assertNotIn("private provider response", str(failure))

    async def test_timeout_disconnect_outage_and_empty_response_are_distinct(self):
        timeout = app.provider_failure(TimeoutError(), "tts.connect")
        disconnected = app.provider_failure(httpx.ConnectError("private endpoint"), "stt.connect")
        outage = app.provider_failure(
            httpx.HTTPStatusError("private response", request=httpx.Request("GET", "https://example.invalid"),
                                  response=httpx.Response(503)),
            "llm",
        )
        self.assertEqual((timeout.code, timeout.stage), ("tts_timeout", "tts.connect"))
        self.assertEqual((disconnected.code, disconnected.stage), ("stt_connection_error", "stt.connect"))
        self.assertEqual((outage.code, outage.stage), ("chat_unavailable", "llm"))
        self.assertEqual(app.stage_failure_code("empty_speech", "tts", None), "tts_empty_response")
        self.assertEqual(app.stage_failure_code("empty_answer", "llm", None), "chat_empty_response")

    async def test_readiness_uses_recent_results_without_network_probes(self):
        saved = app.LIVE_CHECKS.copy()
        app.LIVE_CHECKS.clear()
        try:
            for stage in ("stt.sarvam", "tts.sarvam", "chat.gemini"):
                app.provider_seen(stage)
            with patch.dict("os.environ", {"SARVAM_API_KEY": "test-only"}), \
                 patch.object(app, "configured_chat", return_value=("gemini", "fixture", "test-only", None)), \
                 patch.object(app, "recognition_factory", side_effect=AssertionError("no STT probe")), \
                 patch.object(app, "speech_factory", side_effect=AssertionError("no TTS probe")):
                response = await app.readiness()
                body = json.loads(response.body)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(body["live_provider_verified"])

                app.provider_failed("tts.sarvam")
                response = await app.readiness()
                body = json.loads(response.body)
                self.assertEqual(response.status_code, 503)
                self.assertFalse(body["checks"]["tts.sarvam"])
                self.assertFalse(body["live_provider_verified"])
        finally:
            app.LIVE_CHECKS.clear()
            app.LIVE_CHECKS.update(saved)

    async def test_same_provider_permanent_chat_error_does_not_retry_variant(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        reply = AsyncMock(side_effect=app.ProviderFailure(
            "provider_quota_exhausted", stage="llm", status=402,
        ))
        primary = ("gemini", "primary", "test-only", None)
        with patch.object(app, "configured_chat", return_value=("gemini", "secondary", "test-only", None)):
            with self.assertRaises(app.ProviderFailure) as raised:
                await voice.run_chat_reply(1, "en-IN", primary, reply)
        self.assertEqual(raised.exception.code, "provider_quota_exhausted")
        reply.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
