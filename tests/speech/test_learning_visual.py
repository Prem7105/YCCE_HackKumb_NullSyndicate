import asyncio
import unittest
from unittest.mock import Mock, patch

from learning import Answer, LearningSnapshot, grade_answer, start_viva, teach_back
from providers.chat import ChatProvider
from providers.tts import BulbulTTS
from test_tutor_pipeline import Browser, FakeHTTP, FakeSocket
from tutor import VisualReply, tutor
from visual_intent import parse_visual_intent


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = LearningSnapshot(("ohms_law", "binary_search"), "hi-IN")
        self.viva = start_viva(self.snapshot)
        self.question = self.viva.current

    def test_empty_snapshot_and_supported_completed_topics_only(self):
        self.assertIsNone(start_viva(LearningSnapshot()).current)
        self.assertIsNone(start_viva(LearningSnapshot(("unrecognized_topic",))).current)
        ordered = start_viva(LearningSnapshot(("binary_search", "binary_search")))
        self.assertEqual([question.kind for question in ordered.questions],
                         ["conceptual", "application", "reasoning"])
        self.assertEqual({question.topic for question in ordered.questions}, {"binary_search"})

    def test_correct_answer_advances_and_is_independent(self):
        updated, grade = self.viva.answer("voltage स्थिर है")
        self.assertEqual(grade.attempt.outcome, "independent")
        self.assertEqual(grade.attempt.correctness, "correct")
        self.assertFalse(grade.attempt.hint_used)
        self.assertTrue(grade.question.finished)
        self.assertNotEqual(updated.current.id, self.question.id)
        self.assertEqual(self.viva.current.id, self.question.id)

    def test_wrong_answer_hints_once_and_assisted_retry_keeps_id(self):
        first_viva, first = self.viva.answer("Resistance is constant")
        self.assertEqual((first.attempt.outcome, first.attempt.correctness), ("unresolved", "incorrect"))
        self.assertTrue(first.attempt.hint_used)
        self.assertEqual(first.attempt.retry_count, 0)
        self.assertTrue(first.feedback)
        self.assertEqual(first_viva.current.id, self.question.id)
        after, retry = first_viva.answer("Voltage वही रहता है, voltage constant है")
        self.assertEqual(retry.attempt.outcome, "assisted")
        self.assertEqual(retry.attempt.retry_count, 1)
        self.assertEqual(retry.question.id, self.question.id)
        self.assertTrue(retry.question.finished)
        self.assertIsNotNone(after.current)

    def test_partial_answer_and_failed_retry_receive_different_feedback(self):
        question = start_viva(LearningSnapshot(("binary_search",))).questions[2]
        first = grade_answer(question, "The array is sorted")
        self.assertEqual(first.attempt.correctness, "partial")
        self.assertIn("कुछ हिस्सा", first.feedback)
        self.assertFalse(first.question.finished)
        retry = grade_answer(first.question, "The sorted array still needs both halves")
        self.assertEqual(retry.attempt.outcome, "unresolved")
        self.assertEqual(retry.question.id, first.question.id)
        self.assertTrue(retry.question.finished)
        self.assertIn("तुलना", retry.feedback)
        with self.assertRaises(ValueError):
            grade_answer(retry.question, "another attempt")

    def test_unclear_stt_does_not_consume_a_retry(self):
        unclear = grade_answer(self.question, Answer("Resistance is constant", clear=False))
        self.assertEqual(unclear.attempt.outcome, "ungraded")
        independent = grade_answer(unclear.question, "fixed voltage")
        self.assertEqual(independent.attempt.outcome, "independent")
        hinted = grade_answer(self.question, "fixed resistance")
        unclear = grade_answer(hinted.question, "[inaudible]")
        self.assertEqual(unclear.attempt.outcome, "ungraded")
        self.assertEqual(unclear.attempt.retry_count, 0)
        assisted = grade_answer(unclear.question, "fixed voltage")
        self.assertEqual(assisted.attempt.outcome, "assisted")
        self.assertEqual(assisted.attempt.retry_count, 1)

    def test_numerical_application_accepts_devanagari_and_correct_units(self):
        question = self.viva.questions[1]
        self.assertEqual(grade_answer(question, "१२ volt").attempt.outcome, "independent")
        self.assertEqual(grade_answer(question, "12 amperes").attempt.correctness, "incorrect")
        self.assertEqual(grade_answer(question, "13 volts").attempt.correctness, "incorrect")

    def test_teach_back_misconception_only_resolves_on_transfer_answer(self):
        snapshot = LearningSnapshot(("ohms_law",), "mr-IN")
        challenge = teach_back(snapshot, "Current increases when resistance increases.")
        self.assertEqual(challenge.misconception, "current_increases_with_resistance")
        self.assertIn("Voltage स्थिर", challenge.feedback)
        wrong = grade_answer(challenge.question, "current increases")
        self.assertIsNone(wrong.resolved_concept)
        right = grade_answer(wrong.question, "कमी होतो")
        self.assertEqual(right.resolved_concept, "ohms_law")
        self.assertEqual(right.attempt.outcome, "assisted")
        absent = teach_back(LearningSnapshot(), "Current increases when resistance increases")
        self.assertIsNone(absent.question)


class VisualIntentTests(unittest.TestCase):
    cursor = {"topic": "binary_search", "values": [2, 5, 8, 12], "target": 8, "mid": 1}

    def test_binary_search_start(self):
        self.assertEqual(parse_visual_intent("Explain binary search in 2, 5, 8, 12, 16 for 8."),
                         {"topic": "binary_search", "action": "start", "values": [2, 5, 8, 12, 16], "target": 8})

    def test_hindi_marathi_and_mixed_requests(self):
        for text in (
            "बाइनरी सर्च २, ५, ८ में ८ खोजो",
            "बायनरी सर्च २, ५, ८ मधून ८ शोधा",
            "binary search in two, five, eight for आठ",
        ):
            with self.subTest(text=text):
                result = parse_visual_intent(text)
                self.assertEqual((result["values"], result["target"]), ([2, 5, 8], 8))

    def test_missing_values_target_and_ambiguity(self):
        for text, issue in (
            ("visualize binary search for 8", "missing_values"),
            ("show binary search in 2, 5, 8", "missing_target"),
            ("binary search in 2, 5, 8 for", "missing_target"),
            ("binary search in 2, 5, 8 for 7 or 8", "ambiguous_target"),
            ("binary search in 2, 5 to 8 for 7", "ambiguous_values"),
            ("binary search in 8, 2, 5 for 7", "unsorted_values"),
            ("binary search in " + ", ".join(map(str, range(17))) + " for 7", "array_size"),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_visual_intent(text)["clarification"], issue)

    def test_duplicates_and_decimals_are_kept(self):
        result = parse_visual_intent("binary search in [-2, 3.14, 3.14, 5] for 3.14")
        self.assertEqual(result["values"], [-2, 3.14, 3.14, 5])
        self.assertEqual(result["target"], 3.14)

    def test_cursor_actions_preserve_existing_cursor(self):
        for text, action in (
            ("ruko, mid kaise nikala?", "explain_midpoint"), ("why mid?", "explain_midpoint"),
            ("मागचा step दाखव", "previous"), ("पुढचा step दाखव", "next"),
            ("resume karo", "resume"), ("ruko", "pause"),
            ("सूत्र समझाओ", "explain_formula"), ("code step दाखव", "show_code"),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_visual_intent(text, self.cursor),
                                 {"topic": "binary_search", "action": action})
        self.assertEqual(self.cursor["mid"], 1)
        self.assertEqual(parse_visual_intent("resume karo")["clarification"], "missing_cursor")

    def test_edits_and_unrelated_questions(self):
        self.assertEqual(parse_visual_intent("target change karo", self.cursor)["clarification"], "missing_target")
        self.assertEqual(parse_visual_intent("change target to 12", self.cursor)["target"], 12)
        self.assertEqual(parse_visual_intent("update array to 2, 2, 9", self.cursor)["values"], [2, 2, 9])
        self.assertIsNone(parse_visual_intent("Why is the sky blue?", self.cursor))
        self.assertIsNone(parse_visual_intent("Explain binary search time complexity for 16 items", self.cursor))
        self.assertEqual(parse_visual_intent("Plot a voltage waveform", self.cursor), {"action": "unsupported"})


class TutorIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def run_turn(self, text, *, socket=None, ui=None, http=None, **kwargs):
        socket = socket or FakeSocket()
        ui = ui or Browser()
        http = http or FakeHTTP()
        history = [{"role": "user", "content": text}]
        task = asyncio.create_task(tutor(
            ui, {}, http, 9, "hi-IN", history,
            chat=ChatProvider(http, "sarvam", "chat-key"),
            tts=BulbulTTS({"Api-Subscription-Key": "voice-key"}, connector=socket.connect),
            **kwargs,
        ))
        self.addAsyncCleanup(self.stop, task)
        return task, history, socket, ui, http

    @staticmethod
    async def stop(task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def finish_clause(self, socket):
        text = await socket.outgoing()
        self.assertEqual(text["type"], "text")
        self.assertEqual(await socket.outgoing(), {"type": "flush"})
        socket.audio()
        socket.final()
        return text["data"]["text"]

    async def test_viva_starts_without_chat_and_unclear_attempt_is_ungraded(self):
        snapshot = LearningSnapshot(("ohms_law",))
        task, history, socket, ui, http = await self.run_turn("Mera viva lo", snapshot=snapshot)
        self.assertEqual((await socket.outgoing())["type"], "config")
        prompt = await self.finish_clause(socket)
        result = await asyncio.wait_for(task, 1)
        self.assertEqual(result.turn, 9)
        self.assertEqual(result.viva.current.prompt, prompt)
        self.assertEqual(result.synthesized_text, prompt)
        self.assertEqual(len(history), 1)
        self.assertIsNone(http.request)
        self.assertEqual([event["kind"] for event in ui.events], ["pcm"])

        task, _, socket, _, http = await self.run_turn("Fixed resistance", viva=result.viva, response_clear=False)
        await socket.outgoing()
        self.assertIn("साफ़ नहीं", await self.finish_clause(socket))
        await self.finish_clause(socket)
        graded = await asyncio.wait_for(task, 1)
        self.assertEqual(graded.grade.attempt.outcome, "ungraded")
        self.assertEqual(graded.viva.current.id, result.viva.current.id)
        self.assertIsNone(http.request)

    async def test_teach_back_routes_counterexample_and_resolves_only_after_answer(self):
        snapshot = LearningSnapshot(("ohms_law",))
        task, _, socket, _, http = await self.run_turn(
            "Current increases when resistance increases", snapshot=snapshot, teach_back_active=True,
        )
        await socket.outgoing()
        self.assertIn("Voltage स्थिर", await self.finish_clause(socket))
        result = await asyncio.wait_for(task, 1)
        self.assertEqual(result.teach_back.misconception, "current_increases_with_resistance")
        self.assertIsNone(result.grade)
        self.assertIsNone(http.request)

        task, _, socket, _, _ = await self.run_turn("Current घटता है", transfer=result.teach_back.question)
        await socket.outgoing()
        self.assertEqual(await self.finish_clause(socket), "सही।")
        result = await asyncio.wait_for(task, 1)
        self.assertEqual(result.grade.resolved_concept, "ohms_law")

    async def test_visual_resolver_output_routes_turn_and_never_speaks_card(self):
        resolver = Mock(return_value=VisualReply("बीच की value आठ है।", "mid = 2 | a[mid] = 8"))
        task, history, socket, ui, http = await self.run_turn(
            "binary search in 2, 5, 8 for 8", resolve_visual=resolver,
        )
        await socket.outgoing()
        self.assertEqual(await self.finish_clause(socket), "बीच की value आठ है।")
        result = await asyncio.wait_for(task, 1)
        resolver.assert_called_once_with(9, result.intent, None)
        self.assertEqual(ui.events[-1], {"kind": "card", "turn": 9, "text": "mid = 2 | a[mid] = 8"})
        self.assertEqual(len(history), 1)
        self.assertIsNone(http.request)

    async def test_cancelled_turn_and_late_visual_never_dispatch_card_or_history(self):
        for explicit_cancel in (True, False):
            with self.subTest(explicit_cancel=explicit_cancel):
                active = 9
                socket = FakeSocket(late_on_cancel=True)
                task, history, _, ui, _ = await self.run_turn(
                    "why mid?", socket=socket, paused_cursor=VisualIntentTests.cursor,
                    resolve_visual=lambda *_: VisualReply("यह बीच का index है।", "mid = 2"),
                    is_current=lambda turn: active == turn,
                )
                await socket.outgoing()
                self.assertEqual((await socket.outgoing())["type"], "text")
                self.assertEqual((await socket.outgoing())["type"], "flush")
                await asyncio.wait_for(socket.waiting.wait(), 1)
                if explicit_cancel:
                    task.cancel()
                else:
                    active = 10
                    socket.audio()
                    socket.final()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 1)
                self.assertEqual(ui.events, [])
                self.assertEqual(len(history), 1)
                self.assertTrue(socket.closed)

    async def test_unsupported_and_failed_parse_fall_back_to_speech_only(self):
        for parse_error in (False, True):
            with self.subTest(parse_error=parse_error):
                http = FakeHTTP()
                http.sarvam("Waveform समय के साथ voltage दिखाता है।\n| V(t)")
                http.finish()
                if parse_error:
                    with patch("tutor.parse_visual_intent", side_effect=ValueError), self.assertLogs("tutor"):
                        await self.assert_speech_only(http)
                else:
                    await self.assert_speech_only(http)

    async def assert_speech_only(self, http):
        task, history, socket, ui, _ = await self.run_turn("Plot a voltage waveform", http=http)
        await socket.outgoing()
        self.assertEqual(await self.finish_clause(socket), "Waveform समय के साथ voltage दिखाता है।")
        await asyncio.wait_for(task, 1)
        self.assertEqual([event["kind"] for event in ui.events], ["pcm"])
        self.assertEqual(len(history), 1)
