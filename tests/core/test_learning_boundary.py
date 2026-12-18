import asyncio
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import app
from contracts import PlaybackReceipt
from session import Session


def member3_modules(*, payload=None, grade=None, snapshot=None):
    package = types.ModuleType("providers")
    package.__path__ = []
    core = types.ModuleType("providers.core")
    core.viva_question_payload = payload or (lambda question: {
        "topic": "binary search", "prompt": "Why must it be sorted?",
        "rubric": "private rubric", "hint": "private hint",
        "speech_question": question,
    })
    core.grade_viva_record = grade
    core.learning_snapshot = snapshot or (lambda state: object())
    learning = types.ModuleType("learning")
    learning.Answer = lambda text, clear=True: SimpleNamespace(text=text, clear=clear)
    learning.teach_back = lambda state, answer: None
    return {"providers": package, "providers.core": core, "learning": learning}


class LearningBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_published_transfer_grades_once_and_corrects_only_after_receipt(self):
        try:
            from learning import Answer, LearningSnapshot, teach_back
            from providers.core import viva_question_payload
        except ImportError:
            self.skipTest("Requires the integrated Indic learning adapter")
        proposal = teach_back(LearningSnapshot(("ohms_law",), "hi-IN"),
                              Answer("Current increases when resistance increases at fixed voltage"))
        self.assertIsNotNone(proposal.question)
        connection = app.VoiceConnection(None, {}, None)
        state = connection.state
        state.mode = "teach_back"
        state.start_turn(1)
        payload = viva_question_payload(proposal.question)
        payload["transfer_misconception"] = proposal.misconception
        state.open_question(payload, 1, 1)
        state.start_turn(2)
        state.question = "Current decreases when resistance increases at fixed voltage"
        connection.speak_local = AsyncMock()
        await connection.learning_reply(2, "hi-IN", ("sarvam", "model", "key", None))
        await connection.learning_reply(2, "hi-IN", ("sarvam", "model", "key", None))
        self.assertEqual(len(state.viva["attempts"]), 1)
        self.assertEqual(state.viva["status"], "independent")
        self.assertNotIn(proposal.misconception, state.snapshot()["corrected_misconceptions"])
        details = connection.speak_local.await_args_list[0].kwargs
        clause = state.new_clause(2, "Correct.", correction=details["correction"])
        clause.sent_samples, clause.end_sent = 1, True
        for event, frame in (("playback.start", 1), ("playback.complete", 2)):
            state.receipt(PlaybackReceipt(event=event, session=state.id, turn=2,
                                          clause=clause.clause, frame=frame, offset=0))
        self.assertIn(proposal.misconception, state.snapshot()["corrected_misconceptions"])

    async def test_legacy_tutor_question_activates_only_after_receipt(self):
        question = object()

        async def tutor(output, headers, http, turn, lang, history, *, session_id=None,
                        snapshot=None, retry=False, on_attempt=None, is_current=None):
            self.assertIsNotNone(snapshot)
            await output.send_json({"kind": "pcm", "audio": "AQI="})
            history.append({"role": "assistant", "content": "Why must it be sorted?"})
            return SimpleNamespace(
                voice=SimpleNamespace(usage={"input_tokens": 3}),
                viva=SimpleNamespace(current=question),
            )

        connection = app.VoiceConnection(None, {}, None)
        connection.state.start_turn(1)
        config = ("sarvam-legacy", "model", "key", None)
        with patch.dict(sys.modules, member3_modules()), \
             patch.object(app, "USE_INDIC_ADAPTERS", True), \
             patch.object(app, "tutor", tutor):
            await connection.legacy_reply(1, "hi-IN", config)

        self.assertEqual(connection.state.mode, "tutor")
        self.assertIsNone(connection.state.viva)
        clause = connection.state.clauses[1]
        self.assertIs(clause.viva_question["speech_question"], question)
        clause.sent_samples = 1
        clause.end_sent = True
        connection.state.receipt(PlaybackReceipt(
            event="playback.start", session=connection.state.id, turn=1,
            clause=1, frame=10, offset=0,
        ))
        connection.state.receipt(PlaybackReceipt(
            event="playback.complete", session=connection.state.id, turn=1,
            clause=1, frame=20, offset=0,
        ))
        public = connection.state.snapshot()
        self.assertEqual(public["mode"], "viva")
        self.assertEqual(public["viva"]["prompt"], "Why must it be sorted?")
        self.assertNotIn("private rubric", str(public))
        self.assertNotIn("private hint", str(public))
        self.assertNotIn("speech_question", str(public))

    async def test_adapter_question_is_graded_once_by_core_owner(self):
        grades = []
        updated_question = SimpleNamespace(finished=True)

        def grade(active, response, *, clear=True):
            grades.append((active["id"], response, clear))
            return SimpleNamespace(
                question=updated_question,
                attempt=SimpleNamespace(outcome="independent", hint_used=False),
                feedback="Correct.", resolved_concept=None,
            )

        connection = app.VoiceConnection(None, {}, None)
        state = connection.state
        state.mode = "viva"
        state.start_turn(1)
        state.open_question({
            "topic": "binary search", "prompt": "Why must it be sorted?",
            "rubric": "private", "hint": "private",
            "speech_question": object(),
        }, 1, 1)
        state.start_turn(2)
        state.question = "It must be sorted"
        connection.speak_local = AsyncMock()

        with patch.dict(sys.modules, member3_modules(grade=grade)):
            await connection.learning_reply(2, "hi-IN", ("sarvam", "model", "key", None))
            # The same turn cannot be graded again if an upstream callback repeats.
            await connection.learning_reply(2, "hi-IN", ("sarvam", "model", "key", None))

        self.assertEqual(grades, [("1:1", "It must be sorted", True)])
        self.assertEqual(state.viva["status"], "independent")
        self.assertIs(state.viva["speech_question"], updated_question)
        self.assertEqual(state.viva_counts()["independent"], 1)
        self.assertNotIn("private", str(state.snapshot()))

    async def test_interrupted_adapter_prompt_never_becomes_active_or_completed(self):
        state = Session()
        state.start_turn(1)
        clause = state.new_clause(1, "Why must it be sorted?", viva_question={
            "topic": "binary search", "prompt": "Why must it be sorted?",
            "rubric": "private", "hint": "private", "speech_question": object(),
        })
        clause.sent_samples = 1
        clause.end_sent = True
        self.assertTrue(state.receipt(PlaybackReceipt(
            event="playback.start", session=state.id, turn=1, clause=clause.clause,
            frame=10, offset=0,
        )))
        state.start_turn(2)
        self.assertFalse(state.receipt(PlaybackReceipt(
            event="playback.complete", session=state.id, turn=1, clause=clause.clause,
            frame=20, offset=0,
        )))
        self.assertEqual(state.mode, "tutor")
        self.assertIsNone(state.viva)
        self.assertEqual(list(state.completed), [])
        self.assertEqual(len(state.interrupted), 1)

    async def test_teach_back_progress_requires_answer_and_receipt_for_completion(self):
        connection = app.VoiceConnection(None, {}, None)
        state = connection.state
        state.mode = "teach_back"
        state.start_turn(1)
        state.question = "Current decreases when resistance rises at fixed voltage."
        connection.request_json = AsyncMock(return_value={
            "result": "correct", "feedback": "Good explanation.", "misconception": "",
        })
        connection.speak_local = AsyncMock()
        self.assertEqual(list(state.learning), [])

        await connection.learning_reply(1, "hi-IN", ("sarvam", "model", "key", None))

        self.assertEqual(len(state.learning), 1)
        self.assertEqual(state.learning[0]["status"], "correct")
        self.assertEqual(list(state.completed), [])  # feedback has no playback receipt

    async def test_member3_teach_back_proposal_enters_core_after_prompt_receipt(self):
        question = SimpleNamespace(prompt="Why does current fall?", topic="Ohm's law")
        proposal = SimpleNamespace(question=question, misconception="current_increases_with_resistance")
        modules = member3_modules(
            payload=lambda item: {"topic": item.topic, "prompt": item.prompt,
                                  "rubric": "private rubric", "hint": "private hint",
                                  "speech_question": item},
            snapshot=lambda state: object(),
        )
        modules["learning"].teach_back = lambda state, answer: proposal
        connection = app.VoiceConnection(None, {}, None)
        state = connection.state
        state.mode = "teach_back"
        state.start_turn(2)
        state.question = "Resistance rises while voltage is fixed."
        connection.speak_local = AsyncMock()

        with patch.dict(sys.modules, modules):
            await connection.learning_reply(2, "hi-IN", ("sarvam", "model", "key", None))

        args, kwargs = connection.speak_local.await_args
        payload = kwargs["viva_question"]
        self.assertEqual(args[2], question.prompt)
        self.assertIs(payload["speech_question"], question)
        self.assertEqual(payload["transfer_misconception"], proposal.misconception)
        self.assertIsNone(state.viva)  # proposal is not active before playback

        clause = state.new_clause(2, question.prompt, viva_question=payload)
        clause.sent_samples = 1
        clause.end_sent = True
        state.receipt(PlaybackReceipt(event="playback.start", session=state.id,
                                      turn=2, clause=clause.clause, frame=1, offset=0))
        state.receipt(PlaybackReceipt(event="playback.complete", session=state.id,
                                      turn=2, clause=clause.clause, frame=2, offset=0))
        self.assertEqual(state.mode, "teach_back")
        self.assertEqual(state.viva["id"], f"2:{clause.clause}")
        public = state.snapshot()
        self.assertNotIn("private rubric", str(public))
        self.assertNotIn("private hint", str(public))
        self.assertNotIn("transfer_misconception", str(public))

    async def test_core_learning_modes_do_not_invoke_legacy_tutor_grader(self):
        connection = app.VoiceConnection(None, {}, None)
        state = connection.state
        state.mode = "viva"
        state.start_turn(1)
        state.question = "Explain binary search"
        connection.learning_reply = AsyncMock()
        connection.legacy_reply = AsyncMock(side_effect=AssertionError("second learning owner"))

        await connection.respond(1, "hi-IN")

        connection.learning_reply.assert_awaited_once()
        connection.legacy_reply.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
