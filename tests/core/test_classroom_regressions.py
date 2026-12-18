import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import app
from router import classify


class ClassroomRegressionTests(unittest.IsolatedAsyncioTestCase):
    def test_spoken_acknowledgement_keeps_current_topic(self):
        for text in ("Theek.", "\u0920\u0940\u0915 \u0939\u0948", "Barobar", "\u092c\u0930\u094b\u092c\u0930"):
            with self.subTest(text=text):
                self.assertEqual(classify(text).intent, "acknowledge")

    def test_implementation_requests_keep_the_subject(self):
        for text in ("Write it in Python", "Show its implementation", "Change it to C++",
                     "Give time complexity", "Give space complexity"):
            with self.subTest(text=text):
                self.assertEqual(classify(text).intent, "followup")

    def test_mixed_marathi_and_hindi_example_commands(self):
        for phrase, language in (
            ("Marathit numerical example dya", "mr-IN"),
            ("Hindi mein example dijiye", "hi-IN"),
            ("\u092e\u0930\u093e\u0920\u0940\u0924 \u0909\u0926\u093e\u0939\u0930\u0923 \u0926\u094d\u092f\u093e", "mr-IN"),
        ):
            with self.subTest(phrase=phrase):
                intent = classify(phrase)
                self.assertEqual(intent.intent, "followup")
                self.assertEqual(intent.values["language"], language)

    async def test_rejects_python_placeholder_functions(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        voice.state.question = "Write a Python function to square a number"
        voice.request_json = AsyncMock(return_value={
            "title": "Square", "lines": ["def square(number):", "    ..."], "text": "Here is square.",
        })
        voice.speak_local = AsyncMock()
        await voice.structured_reply(1, "en-IN", ("sarvam", "fixture", "", None))
        self.assertNotIn("scene", voice.speak_local.await_args.kwargs)
        self.assertTrue(voice.state.code_failed)

    async def test_tts_factory_failure_does_not_retry_chat(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        queue = asyncio.Queue()
        primary = ("primary", "test", "", None)
        fallback = ("fallback", "test", "", None)

        async def reply(turn, language, config):
            await voice.speech_worker(queue, language, 1)

        spy = AsyncMock(side_effect=reply)
        with patch.object(app, "speech_factory", side_effect=RuntimeError("setup failed")), \
                patch.object(app, "configured_chat", return_value=fallback):
            with self.assertRaises(app.ProviderFailure) as raised:
                await voice.run_chat_reply(1, "en-IN", primary, spy)
        self.assertEqual(raised.exception.stage, "tts.connect")
        spy.assert_awaited_once()
