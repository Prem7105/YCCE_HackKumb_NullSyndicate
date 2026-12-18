import subprocess
import sys
import unittest
from unittest.mock import AsyncMock, patch

import app
from contracts import PlaybackReceipt
from router import classify
from session import Session


class CodeMemoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_examples_keep_subject_and_honor_manual_reply(self):
        for manual, expected in [(False,'en-IN'),(True,'hi-IN')]:
            voice=app.VoiceConnection(None,{},None)
            state=voice.state
            state.last_question="Explain Kirchhoff's laws"
            state.preference='mr-IN' if not manual else 'hi-IN'
            state.preference_source='voice' if not manual else 'manual'
            state.start_turn(1)
            state.question='Now give me example in English.'
            voice.stream_tutor=AsyncMock()
            with patch.object(app,'USE_INDIC_ADAPTERS',False), patch.object(app,'TOKEN_EVAL_MODE','optimized'):
                await voice.respond(1,'mr-IN')
            self.assertIn("Kirchhoff's laws",state.question)
            self.assertIn('concrete example',state.question)
            self.assertEqual(voice.stream_tutor.await_args.args[1],expected)
        self.assertIn('quantities and result',classify('View me a numerical example.').values['request'])

    async def test_complete_python_with_blank_lines_is_displayed(self):
        voice=app.VoiceConnection(None,{},None)
        voice.state.start_turn(1)
        voice.state.question='Give binary search code in Python'
        lines=['def binary_search(a, target):','    low, high = 0, len(a) - 1','',
               '    while low <= high:','        mid = (low + high) // 2',
               '        if a[mid] == target:','            return mid',
               '        if a[mid] < target:','            low = mid + 1',
               '        else:','            high = mid - 1','    return -1']
        voice.request_json=AsyncMock(return_value={'title':'Python binary search','lines':lines,'text':'Here is binary search.'})
        voice.speak_local=AsyncMock()
        await voice.structured_reply(1,'en-IN',('sarvam','fixture','',None))
        self.assertEqual(voice.speak_local.await_args.kwargs['scene']['lines'],lines)
        self.assertIsNone(voice.state.current_code)  # No invented render receipt.
        # Execute only this trusted test fixture in isolated Python, never
        # arbitrary provider output or application-session content.
        checks = '\nassert binary_search([], 2) == -1\nassert binary_search([1], 1) == 0\nassert binary_search([1,3,5,7], 7) == 3\nassert binary_search([1,3,5,7], 4) == -1\nassert binary_search([2,2,2], 2) in (0,1,2)'
        subprocess.run([sys.executable,'-I','-S','-c','\n'.join(lines)+checks],check=True,timeout=3,
                       stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)

    async def test_subject_followups_and_new_topic(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.stream_tutor, voice.structured_reply = AsyncMock(), AsyncMock()
        with patch.object(app, 'USE_INDIC_ADAPTERS', False), patch.object(app, 'TOKEN_EVAL_MODE', 'optimized'):
            for turn, text, expected in [(1,'Binary search.','Binary search'),
                                          (2,'Give me code in Python.','Binary search'),
                                          (3,'Now explain sliding window.','sliding window'),
                                          (4,'Show the code in Python.','sliding window')]:
                voice.state.start_turn(turn)
                voice.state.question = text
                await voice.respond(turn, 'en-IN')
                self.assertIn(expected, voice.state.question)
                if turn in (2,4):
                    self.assertEqual(voice.structured_reply.await_args.args[0], turn)

    def test_artifact_requires_valid_render_start_and_stale_receipts_fail(self):
        state = Session()
        state.start_turn(1)
        scene = {'type':'code','title':'Python','lines':['def f(x):','    return x + 1'],'line':1}
        clause = state.new_clause(1,'Here is code.',scene=scene)
        clause.sent_samples = 1
        self.assertIsNone(state.current_code)
        self.assertTrue(state.receipt(PlaybackReceipt(event='playback.start',session=state.id,turn=1,clause=1,frame=1,offset=0)))
        self.assertEqual(state.current_code['lines'], scene['lines'])
        state.start_turn(2)
        self.assertFalse(state.receipt(PlaybackReceipt(event='playback.start',session=state.id,turn=1,clause=1,frame=2,offset=0)))
        self.assertEqual(list(state.completed), [])

    async def test_line_explanation_uses_artifact_and_highlights_requested_line(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.start_turn(2)
        state.current_code = {'type':'code','title':'Python','lines':['def f(x):','    return x + 1'],'line':1}
        voice.request_json = AsyncMock(return_value={'steps':[{'line':2,'text':'Return the input plus one.'}]})
        clauses=[]
        async def speech(queue,lang,pace):
            while (clause := await queue.get()) is not None:
                clauses.append(clause)
        with patch.object(voice,'speech_worker',side_effect=speech), patch.object(app,'configured_chat',return_value=('sarvam','fixture','',None)):
            await voice.explain_code(2,'en-IN',2)
        self.assertIn('return x + 1',voice.request_json.await_args.args[3])
        self.assertEqual(clauses[0].scene['line'],2)
        self.assertEqual(list(state.completed),[])
        self.assertEqual(classify('What happens on line 3?').values,{'line':3})

    async def test_missing_code_does_not_invent_artifact(self):
        voice=app.VoiceConnection(None,{},None)
        voice.state.start_turn(1)
        voice.speak_local=AsyncMock()
        voice.request_json=AsyncMock()
        await voice.explain_code(1,'en-IN')
        voice.request_json.assert_not_awaited()
        self.assertIn('not been created',voice.speak_local.await_args.args[2])

    async def test_rejects_unrelated_and_malformed_python(self):
        for lines in [['name = input("Name?")','print("Hello", name)'],['def binary_search(:']]:
            voice=app.VoiceConnection(None,{},None)
            voice.state.start_turn(1)
            voice.state.question='Give binary search code in Python'
            voice.request_json=AsyncMock(return_value={'title':'Python','lines':lines,'text':'Here is code.'})
            voice.speak_local=AsyncMock()
            await voice.structured_reply(1,'en-IN',('sarvam','fixture','',None))
            self.assertIsNone(voice.state.current_code)
            self.assertTrue(voice.state.code_failed)
            self.assertNotIn('scene',voice.speak_local.await_args.kwargs)

    def test_explanation_is_not_automatically_code_generation(self):
        self.assertFalse(app.needs_structured_reply('Tell me about binary search in Python'))
        self.assertTrue(app.needs_structured_reply('Tell me about binary search in Python, full code'))
