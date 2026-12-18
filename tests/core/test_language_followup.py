import unittest
from unittest.mock import AsyncMock, patch

import app
from router import classify


class LanguageFollowupTests(unittest.IsolatedAsyncioTestCase):
    def test_reported_marathi_commands_and_incomplete_fragment(self):
        for text in ('Mala Marathit song.', 'मराठीमध्ये explain कर.', 'मला मराठीत सांग'):
            intent = classify(text)
            self.assertEqual(intent.intent, 'language')
            self.assertEqual(intent.values, {'value': 'mr-IN', 'explain': True})
        self.assertEqual(classify('आणि').intent, 'clarify')
        self.assertEqual(classify('Explain Marathi grammar').intent, 'question')

    async def test_interrupted_binary_search_survives_language_followup(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.start_turn(1)
        state.question = 'Explain me binary search.'
        state.topic = 'Electricity'  # old context must not replace the current request
        voice.stream_tutor = AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False), patch.object(app, 'TOKEN_EVAL_MODE', 'optimized'):
            await voice.respond(1, 'en-IN')
            state.start_turn(2)  # no completed playback history
            state.question = 'मराठीमध्ये explain कर.'
            await voice.respond(2, 'hi-IN')
        self.assertEqual(state.question, 'Explain me binary search.')
        self.assertEqual(state.preference, 'mr-IN')
        self.assertEqual(voice.stream_tutor.await_args.args[:2], (2, 'mr-IN'))
        self.assertEqual(list(state.completed), [])
        self.assertFalse(state.ledger[2].local_bypass)

    async def test_fragment_does_not_replace_last_question_or_call_llm(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.last_question = 'Explain binary search'
        state.start_turn(2)
        state.question = 'आणि'
        voice.speak_local = AsyncMock()
        voice.stream_tutor = AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False):
            await voice.respond(2, 'mr-IN')
        voice.stream_tutor.assert_not_awaited()
        self.assertEqual(state.last_question, 'Explain binary search')
        state.reset()
        self.assertEqual(state.last_question, '')
