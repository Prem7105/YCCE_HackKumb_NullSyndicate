import asyncio
import unittest

from contracts import PlaybackReceipt
from session import Session


class SessionTests(unittest.IsolatedAsyncioTestCase):
    def test_isolation_expiry_and_reset(self):
        left, right = Session(idle_seconds=1), Session()
        self.assertNotEqual(left.id, right.id)
        self.assertFalse(left.accepts(right.id))
        left.topic = "Circuits"
        left.start_turn(3)
        self.assertIsNone(right.topic)
        self.assertTrue(left.expired(left.last_activity + 1))
        left.reset()
        self.assertIsNone(left.topic)
        self.assertFalse(left.current(3))
        self.assertFalse(left.start_turn(3))
        self.assertTrue(left.start_turn(4))

    def test_receipts_and_interruption(self):
        state = Session()
        state.start_turn(1)
        finished = state.new_clause(1, "Heard")
        finished.sent_samples = 10
        finished.end_sent = True
        marks = dict(session=state.id, turn=1, clause=1, frame=10)
        self.assertFalse(state.receipt(PlaybackReceipt(event="playback.complete", **marks)))
        self.assertTrue(state.receipt(PlaybackReceipt(event="playback.start", **marks)))
        marks["frame"] = 20
        self.assertTrue(state.receipt(PlaybackReceipt(event="playback.complete", **marks)))
        self.assertFalse(state.receipt(PlaybackReceipt(event="playback.complete", **marks)))
        next_clause = state.new_clause(1, "Cut", scene={"step": 1})
        next_clause.sent_samples = 10
        marks["clause"] = 2
        self.assertTrue(state.receipt(PlaybackReceipt(event="playback.start", **marks)))
        state.start_turn(2)
        self.assertFalse(state.receipt(PlaybackReceipt(event="playback.complete", **marks)))
        self.assertEqual(state.visible, {"step": 1})
        self.assertEqual([clause["text"] for clause in state.completed], ["Heard"])
        self.assertEqual(len(state.interrupted), 1)

    async def test_generation_and_tts_cleanup(self):
        state = Session()
        state.start_turn(1)
        generation = state.register(asyncio.sleep(30))
        tts = state.register(asyncio.sleep(30), tts=True)
        state.start_turn(2)
        state.start_turn(3)
        await state.close()
        self.assertTrue(generation.cancelled())
        self.assertTrue(tts.cancelled())

    def test_vocabulary_transactions(self):
        state = Session()
        self.assertEqual(state.begin_terms(["BFS"], None), 1)
        self.assertIsNone(state.begin_terms(["DFS"], 2))
        self.assertFalse(state.confirm_terms(2))
        self.assertEqual(state.terms, [])
        self.assertTrue(state.confirm_terms(1))
        self.assertEqual(state.terms, ["BFS"])
        self.assertEqual(state.begin_terms([], 2), 2)
        self.assertTrue(state.confirm_terms(2))
        self.assertEqual(state.terms, [])

    def test_usage_and_misconceptions(self):
        state = Session()
        state.usage.record("sarvam", {"total_tokens": 10})
        state.usage.record("sarvam", {})
        self.assertEqual(state.usage.providers["sarvam"]["total_tokens"], 10)
        self.assertIsNone(state.usage.providers["sarvam"]["input_tokens"])
        self.assertEqual(state.usage.providers["sarvam"]["unknown_usage"], 2)
        state.remember_misconception("  Ohm's  law ")
        state.remember_misconception("ohm's law", True)
        self.assertEqual(state.misconceptions, {"ohm's law": True})
