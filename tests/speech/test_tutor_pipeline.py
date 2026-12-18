import asyncio
import json
import os
import unittest
from contextlib import aclosing, asynccontextmanager
from unittest.mock import patch

from providers.chat import ChatProvider, TokenUsage
from providers.clauses import ClauseChunker
from providers.errors import ProviderError
from providers.pipeline import tutor
from providers.tts import BulbulTTS


class FakeHTTP:
    def __init__(self, status=200):
        self.status_code = status
        self.lines = asyncio.Queue()
        self.request = None
        self.closed = asyncio.Event()

    @asynccontextmanager
    async def stream(self, method, url, **kwargs):
        self.request = (method, url, kwargs)
        try:
            yield self
        finally:
            self.closed.set()

    async def aiter_lines(self):
        while (line := await self.lines.get()) is not None:
            yield line

    def packet(self, packet):
        frame = packet if isinstance(packet, str) else json.dumps(packet, ensure_ascii=False)
        self.lines.put_nowait(f"data: {frame}")
        self.lines.put_nowait("")

    def sarvam(self, text):
        self.packet({"choices": [{"delta": {"content": text}}]})

    def finish(self, sarvam=True):
        if sarvam:
            self.packet("[DONE]")
        self.lines.put_nowait(None)


class FakeSocket:
    def __init__(self, *, late_on_cancel=False):
        self.incoming = asyncio.Queue()
        self.sent = asyncio.Queue()
        self.waiting = asyncio.Event()
        self.closed = False
        self.late_on_cancel = late_on_cancel

    async def connect(self, url, **kwargs):
        self.request = (url, kwargs)
        return self

    async def send(self, message):
        self.sent.put_nowait(json.loads(message))

    async def recv(self):
        self.waiting.set()
        try:
            return await self.incoming.get()
        except asyncio.CancelledError:
            if not self.late_on_cancel:
                raise
            return json.dumps({"type": "audio", "data": {"audio": "AgA="}})

    async def close(self):
        self.closed = True

    def audio(self, payload="AQA="):
        self.incoming.put_nowait(json.dumps({"type": "audio", "data": {
            "audio": payload, "content_type": "audio/pcm",
        }}))

    def final(self):
        self.incoming.put_nowait(json.dumps({"type": "event", "data": {"event_type": "final"}}))

    async def outgoing(self):
        return await asyncio.wait_for(self.sent.get(), 1)


class Browser:
    def __init__(self):
        self.events = []
        self.arrived = asyncio.Queue()

    async def send_json(self, event):
        self.events.append(event)
        self.arrived.put_nowait(event)

    async def receive(self):
        return await asyncio.wait_for(self.arrived.get(), 1)


async def collect(stream):
    async with aclosing(stream):
        return [event async for event in stream]


class ChatTests(unittest.IsolatedAsyncioTestCase):
    async def test_sarvam_hindi_text_and_reported_usage(self):
        http = FakeHTTP()
        http.packet({"choices": [{"delta": {"reasoning_content": "hidden"}}]})
        http.sarvam("करंट घटता है।")
        http.packet({"choices": [], "usage": {
            "prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 0}, "reasoning_tokens": 2,
        }})
        http.finish()
        provider = ChatProvider(http, "sarvam", "sarvam-key")
        events = await collect(provider.stream("Hindi", [{"role": "user", "content": "क्यों?"}]))
        self.assertEqual([event.text for event in events], ["करंट घटता है।", ""])
        self.assertEqual(events[-1].usage, TokenUsage(12, 8, 20, 0, 2))
        _, url, request = http.request
        self.assertEqual(url, "https://api.sarvam.ai/v2/chat/completions")
        self.assertEqual(request["headers"], {"Api-Subscription-Key": "sarvam-key"})
        self.assertEqual(request["json"]["model"], "sarvam-105b-conversations")
        self.assertEqual(request["json"]["stream_options"], {"include_usage": True})
        self.assertTrue(http.closed.is_set())

    async def test_gemini_marathi_mixed_response_is_progressive(self):
        http = FakeHTTP()
        with patch.dict(os.environ, {"CHAT_PROVIDER": "gemini", "GEMINI_API_KEY": "gemini-key"}, clear=True):
            provider = ChatProvider.from_env(http, {"Api-Subscription-Key": "sarvam-key"})
        history = [{"role": "assistant", "content": "old"},
                   {"role": "user", "content": "Resistance काय आहे?"}]
        http.packet({"candidates": [{"content": {"parts": [
            {"text": "internal", "thought": True}, {"text": "Resistance वाढला "},
        ]}}]})
        async with aclosing(provider.stream("Marathi", history)) as stream:
            first = await asyncio.wait_for(anext(stream), 1)
            self.assertEqual(first.text, "Resistance वाढला ")
            http.packet({"candidates": [{"content": {"parts": [{"text": "तर current कमी होतो."}]},
                                         "finishReason": "STOP"}],
                         "usageMetadata": {"promptTokenCount": 9, "totalTokenCount": 19}})
            http.finish(sarvam=False)
            rest = [event async for event in stream]
        self.assertEqual(rest[0].text, "तर current कमी होतो.")
        self.assertEqual(rest[0].usage, TokenUsage(input_tokens=9, total_tokens=19))
        _, url, request = http.request
        self.assertTrue(url.endswith("/gemini-3.1-flash-lite:streamGenerateContent?alt=sse"))
        self.assertEqual(request["headers"], {"x-goog-api-key": "gemini-key"})
        self.assertEqual(request["json"]["systemInstruction"], {"parts": [{"text": "Marathi"}]})
        self.assertEqual(request["json"]["contents"], [{"role": "user", "parts": [{"text": history[1]["content"]}]}])

    async def test_missing_usage_stays_unknown(self):
        http = FakeHTTP()
        http.sarvam("Text")
        http.finish()
        events = await collect(ChatProvider(http, "sarvam", "key").stream("system", []))
        self.assertIsNone(events[0].usage)

    async def test_quota_timeout_and_malformed_frames(self):
        for provider, http, packet, failure in (
            ("sarvam", FakeHTTP(402), None, "quota"),
            ("gemini", FakeHTTP(429), None, "quota"),
            ("gemini", FakeHTTP(), {"error": {"status": "RESOURCE_EXHAUSTED", "code": 429}}, "quota"),
            ("sarvam", FakeHTTP(), "{bad", "malformed_response"),
            ("gemini", FakeHTTP(), {"candidates": 123}, "malformed_response"),
            ("sarvam", FakeHTTP(), None, "timeout"),
        ):
            with self.subTest(provider=provider, failure=failure):
                if packet is not None:
                    http.packet(packet)
                with self.assertRaisesRegex(ProviderError, failure):
                    await collect(ChatProvider(http, provider, "key", timeout=0.04).stream("system", []))
                self.assertTrue(http.closed.is_set())

    async def test_incomplete_stream_and_cancelled_read_close_response(self):
        http = FakeHTTP()
        http.sarvam("Partial")
        http.finish(sarvam=False)
        with self.assertRaisesRegex(ProviderError, "incomplete_stream"):
            await collect(ChatProvider(http, "sarvam", "key").stream("system", []))
        http = FakeHTTP()
        http.sarvam("Partial")
        first = asyncio.Event()

        async def read():
            async with aclosing(ChatProvider(http, "sarvam", "key").stream("system", [])) as stream:
                async for _ in stream:
                    first.set()

        task = asyncio.create_task(read())
        await asyncio.wait_for(first.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(http.closed.is_set())


class ClauseTests(unittest.TestCase):
    def test_split_decimal_units_abbreviations_and_formula(self):
        chunker = ClauseChunker("mr-IN")
        self.assertEqual(chunker.feed("उदा. Dr. Rao म्हणतात वेग 3."), [])
        self.assertEqual(chunker.feed("14 m/s आहे आणि वजन 5 kg आहे. "),
                         ["उदा. Dr. Rao म्हणतात वेग 3.14 m/s आहे आणि वजन 5 kg आहे."])
        self.assertEqual(chunker.feed("(2 + 3.5) × 4 = 22. "), ["(2 अधिक 3.5) गुणिले 4 बरोबर 22."])
        self.assertEqual(chunker.finish(), [])

    def test_split_card_marker_and_structured_content(self):
        chunker = ClauseChunker("hi-IN")
        self.assertEqual(chunker.feed("**Binary search** आधा हिस्सा छोड़ता है।\n``"),
                         ["Binary search आधा हिस्सा छोड़ता है।"])
        self.assertEqual(chunker.feed("`python\nreturn a[mid]\n```\n"), [])
        self.assertEqual(chunker.feed('{"label":"do not speak | this"}\n'), [])
        self.assertEqual(chunker.feed("|"), [])
        self.assertEqual(chunker.feed(" low = mid + 1 | upper"), [])
        self.assertEqual(chunker.card, "low = mid + 1 | upper")

    def test_speech_only_and_code_only(self):
        chunker = ClauseChunker("hi-IN")
        self.assertEqual(chunker.feed("समझने के लिए एक example लेते हैं"), [])
        self.assertEqual(chunker.finish(), ["समझने के लिए एक example लेते हैं"])
        self.assertFalse(chunker.card)
        chunker = ClauseChunker("hi-IN")
        self.assertEqual(chunker.feed('print("hello!")'), [])
        self.assertEqual(chunker.finish(), [])


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    def voice(self, socket, timeout=1):
        with patch.dict(os.environ, {}, clear=True):
            return BulbulTTS({"Api-Subscription-Key": "voice-key"}, connector=socket.connect, timeout=timeout)

    async def start(self, ui, turn, http, socket, **kwargs):
        history = [{"role": "user", "content": "Explain voltage"}]
        task = asyncio.create_task(tutor(ui, {}, http, turn, "mr-IN", history,
                                        chat=ChatProvider(http, "sarvam", "chat-key"),
                                        tts=self.voice(socket), **kwargs))
        self.addAsyncCleanup(self.cancel_task, task)
        return task, history

    @staticmethod
    async def cancel_task(task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def assert_clause(self, socket, text):
        self.assertEqual(await socket.outgoing(), {"type": "text", "data": {"text": text}})
        self.assertEqual(await socket.outgoing(), {"type": "flush"})

    async def test_llm_and_tts_overlap_emit_pcm_before_chat_finishes(self):
        http, socket, ui = FakeHTTP(), FakeSocket(), Browser()
        task, history = await self.start(ui, 7, http, socket)
        config = await socket.outgoing()
        self.assertEqual(config["type"], "config")
        self.assertEqual(config["data"]["language_code"], "mr-IN")
        self.assertEqual(config["data"]["speaker"], "neha_mr_narration")
        self.assertEqual(config["data"]["speech_sample_rate"], 16000)
        self.assertEqual(config["data"]["output_audio_codec"], "linear16")
        self.assertIn("send_completion_event=true", socket.request[0])
        http.sarvam("Voltage म्हणजे potential difference आहे।")
        await self.assert_clause(socket, "Voltage म्हणजे potential difference आहे।")
        socket.audio()
        self.assertEqual(await ui.receive(), {"kind": "pcm", "turn": 7, "audio": "AQA="})
        self.assertFalse(http.closed.is_set())
        socket.final()
        http.sarvam("\n| V = I × R")
        http.packet({"choices": [], "usage": {"total_tokens": 31}})
        http.finish()
        result = await asyncio.wait_for(task, 1)
        self.assertEqual(result.usage, TokenUsage(total_tokens=31))
        self.assertEqual(await ui.receive(), {"kind": "card", "turn": 7, "text": "V = I × R"})
        self.assertEqual(history[-1]["content"], "Voltage म्हणजे potential difference आहे।")
        self.assertTrue(socket.closed)

    async def test_each_clause_waits_for_its_synthesis_final(self):
        http, socket, ui = FakeHTTP(), FakeSocket(), Browser()
        task, _ = await self.start(ui, 10, http, socket)
        await socket.outgoing()
        http.sarvam("Resistance वाढला। Current कमी झाला।")
        http.finish()
        await self.assert_clause(socket, "Resistance वाढला।")
        socket.audio()
        socket.audio("AgA=")
        self.assertEqual((await ui.receive())["audio"], "AQA=")
        self.assertEqual((await ui.receive())["audio"], "AgA=")
        self.assertTrue(socket.sent.empty())
        socket.final()
        await self.assert_clause(socket, "Current कमी झाला।")
        socket.audio("AwA=")
        socket.final()
        await asyncio.wait_for(task, 1)
        self.assertEqual(ui.events[-1], {"kind": "pcm", "turn": 10, "audio": "AwA="})

    async def test_connection_preparation_and_chat_can_overlap(self):
        http, socket, ui = FakeHTTP(), FakeSocket(), Browser()
        connecting = asyncio.Event()
        release = asyncio.Event()

        async def connect(url, **kwargs):
            connecting.set()
            await release.wait()
            return await socket.connect(url, **kwargs)

        task = asyncio.create_task(tutor(
            ui, {}, http, 10, "hi-IN", [{"role": "user", "content": "Voltage?"}],
            chat=ChatProvider(http, "sarvam", "chat-key"),
            tts=BulbulTTS({"Api-Subscription-Key": "voice-key"}, connector=connect),
        ))
        self.addAsyncCleanup(self.cancel_task, task)
        await asyncio.wait_for(connecting.wait(), 1)
        http.sarvam("Voltage बढ़ता है।")
        http.finish()
        await asyncio.wait_for(http.closed.wait(), 1)
        self.assertFalse(task.done())
        release.set()
        await socket.outgoing()
        await self.assert_clause(socket, "Voltage बढ़ता है।")
        socket.audio()
        socket.final()
        await asyncio.wait_for(task, 1)

    async def test_two_interruptions_drop_late_pcm_and_cards(self):
        ui = Browser()
        for turn in (1, 2):
            http, socket = FakeHTTP(), FakeSocket(late_on_cancel=True)
            task, history = await self.start(ui, turn, http, socket)
            await socket.outgoing()
            http.sarvam("करंट कमी होतो।\n| I = V/R")
            await self.assert_clause(socket, "करंट कमी होतो।")
            await asyncio.wait_for(socket.waiting.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 1)
            self.assertTrue(socket.closed)
            self.assertTrue(http.closed.is_set())
            self.assertEqual(len(history), 1)
            self.assertEqual(ui.events, [])
        http, socket = FakeHTTP(), FakeSocket()
        task, _ = await self.start(ui, 3, http, socket)
        http.sarvam("पुन्हा समजून घेऊया।")
        http.finish()
        socket.audio()
        socket.final()
        await asyncio.wait_for(task, 1)
        self.assertEqual(ui.events, [{"kind": "pcm", "turn": 3, "audio": "AQA="}])

    async def test_stale_turn_callback_rejects_audio_before_task_cancel(self):
        http, socket, ui = FakeHTTP(), FakeSocket(), Browser()
        active = 8
        task, history = await self.start(ui, 8, http, socket, is_current=lambda turn: turn == active)
        await socket.outgoing()
        http.sarvam("Voltage समजावून घेऊया।\n| V")
        await self.assert_clause(socket, "Voltage समजावून घेऊया।")
        active = 9
        socket.audio()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        self.assertEqual(ui.events, [])
        self.assertEqual(len(history), 1)
        self.assertTrue(socket.closed)

    async def test_tts_timeout_and_final_without_audio(self):
        for finish, failure in ((False, "timeout"), (True, "missing_audio")):
            with self.subTest(failure=failure):
                socket = FakeSocket()
                if finish:
                    socket.final()
                with self.assertRaisesRegex(ProviderError, failure):
                    async with self.voice(socket, timeout=0.04).connect("hi-IN", 16000) as voice:
                        await collect(voice.synthesize("करंट घटता है।"))
                self.assertTrue(socket.closed)
