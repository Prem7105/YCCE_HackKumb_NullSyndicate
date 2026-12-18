import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import app
from providers.errors import ProviderError


class ProviderReliabilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_simultaneous_llm_and_speech_errors_prevent_fallback(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        primary = ("sarvam", "primary", "", None)
        fallback = ("gemini", "fallback", "", None)
        reply = AsyncMock(side_effect=ExceptionGroup("providers", [
            TimeoutError(), app.ProviderFailure("provider_disconnected", stage="tts"),
        ]))
        with patch.object(app, "configured_chat", return_value=fallback):
            with self.assertRaises(ExceptionGroup):
                await voice.run_chat_reply(1, "en-IN", primary, reply)
        reply.assert_awaited_once()

    async def test_cleanup_failure_does_not_replace_original_stage(self):
        voice = app.VoiceConnection(None, {}, None)
        speech = AsyncMock()
        speech.connect.side_effect = ProviderError("bulbul", "quota", 429)
        speech.close.side_effect = RuntimeError("close failed")
        with patch.object(app, "speech_factory", return_value=speech):
            with self.assertRaises(app.ProviderFailure) as raised:
                await voice.speech_worker(asyncio.Queue(), "mr-IN", 1.0)
        self.assertEqual((raised.exception.stage, raised.exception.code, raised.exception.status),
                         ("tts.connect", "tts_rate_limited", 429))

    async def test_empty_audio_is_classified_as_tts(self):
        class EmptySpeech:
            async def stream_audio(self, text):
                if False:
                    yield ""

        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        with self.assertRaises(app.ProviderFailure) as raised:
            await voice.speak_clause(EmptySpeech(), voice.state.new_clause(1, "Reply."))
        self.assertEqual((raised.exception.stage, raised.exception.code), ("tts", "tts_empty_response"))

    async def test_cancelled_transport_cannot_publish_a_late_pcm_frame(self):
        entered = asyncio.Event()

        class ReluctantSpeech:
            async def stream_audio(self, text):
                entered.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    yield "AAA="

        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        task = asyncio.create_task(voice.speak_clause(ReluctantSpeech(), voice.state.new_clause(1, "Reply.")))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(voice.media)

    async def test_explicit_truncation_keeps_reported_usage_without_speaking_json(self):
        import httpx

        def transport(request):
            return httpx.Response(200, text=(
                'data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"length"}]}\n\n'
                'data: {"usage":{"prompt_tokens":12,"completion_tokens":4}}\n\n'
                'data: [DONE]\n\n'
            ))

        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
            voice = app.VoiceConnection(None, {}, http)
            voice.state.start_turn(1)
            voice.state.ledger_route(1, "structured", local_bypass=False)
            with patch.object(app, "USE_INDIC_ADAPTERS", False), self.assertRaises(app.ProviderFailure) as raised:
                await voice.request_json(1, ("sarvam", "test", "", None), "Return JSON", "Code", "code.visual")
            self.assertEqual((raised.exception.stage, raised.exception.code), ("llm", "chat_truncated"))
            voice.state.finish_ledger(1, "failed")
            attempt = voice.state.attempt_export()[0]
            self.assertEqual((attempt["status"], attempt["usage"]["output_tokens"]), ("error", 4))
            self.assertIsNone(attempt["usage"]["total_tokens"])
            self.assertFalse(voice.media)

    async def test_rate_limit_does_not_retry_same_provider_model_variant(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        primary = ("sarvam", "primary", "", None)
        fallback = ("sarvam", "alternate", "", None)
        reply = AsyncMock(side_effect=app.ProviderFailure("provider_rate_limit", stage="llm", status=429))
        with patch.object(app, "configured_chat", return_value=fallback):
            with self.assertRaises(app.ProviderFailure):
                await voice.run_chat_reply(1, "en-IN", primary, reply)
        reply.assert_awaited_once()
