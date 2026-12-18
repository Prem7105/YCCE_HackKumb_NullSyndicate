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

    def test_single_rendered_sample_can_complete_at_its_start_frame(self):
        state = Session()
        state.start_turn(1)
        clause = state.new_clause(1, "One sample")
        clause.sent_samples = 1
        clause.end_sent = True
        frame = {"session": state.id, "turn": 1, "clause": 1, "frame": 128, "offset": 4}
        self.assertTrue(state.receipt(PlaybackReceipt(event="playback.start", **frame)))
        self.assertFalse(state.receipt(PlaybackReceipt(event="playback.complete", samples=0, **frame)))
        self.assertTrue(state.receipt(PlaybackReceipt(event="playback.complete", samples=1, **frame)))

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

    def test_unanswered_skipped_and_abandoned_questions_do_not_score(self):
        state = Session()
        state.set_mode("viva")
        question = {"prompt": "2 + 2", "topic": "Arithmetic"}
        state.open_question(question, 1, 1)
        self.assertEqual(sum(state.viva_counts().values()), 0)
        state.open_question(question, 2, 1)
        self.assertEqual(state.public_viva()["history"][0]["status"], "abandoned")
        state.set_mode("tutor")
        self.assertEqual(state.public_viva()["history"][1]["status"], "abandoned")
        self.assertEqual(sum(state.viva_counts().values()), 0)
        state.set_mode("viva")
        state.open_question(question, 3, 1)
        state.start_turn(4)
        state.record_answer("5", "unresolved", "test")
        state.set_mode("tutor")
        self.assertEqual(state.viva_counts()["unresolved"], 1)

    def test_original_wrong_answer_survives_attempt_eviction(self):
        state = Session()
        state.set_mode("viva")
        state.open_question({"prompt": "2 + 2", "topic": "Arithmetic", "rubric": "private"}, 1, 1)
        for turn in range(2, 12):
            state.start_turn(turn)
            state.record_answer("5" if turn == 2 else "unclear", "unresolved" if turn == 2 else "ungraded", "test")
        self.assertEqual(state.viva_counts()["unresolved"], 1)
        state.viva["used_hint"] = True
        state.start_turn(12)
        self.assertEqual(state.record_answer("4", "correct", "test"), "assisted")
        row = state.snapshot()["notes"]["viva"][0]
        self.assertEqual((row["original"], row["latest_answer"], row["status"]), ("5", "4", "assisted"))
        self.assertEqual(len(row["attempts"]), 8)
        self.assertEqual(row["correction"], "4")
        self.assertNotIn("rubric", row)

    def test_viva_counts_link_hints_retries_and_single_score(self):
        state = Session()
        state.set_mode("viva")
        state.start_turn(1)
        question = {"prompt": "What is the current?", "topic": "circuits",
                    "expected": {"value": 1, "unit": "ampere"}}
        guide = state.new_clause(1, "What is the current?", viva_question=question)
        guide.sent_samples = 1
        guide.end_sent = True
        mark = {"session": state.id, "turn": 1, "clause": 1}
        self.assertIsNone(state.viva)
        state.receipt(PlaybackReceipt(**mark, event="playback.start", frame=1))
        state.receipt(PlaybackReceipt(**mark, event="playback.complete", frame=2))
        question_id = state.viva["id"]
        state.start_turn(2)
        self.assertEqual(state.record_answer("unknown", "ungraded", "test"), "ungraded")
        self.assertEqual(state.viva_counts()["ungraded"], 1)
        state.start_turn(3)
        hint = state.new_clause(3, "Use Ohm's law", viva_hint_id=question_id)
        hint.sent_samples = 1
        hint.end_sent = True
        mark["turn"] = 3
        state.receipt(PlaybackReceipt(**mark, event="playback.start", frame=10))
        state.receipt(PlaybackReceipt(**mark, event="playback.complete", frame=11))
        state.start_turn(4)
        self.assertEqual(state.record_answer("1 A", "correct", "test"), "assisted")
        self.assertIsNone(state.record_answer("1 A", "correct", "test"))
        self.assertEqual(state.viva_counts()["assisted"], 1)
        self.assertNotIn("expected", state.snapshot()["learning"][0])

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
