import asyncio
import unittest
from unittest.mock import AsyncMock

import app
from contracts import TextQuestion, parse_client


class TextQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.voice = app.VoiceConnection(None, {}, None)
        self.voice.respond = AsyncMock()

    async def asyncTearDown(self):
        await self.voice.state.close()

    async def test_typed_question_enters_existing_turn_pipeline(self):
        state = self.voice.state
        event = TextQuestion(event="text.question", session=state.id, turn=1,
                             text="  What is Ohm's law?  ")
        self.voice.control_event(event)
        await asyncio.sleep(0)
        self.assertEqual(state.question, "What is Ohm's law?")
        self.assertEqual(state.recognition, "idle")
        self.assertEqual(state.usage.turns, 1)
        self.voice.respond.assert_awaited_once_with(1, "en-IN")
        transcript = next(row for row in self.voice.control if row["kind"] == "transcript.final")
        self.assertEqual(transcript["input_source"], "text")
        self.assertEqual(transcript["text"], "What is Ohm's law?")
        self.assertNotIn("stt.final", state.turn_times)

    async def test_stale_and_empty_typed_requests_are_rejected(self):
        state = self.voice.state
        self.voice.control_event(TextQuestion(event="text.question", session=state.id,
                                              turn=1, text="   "))
        self.assertEqual(state.turn, 0)
        self.assertEqual(self.voice.control[-1]["code"], "empty_question")
        self.voice.control_event(TextQuestion(event="text.question", session=state.id,
                                              turn=2, text="Explain voltage"))
        self.voice.control_event(TextQuestion(event="text.question", session=state.id,
                                              turn=2, text="Explain current"))
        self.assertEqual(state.question, "Explain voltage")
        self.assertEqual(self.voice.control[-1]["code"], "stale_turn")

    def test_wire_contract_rejects_oversized_question(self):
        self.assertIsInstance(parse_client(
            '{"event":"text.question","session":"s1","turn":1,"text":"Ohm law"}'),
            TextQuestion)
        with self.assertRaises(ValueError):
            parse_client('{"event":"text.question","session":"s1","turn":1,"text":"'
                         + "x" * 1025 + '"}')
