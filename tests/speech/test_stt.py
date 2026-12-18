import asyncio
import json
import unittest
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from stt import STTError, SaarasSTT, load_glossary, normalize_terms


class FakeSocket:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.sent = asyncio.Queue()
        self.closed = asyncio.Event()
        self.emit("session.begin", request_id="sarvam-request", config={})

    def emit(self, event, **fields):
        self.incoming.put_nowait(json.dumps({"event": event, **fields}))

    async def recv(self):
        message = await self.incoming.get()
        if isinstance(message, Exception):
            raise message
        return message

    async def send(self, message):
        self.sent.put_nowait(json.loads(message) if isinstance(message, str) else message)

    async def close(self):
        self.closed.set()


class VocabularyTests(unittest.TestCase):
    def test_trim_deduplicate_and_drop_empty_values(self):
        self.assertEqual(normalize_terms([" Ohm ", "ohm", "  ", "Kirchhoff"]),
                         ("Ohm", "Kirchhoff"))

    def test_invalid_terms(self):
        for terms in ([str(i) for i in range(51)], ["a" * 65], [1], "ohm"):
            with self.subTest(terms=terms), self.assertRaises(ValueError):
                normalize_terms(terms)
        self.assertEqual(normalize_terms(["a" * 64]), ("a" * 64,))

    def test_topic_packs(self):
        glossary = load_glossary()
        self.assertEqual(set(glossary), {"circuits", "graph", "graphs", "calculus", "signals",
                                        "complexity", "algebra", "probability", "ml"})
        self.assertIs(glossary["graph"], glossary["graphs"])
        for terms in glossary.values():
            self.assertTrue(terms)
            self.assertEqual(terms, normalize_terms(terms))
            self.assertTrue(any(not term.isascii() for term in terms))


class SaarasTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.connections = []
        self.stt = SaarasSTT("test-key", connector=self.connect_socket,
                             final_timeout=0.08, config_timeout=0.15)
        self.events = self.stt.events()
        self.addAsyncCleanup(self.stt.close)
        self.addAsyncCleanup(self.close_events)
        await self.stt.connect()
        self.socket = self.connections[0][1]
        self.assertEqual((await self.next_event())["event"], "session.begin")

    async def close_events(self):
        await self.events.aclose()

    async def connect_socket(self, url, **kwargs):
        self.assertEqual(kwargs["additional_headers"], {"Api-Subscription-Key": "test-key"})
        socket = FakeSocket()
        self.connections.append((parse_qs(urlsplit(url).query), socket))
        return socket

    async def next_event(self):
        return await asyncio.wait_for(anext(self.events), 1)

    async def outgoing(self, socket=None):
        return await asyncio.wait_for((socket or self.socket).sent.get(), 1)

    async def start_update(self, terms, socket=None):
        task = asyncio.create_task(self.stt.update_terms(terms))
        self.addAsyncCleanup(self.finish_task, task)
        self.assertEqual(await self.outgoing(socket), {"event": "config.update", "keyterms": list(terms)})
        return task

    @staticmethod
    async def finish_task(task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def test_manual_pcm_and_transcripts(self):
        self.assertEqual(self.connections[0][0], {
            "model": ["saaras:v4"], "language_code": ["auto"], "mode": ["codemix"],
            "stream_type": ["fast"], "endpointing": ["manual"], "encoding": ["linear16"],
            "sample_rate": ["16000"],
        })
        await self.stt.send_start(4)
        pcm = b"\x34\x12" * 8001
        await self.stt.send_pcm(4, pcm)
        self.assertEqual(await self.outgoing(), {"event": "speech_start"})
        self.assertEqual(await self.outgoing(), pcm[:16000])
        self.assertEqual(await self.outgoing(), pcm[16000:])
        self.socket.emit("transcript.partial", utterance_idx=0, text="करंट", language="mr-IN")
        self.assertEqual(await self.next_event(), {
            "event": "transcript.partial", "utterance_idx": 0, "text": "करंट",
            "language": "mr-IN", "turn": 4,
        })
        await self.stt.send_end(4)
        self.assertEqual(await self.outgoing(), {"event": "speech_end"})
        self.socket.emit("transcript.final", utterance_idx=0, text="current किती?", language="mr-IN")
        final = await self.next_event()
        self.assertEqual((final["event"], final["text"], final["language"], final["turn"]),
                         ("transcript.final", "current किती?", "mr-IN", 4))

        await self.stt.send_start(5)
        await self.stt.send_end(5)
        self.socket.emit("transcript.final", utterance_idx=0, text="old duplicate")
        self.socket.emit("transcript.final", utterance_idx=1, text="voltage कितना?", language="hi-IN")
        final = await self.next_event()
        self.assertEqual((final["turn"], final["language"], final["text"]),
                         (5, "hi-IN", "voltage कितना?"))
        self.assertEqual(len(self.connections), 1)

    async def test_fifty_terms_then_empty(self):
        terms = tuple(f"term {index}" for index in range(50))
        task = await self.start_update(terms)
        self.assertEqual(self.stt.confirmed_terms, ())
        self.socket.emit("config.updated", applied=["keyterms"])
        self.assertEqual(await task, {"event": "config.updated", "applied": ["keyterms"]})
        task = await self.start_update(())
        self.assertEqual(self.stt.confirmed_terms, terms)
        self.socket.emit("config.updated", applied=["keyterms"])
        await task
        self.assertEqual(self.stt.confirmed_terms, ())

    async def test_invalid_updates_send_nothing(self):
        for terms in ([str(i) for i in range(51)], ["a" * 65]):
            with self.assertRaises(ValueError):
                await self.stt.update_terms(terms)
        self.assertTrue(self.socket.sent.empty())

    async def test_rapid_topic_changes_leave_microphone_unblocked(self):
        first = await self.start_update(("voltage",))
        second = asyncio.create_task(self.stt.update_terms([" Dijkstra ", "dijkstra", ""]))
        self.addAsyncCleanup(self.finish_task, second)
        await self.stt.send_start(1)
        await self.stt.send_pcm(1, b"\x00\x00")
        self.assertEqual(await self.outgoing(), {"event": "speech_start"})
        self.assertEqual(await self.outgoing(), b"\x00\x00")
        self.assertTrue(self.socket.sent.empty())
        self.socket.emit("config.updated", applied=["keyterms"])
        await first
        self.assertEqual(await self.outgoing(), {"event": "config.update", "keyterms": ["Dijkstra"]})
        self.assertEqual(self.stt.confirmed_terms, ("voltage",))
        self.socket.emit("config.updated", applied=["keyterms"])
        await second
        self.assertEqual(self.stt.confirmed_terms, ("Dijkstra",))

    async def test_rejected_update_retains_confirmed_terms(self):
        first = await self.start_update(("gradient",))
        self.socket.emit("config.updated", applied=["keyterms"])
        await first
        rejected = await self.start_update(("derivative",))
        self.socket.emit("error", code="invalid_config", is_fatal=False, message="Rejected")
        with self.assertRaisesRegex(STTError, "invalid_config"):
            await rejected
        self.assertEqual(self.stt.confirmed_terms, ("gradient",))
        subsequent = await self.start_update(("chain rule",))
        self.socket.emit("config.updated", applied=["keyterms"])
        await subsequent

    async def test_documented_key_value_ack_confirms_terms(self):
        task = await self.start_update(("bandwidth",))
        self.socket.emit("config.updated", applied=['keyterms=["bandwidth"]'])
        await task
        self.assertEqual(self.stt.confirmed_terms, ("bandwidth",))

    async def test_other_applied_keys_do_not_confirm_terms(self):
        for applied in (["mode=codemix"], ["keyterms_extra=1"]):
            with self.subTest(applied=applied):
                await self.stt.connect()
                self.socket = self.connections[-1][1]
                task = await self.start_update(("bandwidth",))
                self.socket.emit("config.updated", applied=applied)
                with self.assertRaisesRegex(STTError, "keyterms_not_acknowledged"):
                    await task
                self.assertEqual(self.stt.confirmed_terms, ())

    async def test_update_ack_must_list_keyterms(self):
        task = await self.start_update(("bandwidth",))
        self.socket.emit("config.updated", applied=[])
        with self.assertRaisesRegex(STTError, "keyterms_not_acknowledged"):
            await task
        self.assertEqual(self.stt.confirmed_terms, ())

    async def test_config_timeout_reconnects_with_confirmed_terms(self):
        first = await self.start_update(("किर्चॉफ",))
        self.socket.emit("config.updated", applied=["keyterms"])
        await first
        expired = await self.start_update(("Nyquist",))
        with self.assertRaisesRegex(STTError, "config_timeout"):
            await expired
        await self.stt.connect()
        query, new = self.connections[1]
        self.assertEqual(json.loads(query["keyterms"][0]), ["किर्चॉफ"])
        next_update = await self.start_update(("vertex",), new)
        self.socket.emit("config.updated", applied=["keyterms"])
        await asyncio.wait_for(self.socket.closed.wait(), 1)
        self.assertFalse(next_update.done())
        new.emit("config.updated", applied=["keyterms"])
        await next_update
        self.assertEqual(self.stt.confirmed_terms, ("vertex",))

    async def test_missing_final_retires_stream(self):
        await self.stt.send_start(1)
        await self.stt.send_end(1)
        error = await self.next_event()
        self.assertIsInstance(error, STTError)
        self.assertEqual((error.code, error.turn), ("final_timeout", 1))
        await self.assert_replacement_final()

    async def test_barge_in_before_final_retires_stream(self):
        await self.stt.send_start(1)
        await self.stt.send_end(1)
        await self.assert_replacement_final()

    async def assert_replacement_final(self):
        await self.stt.send_start(2)
        new = self.connections[1][1]
        self.assertEqual((await self.next_event())["event"], "session.begin")
        with self.assertRaisesRegex(STTError, "turn_not_recording"):
            await self.stt.send_pcm(1, b"\x00\x00")
        await self.stt.send_end(2)
        self.socket.emit("transcript.final", utterance_idx=0, text="old stream")
        new.emit("transcript.final", utterance_idx=0, text="new stream")
        final = await self.next_event()
        self.assertEqual((final["turn"], final["text"]), (2, "new stream"))
        await asyncio.wait_for(self.socket.closed.wait(), 1)

    async def test_cancelled_update_invalidates_in_flight_ack(self):
        task = await self.start_update(("convolution",))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.socket.emit("config.updated", applied=["keyterms"])
        await asyncio.wait_for(self.socket.closed.wait(), 1)
        self.assertEqual(self.stt.confirmed_terms, ())
        await self.stt.connect()
        self.assertEqual(len(self.connections), 2)

    async def test_cancelled_audio_send_retires_stream(self):
        await self.stt.send_start(1)
        sending = asyncio.Event()

        async def blocked_send(message):
            sending.set()
            await asyncio.Future()

        self.socket.send = blocked_send
        task = asyncio.create_task(self.stt.send_pcm(1, b"\x00\x00"))
        self.addAsyncCleanup(self.finish_task, task)
        await asyncio.wait_for(sending.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(self.socket.closed.wait(), 1)
        await self.stt.send_start(2)
        self.assertEqual(len(self.connections), 2)

    async def test_fatal_provider_error_preserves_status(self):
        await self.stt.send_start(1)
        self.socket.emit("error", code="quota_exhausted", status_code=429,
                         is_fatal=True, message="Provider detail")
        error = await self.next_event()
        self.assertEqual((error.code, error.status_code, error.turn), ("quota_exhausted", 429, 1))
        await asyncio.wait_for(self.socket.closed.wait(), 1)

    async def test_connection_failure_can_be_retried(self):
        attempts = 0

        async def fail_first_upgrade(url, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                error = OSError("sensitive detail")
                error.response = SimpleNamespace(status_code=429)
                raise error
            return await self.connect_socket(url, **kwargs)

        stt = SaarasSTT("test-key", connector=fail_first_upgrade)
        self.addAsyncCleanup(stt.close)
        with self.assertRaisesRegex(STTError, "^connect_failed$") as failure:
            await stt.connect()
        self.assertEqual(failure.exception.status_code, 429)
        await stt.connect()
        self.assertEqual(attempts, 2)
        self.assertEqual(len(self.connections), 2)

    async def test_close_releases_event_reader(self):
        waiting = asyncio.create_task(self.next_event())
        self.addAsyncCleanup(self.finish_task, waiting)
        await self.stt.close()
        with self.assertRaises(StopAsyncIteration):
            await waiting
        self.assertTrue(self.socket.closed.is_set())
