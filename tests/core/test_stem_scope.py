import unittest
from unittest.mock import AsyncMock, patch
import app
import stem_scope
from contracts import PlaybackReceipt


class ScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_redirect_before_chat_and_memory(self):
        for language, prompt in [('en-IN', 'Tell me a funny joke about Python'),
                                 ('en-IN', 'Who won the match?'),
                                 ('en-IN', 'What is the capital of France?'),
                                 ('hi-IN', 'एक कहानी सुनाओ'),
                                 ('mr-IN', 'एक गाणं म्हण')]:
            with self.subTest(prompt=prompt), patch.dict('os.environ', {'AAROH_CONTEXT_V1':'1'}):
                v = app.VoiceConnection(None, {}, None)
                s = v.state
                s.start_turn(1)
                s.last_question = 'Calculate current'
                s.question = prompt
                v.resolve_lesson = unittest.mock.Mock(side_effect=AssertionError('should not route'))
                v.speak_local = AsyncMock()
                await v.respond(1, language)
                v.speak_local.assert_awaited_once_with(1, language, stem_scope.REDIRECT[language], transient=True)
                self.assertEqual(s.last_question, 'Calculate current')
                self.assertEqual(s.usage.calls, 0)
                row = v.metrics[-1]['metrics']['token_turn']
                self.assertEqual((row['route'], row['local_bypass'], row['attempts']), ('scope.stem', True, []))
                self.assertNotIn(prompt, str(row))
                c = s.new_clause(1, 'Try a STEM question', transient=True)
                c.sent_samples = 4
                c.end_sent = True
                for phase in ('start', 'complete'):
                    self.assertTrue(s.receipt(PlaybackReceipt(event='playback.'+phase, session=s.id,
                        turn=1, clause=1, frame=128, samples=4)))
                self.assertEqual(s.history(), [])

    def test_science_controls_and_followups(self):
        s = app.VoiceConnection(None, {}, None).state
        s.last_question = 'What is a diode?'
        for q in ('Why?', 'In Hindi', 'What is a diode?', 'Explain photosynthesis',
                  'गुरुत्वाकर्षण म्हणजे काय', 'ओम का नियम', '2+2', 'Binary search in Python'):
            s.question = q
            self.assertTrue(stem_scope.allowed(s, app.classify(q)), q)

    def test_live_attempt_delivery_retains_missing_usage(self):
        v = app.VoiceConnection(None, {}, None)
        state = v.state
        state.start_turn(1)
        state.ledger_route(1, 'chat', local_bypass=False)
        attempt = v.begin_llm_attempt(1, ('fixture', 'demo'))
        provider = unittest.mock.Mock()
        provider.get_usage.return_value = {'input_tokens':13}
        v.finish_llm_attempt(1, attempt, provider, 'error')
        row = v.metrics[-1]['metrics']['token_turn']
        self.assertEqual(row['turn_id'], 1)
        self.assertEqual(row['attempts'][0]['usage']['input_tokens'], 13)
        self.assertIsNone(row['attempts'][0]['usage']['total_tokens'])
        self.assertNotIn('_started', row['attempts'][0])
        self.assertIsNone(state.ledger[1].export()['attempts'])
