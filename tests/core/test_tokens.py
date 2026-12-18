import unittest
from unittest.mock import AsyncMock, patch

import app
from session import Session, Usage


class TokenTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_retry_keeps_structured_route_and_usage(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        state.start_turn(1)
        state.question = "Calculate 5 volts across 2 ohm"
        primary, fallback = ("sarvam", "", "", None), ("gemini", "", "", None)

        async def respond(turn, lang, config):
            state.usage.calls += 1
            if config == primary:
                state.usage.record("sarvam", {"input_tokens": 14})
                raise TimeoutError
            state.usage.record("gemini", {"total_tokens": 20})

        with patch.object(app, "configured_chat", side_effect=lambda fallback=False: (("gemini", "", "", None) if fallback else primary)), \
             patch.object(voice, "structured_reply", side_effect=respond) as structured, \
             patch.object(voice, "stream_tutor", new_callable=AsyncMock) as freeform:
            await voice.respond(1, "en-IN")
        self.assertEqual(structured.await_count, 2)
        freeform.assert_not_awaited()
        self.assertEqual(state.usage.snapshot()["retried_calls"], 1)
        self.assertEqual(state.usage.providers[fallback[0]]["total_tokens"], 20)
        self.assertIsNone(state.usage.providers["sarvam"]["total_tokens"])

    def test_bounded_context_and_unknown_usage(self):
        state = Session(recent_turns=50)
        for turn in range(1, 20):
            state.completed.append({"turn": turn, "question": "q" * 700, "text": "r" * 2000})
        history = state.history()
        self.assertEqual(len(history), 8)
        self.assertTrue(all(len(row["content"]) <= 1024 for row in history))
        usage = Usage()
        usage.record("provider", {})
        self.assertIsNone(usage.providers["provider"]["total_tokens"])
        self.assertEqual(usage.providers["provider"]["unknown_usage"], 1)
