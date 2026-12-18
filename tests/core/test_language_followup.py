import unittest
from unittest.mock import AsyncMock, patch

import app
from router import classify


class LanguageFollowupTests(unittest.IsolatedAsyncioTestCase):
    async def test_ambiguous_language_fragment_does_not_replace_kirchhoff(self):
        voice=app.VoiceConnection(None,{},None)
        state=voice.state
        voice.stream_tutor=AsyncMock()
        voice.speak_local=AsyncMock()
        with patch.object(app,'USE_INDIC_ADAPTERS',False), patch.object(app,'TOKEN_EVAL_MODE','optimized'):
            for turn,text in [(1,"Hello, explain me Kirchhoff's law."),(2,"I don't Hindi."),(3,'In Marathi.')]:
                state.start_turn(turn)
                state.question=text
                await voice.respond(turn,'en-IN')
            self.assertEqual(state.last_question,"Hello, explain me Kirchhoff's law.")
            self.assertEqual(state.question,state.last_question)
            self.assertEqual(voice.stream_tutor.await_count,2)
            self.assertEqual(voice.stream_tutor.await_args.args[:2],(3,'mr-IN'))

    def test_example_followups_and_new_topics_in_three_languages(self):
        for phrase in ('Give me an example.', 'उदाहरण दो', 'उदाहरण द्या'):
            self.assertEqual(classify(phrase).intent, 'followup')
        for phrase in ('Explain binary search.', 'मला binary search समजावून सांगा', 'KCL में current कैसे calculate करें?'):
            self.assertEqual(classify(phrase).intent, 'question')
    async def test_new_english_question_clears_voice_language_but_not_manual_override(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        voice.structured_reply = AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False), patch.object(app, 'TOKEN_EVAL_MODE', 'optimized'):
            for turn, source, expected in [(1, 'voice', 'en-IN'), (2, 'manual', 'hi-IN')]:
                state.start_turn(turn)
                state.preference, state.preference_source = 'hi-IN', source
                state.detected = 'en-IN'
                state.question = 'Tell me about binary search in Python, full code.'
                await voice.respond(turn, 'hi-IN')
                self.assertEqual(voice.structured_reply.await_args.args[1], expected)

    async def test_full_code_uses_dedicated_schema_and_python_followup(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.state.question = 'Full Python code for a square function'
        voice.request_json = AsyncMock(return_value={'title': 'Python square',
                                                     'lines': ['def square(x):', '    return x * x'],
                                                     'text': 'Here is the complete function.'})
        voice.speak_local = AsyncMock()
        await voice.structured_reply(1, 'en-IN', ('sarvam', 'fixture', '', None))
        self.assertEqual(voice.request_json.await_args.args[4], 'code.visual')
        self.assertEqual(voice.request_json.await_args.kwargs['max_tokens'], 1100)
        self.assertEqual(voice.speak_local.await_args.kwargs['scene']['lines'][1], '    return x * x')
        self.assertEqual(classify('In Python.').intent, 'followup')
        voice.request_json.side_effect = ValueError('truncated JSON')
        await voice.structured_reply(1, 'en-IN', ('sarvam', 'fixture', '', None))
        self.assertIn('code response was incomplete', voice.speak_local.await_args.args[2])

    async def test_code_scene_contains_actual_lines_not_spoken_source(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.extract_request = AsyncMock(return_value={
            'kind': 'visual', 'intent': {'type': 'code', 'title': 'Python function',
                                      'lines': ['def square(x):', '    return x * x'], 'line': 1},
        })
        voice.speak_local = AsyncMock()
        await voice.structured_reply(1, 'en-IN', ('sarvam', 'fixture', '', None))
        args, kwargs = voice.speak_local.await_args
        self.assertNotIn('return x', args[2])
        self.assertEqual(kwargs['scene']['lines'][1], '    return x * x')
        self.assertEqual(kwargs['scene']['title'], 'Python function')

    async def test_examples_stay_on_topic_and_code_uses_visual_path(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        voice.stream_tutor = AsyncMock()
        voice.structured_reply = AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False), patch.object(app, 'TOKEN_EVAL_MODE', 'optimized'):
            for turn, text in [(1, "Explain Kirchhoff's law"), (2, 'With example'),
                               (3, 'Example 2 numerical'), (4, 'Give me binary search code in Python'),
                               (5, 'In English'), (6, 'Code dijiye'), (7, 'English mein bataiye')]:
                state.start_turn(turn)
                state.question = text
                await voice.respond(turn, 'hi-IN')
                if turn in (2, 3):
                    self.assertIn("Kirchhoff's law", state.question)
                if turn >= 4:
                    self.assertIn('binary search code in Python', state.question)
                    self.assertEqual(voice.structured_reply.await_args.args[0], turn)
            self.assertEqual(state.preference, 'en-IN')
            self.assertLessEqual(len(state.user_requests), 6)
            self.assertEqual(list(state.completed), [])
        state.reset()
        self.assertEqual(list(state.user_requests), [])

    async def test_reported_kcl_followups_keep_original_question(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        voice.stream_tutor = AsyncMock()
        voice.speak_local = AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False), patch.object(app, 'TOKEN_EVAL_MODE', 'optimized'):
            for turn, text, language in [(1, 'What is KCL?', 'mr-IN'),
                                         (2, 'In English.', 'en-IN'),
                                         (3, 'Same question.', 'en-IN'),
                                         (4, 'In Hindi.', 'hi-IN'),
                                         (5, 'Sorry explain.', 'hi-IN')]:
                state.start_turn(turn)
                state.question = text
                await voice.respond(turn, language if turn == 1 else 'mr-IN')
                self.assertEqual(state.question, 'What is KCL?')
                self.assertEqual(voice.stream_tutor.await_args.args[:2], (turn, language))
                self.assertEqual(state.last_question, 'What is KCL?')
            state.start_turn(6)
            state.question = 'Tell me about.'
            calls = voice.stream_tutor.await_count
            await voice.respond(6, 'hi-IN')
            self.assertEqual(voice.stream_tutor.await_count, calls)
            self.assertEqual(state.last_question, 'What is KCL?')
        self.assertEqual(list(state.completed), [])

    async def test_new_question_replaces_memory_and_empty_session_clarifies(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        voice.stream_tutor = AsyncMock()
        voice.speak_local = AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False), patch.object(app, 'TOKEN_EVAL_MODE', 'optimized'):
            state.start_turn(1)
            state.question = 'Same question'
            await voice.respond(1, 'en-IN')
            voice.stream_tutor.assert_not_awaited()
            voice.speak_local.assert_awaited_once()
            for turn, text in [(2, 'What is KCL?'), (3, 'What is binary search?'), (4, 'In Hindi')]:
                state.start_turn(turn)
                state.question = text
                await voice.respond(turn, 'en-IN')
            self.assertEqual(state.question, 'What is binary search?')
            self.assertEqual(state.last_question, 'What is binary search?')
            self.assertEqual(voice.stream_tutor.await_args.args[:2], (4, 'hi-IN'))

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
