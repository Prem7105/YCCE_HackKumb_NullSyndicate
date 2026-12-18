import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import app


class FailureDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def test_remote_protocol_and_bad_chat_shape_are_classified(self):
        self.assertEqual(app.failure_code(httpx.RemoteProtocolError('private details')), 'provider_protocol_error')
        chat=app.StreamingChat(None,{},('sarvam','fixture','',None))
        with self.assertRaises(app.ProviderFailure) as raised:
            chat.read_delta([])
        self.assertEqual(raised.exception.code,'chat_malformed_response')

    async def test_speech_failure_does_not_retry_another_chat_model(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        reply = AsyncMock(side_effect=app.ProviderFailure('provider_rate_limit', stage='tts', status=429))
        with patch.object(app, 'configured_chat', return_value=('gemini','fallback','',None)):
            with self.assertRaises(app.ProviderFailure):
                await voice.run_chat_reply(1, 'en-IN', ('sarvam','primary','',None), reply)
        self.assertEqual(reply.await_count, 1)
        self.assertEqual(voice.state.usage.retried, 0)

    async def test_native_tts_preserves_rate_limit_without_provider_message(self):
        speech = app.SarvamSpeech({})
        speech.socket = AsyncMock()
        speech.socket.recv.return_value = json.dumps({'type': 'error', 'data': {
            'code': 429, 'message': 'private provider message must not be exported'}})
        with self.assertRaises(app.ProviderFailure) as raised:
            async for _ in speech.stream_audio('fixture'):
                pass
        self.assertEqual(raised.exception.code, 'provider_rate_limit')
        self.assertEqual(raised.exception.status, 429)
        self.assertNotIn('private', str(raised.exception))

    async def test_timeout_and_later_turn_recover_without_session_reset(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.start_turn(1)
        state.question = 'Explain a topic'

        async def failed(*args):
            raise httpx.ReadTimeout('private URL and request details')

        voice.stream_tutor = AsyncMock(side_effect=failed)
        with patch.object(app, 'configured_chat', side_effect=lambda fallback=False: None if fallback else ('sarvam','fixture','',None)), patch.object(app, 'USE_INDIC_ADAPTERS', False):
            await voice.respond(1, 'en-IN')
            error = next(e for e in voice.control if e['kind'] == 'error')
            cut = next(e for e in voice.control if e['kind'] == 'playback.cut')
            self.assertEqual(error['code'], 'provider_timeout')
            self.assertEqual(cut['code'], 'provider_timeout')
            self.assertEqual(error['session'], state.id)
            self.assertNotIn('private', str(list(voice.control)))
            state.start_turn(2)
            state.question = 'Explain another topic'
            voice.stream_tutor = AsyncMock()
            await voice.respond(2, 'en-IN')
            voice.stream_tutor.assert_awaited_once()
            self.assertTrue(state.current(2))

    async def test_malformed_and_rejected_tts_shapes_are_classified(self):
        for message, expected in [('not JSON', 'tts_malformed_response'),
                                  ('[]', 'tts_malformed_response'),
                                  ('{"type":"audio","data":[]}', 'tts_malformed_response'),
                                  ('{"type":"error","data":{"code":401}}', 'provider_credentials'),
                                  ('{"type":"error","data":{"code":400}}', 'tts_config')]:
            with self.subTest(message=message):
                speech = app.SarvamSpeech({})
                speech.socket = AsyncMock()
                speech.socket.recv.return_value = message
                with self.assertRaises(app.ProviderFailure) as raised:
                    async for _ in speech.stream_audio('fixture'):
                        pass
                self.assertEqual(raised.exception.code, expected)

    async def test_speech_failure_after_first_pcm_is_tts_not_user_barge_in(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        clause = voice.state.new_clause(1, 'Fixture sentence.')

        class Speech:
            async def stream_audio(self, text):
                yield 'AAA='
                raise httpx.ReadTimeout('private message')

        with self.assertRaises(app.ProviderFailure) as raised:
            await voice.speak_clause(Speech(), clause)
        self.assertEqual((raised.exception.code, raised.exception.stage), ('provider_timeout', 'tts'))
        self.assertEqual(clause.samples, 1)
        self.assertFalse(clause.end_sent)
        self.assertEqual(list(voice.state.completed), [])
