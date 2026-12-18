import asyncio
import unittest
from time import perf_counter
from unittest.mock import patch

import app
from contracts import PlaybackReceipt, SessionControl, SpeechBoundary
from test_websocket import Speech


class StressTests(unittest.IsolatedAsyncioTestCase):
    async def test_fifty_interruptions_clear_full_queue_and_reject_late_output(self):
        voice = app.VoiceConnection(None, {}, None)
        state = voice.state
        durations = []
        for turn in range(1, 51):
            state.start_turn(turn)
            clause = state.new_clause(turn)
            for _ in range(app.MEDIA_QUEUE):
                voice.send_audio(clause, "AQI=")
            clause.sent_samples = 1
            clause.end_sent = True
            ids = dict(session=state.id, turn=turn, clause=clause.clause, frame=128)
            start = PlaybackReceipt(event="playback.start", **ids)
            self.assertTrue(state.receipt(start))
            self.assertFalse(state.receipt(start))
            stopped = asyncio.Event()

            async def generation():
                try:
                    await asyncio.sleep(30)
                finally:
                    stopped.set()

            task = state.register(generation())
            await asyncio.sleep(0)
            beginning = perf_counter()
            voice.control_event(SpeechBoundary(event="speech_start", turn=turn + 1))
            await asyncio.wait_for(stopped.wait(), 1)
            durations.append((perf_counter() - beginning) * 1000)
            self.assertTrue(task.cancelled())
            self.assertFalse(voice.media)
            with self.assertRaises(asyncio.CancelledError):
                voice.send_audio(clause, "AQI=")
            voice.emit("visual", turn=turn, clause=clause.clause,
                       scene={"type": "formula", "title": "Old", "expression": "x"})
            self.assertFalse(voice.media)
            self.assertFalse(state.receipt(PlaybackReceipt(event="playback.complete", **ids)))
            voice.control.clear()
        self.assertGreaterEqual(voice.stale, 50 * (app.MEDIA_QUEUE + 2))
        await state.close()
        self.assertFalse(state.tasks)
        print(f"Simulated backend cancellation across 50 turns: max {max(durations):.3f} ms")

    async def test_reset_and_disconnect_cancel_streaming_in_two_isolated_sessions(self):
        entered = [asyncio.Event(), asyncio.Event()]
        stopped = [asyncio.Event(), asyncio.Event()]

        class Chat:
            name = "test"

            def __init__(self, index):
                self.index = index

            async def stream_response(self, messages, max_tokens):
                entered[self.index].set()
                yield "A meaningful clause. "
                await asyncio.sleep(30)

            async def cancel(self):
                try:
                    await asyncio.sleep(30)
                finally:
                    stopped[self.index].set()

            def get_usage(self):
                return {"input_tokens": 7}

        left, right = (app.VoiceConnection(None, {}, None) for _ in range(2))
        for voice in (left, right):
            voice.state.start_turn(1)
        chats = iter((Chat(0), Chat(1)))
        with patch.object(app, "CHAT_CANCEL_TIMEOUT", 0.02), \
             patch.object(app, "chat_factory", lambda *_: next(chats)), \
             patch.object(app, "speech_factory", lambda _: Speech()):
            left_job = left.state.register(left.stream_tutor(1, "en-IN", ()))
            right_job = right.state.register(right.stream_tutor(1, "en-IN", ()))
            await asyncio.wait_for(asyncio.gather(*(item.wait() for item in entered)), 1)
            left.control_event(SessionControl(event="reset"))
            await asyncio.wait_for(stopped[0].wait(), 1)
            self.assertTrue(right.state.current(1))
            self.assertFalse(right_job.done())
            self.assertFalse(left.state.completed)
            await right.state.close()
            await asyncio.gather(left_job, return_exceptions=True)
            self.assertTrue(right_job.cancelled())
            self.assertTrue(stopped[1].is_set())
            self.assertEqual(right.state.usage.providers["test"]["input_tokens"], 7)
            self.assertEqual(right.state.usage.cancelled, 1)
            self.assertFalse(right.state.tasks)
            self.assertFalse(left.state.tasks)
