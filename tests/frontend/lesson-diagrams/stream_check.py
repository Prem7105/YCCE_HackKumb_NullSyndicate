"""Run explicitly against a disposable checkout after applying the integration patch."""
import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(sys.argv.pop(1)).resolve()))
import app
from contracts import PlaybackReceipt

CARD = "@graph[Water cycle;Ocean>Clouds>Rain>Ocean]"


class StreamCheck(unittest.IsolatedAsyncioTestCase):
    async def test_stream(self):
        overflow = CARD[:-1] + " " * (180-len(CARD)) + "]extra"
        for tail, expected, index in [
            ("|"+CARD, CARD, -1),
            (CARD, CARD, -1),
            ("|@map[ऊर्जा;ऊर्जा>गति;ऊर्जा>स्थिति]", "@map[ऊर्जा;ऊर्जा>गति;ऊर्जा>स्थिति]", -1),
            ("|@flow[T;A>B?>Yes:C;B?>No:D]", "@flow[T;A>B?>Yes:C;B?>No:D]", -1),
            ("|F = ma", "F = ma", 0),
            ("|"+overflow, None, 0),
            ("|"+CARD[:-1], None, 0),
            ("|@graph[<svg onload=evil()>", None, 0),
            ("|@oops", None, 0),
            ("|@graph[T;A>B>\ud800]", None, 0),
            ("", None, 0),
        ]:
            with self.subTest(tail=tail):
                spoken, calls = [], []
                first_audio = asyncio.Event()
                first = "Water evaporates from the ocean."
                last = "It forms clouds and returns as rain."

                class Chat:
                    name = "fixture"

                    async def stream_response(self, messages, max_tokens):
                        calls.append((messages[0]["content"], max_tokens))
                        yield first + " "
                        await asyncio.wait_for(first_audio.wait(), 2)
                        yield last
                        for char in tail:
                            yield char

                    def get_usage(self):
                        return {}

                    async def cancel(self):
                        pass

                class Speech:
                    async def connect(self, language, pace):
                        pass

                    async def stream_audio(self, text):
                        spoken.append(text)
                        yield "AAA="
                        first_audio.set()

                    async def close(self):
                        pass

                    async def cancel(self):
                        pass

                voice = app.VoiceConnection(None, {}, None)
                state = voice.state
                state.start_turn(1)
                state.question = "Draw the water cycle"
                state.recognition = "idle"
                with patch.object(voice, "make_chat", return_value=Chat()), \
                        patch.object(app, "speech_factory", return_value=Speech()):
                    await voice.stream_tutor(1, "en-IN", ("sarvam", "fixture"))
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][1], 384)
                for kind in ("@map[", "@flow[", "@graph["):
                    self.assertIn(kind, calls[0][0])
                self.assertEqual(spoken, [first, last])
                self.assertEqual([m["text"] for m in voice.media if m["kind"] == "pcm"], spoken)
                clauses = list(state.clauses.values())
                cards = [(m["session"], m["turn"], m["clause"], m["text"])
                         for m in voice.media if m["kind"] == "card"]
                self.assertEqual(cards, [(state.id, 1, clauses[index].clause, expected)] if expected else [])
                for c in clauses:
                    c.end_sent = True
                    c.sent_samples = c.samples
                    for phase in ["start", "complete"]:
                        self.assertTrue(state.receipt(PlaybackReceipt(
                            session=state.id, turn=1, clause=c.clause, event="playback."+phase,
                            frame=128*c.clause, offset=0)))
                self.assertIn(last, str(state.full_history()))
                for history in (state.history(), state.full_history(), state.completed):
                    self.assertNotIn("@", str(history))
                    self.assertNotIn("|", str(history))

    def test_subject_gate(self):
        state = app.VoiceConnection(None, {}, None).state
        state.start_turn(1)
        for question in ["Draw the water cycle", "जलचक्र समझाओ", "Show a machine learning diagram",
                         "Draw a flowchart for even or odd numbers", "Diagram of photosynthesis"]:
            state.question = question
            self.assertTrue(app.stem_scope.allowed(state, app.classify(question, (), mode=state.mode)))
            self.assertFalse(app.needs_structured_reply(question))
        state.question = "Tell me a joke about the water cycle"
        self.assertFalse(app.stem_scope.allowed(state, app.classify(state.question, (), mode=state.mode)))


if __name__ == "__main__":
    unittest.main()
