import asyncio
import csv
import json
import unittest
from contextlib import aclosing
from pathlib import Path

from providers.chat import ChatProvider
from providers.core import CoreChat
from providers.errors import ProviderError
from test_tutor_pipeline import FakeHTTP, collect


class AttemptTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_usage_snapshots_preserve_fields_without_adding_subcounts(self):
        http = FakeHTTP()
        http.packet({"usageMetadata": {"promptTokenCount": 10, "cachedContentTokenCount": 4}})
        http.packet({"candidates": [{"content": {"parts": [{"text": "Voltage"}]}, "finishReason": "STOP"}],
                     "usageMetadata": {"candidatesTokenCount": 3, "thoughtsTokenCount": 2, "totalTokenCount": 15}})
        http.finish(sarvam=False)
        attempts = []
        chat = CoreChat(http, {}, ("gemini", "gemini-3.1-flash-lite", "test-key", None),
                        session_id="session-a", turn_id=4, on_attempt=attempts.append)
        self.assertEqual(await collect(chat.stream_response([{"role": "user", "content": "Voltage?"}], 80)),
                         ["Voltage"])
        self.assertEqual(len(attempts), 1)
        record = chat.get_attempt()
        self.assertEqual(record, attempts[0])
        self.assertEqual({key: record[key] for key in ("session_id", "turn_id", "provider", "model", "status", "retry")},
                         {"session_id": "session-a", "turn_id": 4, "provider": "gemini",
                          "model": "gemini-3.1-flash-lite", "status": "ok", "retry": False})
        self.assertEqual(record["usage"], {"input_tokens": 10, "output_tokens": 3, "total_tokens": 15,
                                          "cached_tokens": 4, "reasoning_tokens": 2,
                                          "repeated_context_tokens": None})

    async def test_failed_request_and_retry_have_separate_ids_and_no_usage_carryover(self):
        attempts = []
        for retry, http in ((False, FakeHTTP(429)), (True, FakeHTTP())):
            if retry:
                http.sarvam("ready")
                http.packet({"choices": [], "usage": {"total_tokens": 7}})
                http.finish()
            stream = ChatProvider(http, "sarvam", "test-key").stream(
                "Tutor", [], session_id="s1", turn_id=8, retry=retry, on_attempt=attempts.append,
            )
            if retry:
                await collect(stream)
            else:
                with self.assertRaisesRegex(ProviderError, "quota"):
                    await collect(stream)
        first, second = (attempt.as_record() for attempt in attempts)
        self.assertNotEqual(first["attempt_id"], second["attempt_id"])
        self.assertEqual((first["status"], first["retry"]), ("error", False))
        self.assertEqual((second["status"], second["retry"]), ("ok", True))
        self.assertTrue(all(value is None for value in first["usage"].values()))
        self.assertEqual(second["usage"]["total_tokens"], 7)
        self.assertIsNone(second["usage"]["input_tokens"])

    async def test_blocked_frame_preserves_usage_before_reporting_failure(self):
        http = FakeHTTP()
        http.packet({"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"promptTokenCount": 9}})
        attempts = []
        chat = CoreChat(http, {}, ("gemini", "gemini-3.1-flash-lite", "test-key", None),
                        on_attempt=attempts.append)
        with self.assertRaisesRegex(ProviderError, "blocked_response"):
            await collect(chat.stream_response([], 160))
        self.assertEqual(chat.get_usage(), {"input_tokens": 9})
        self.assertEqual(attempts[0]["status"], "error")
        self.assertIsNone(attempts[0]["usage"]["total_tokens"])

    async def test_cancellation_records_partial_usage_or_null(self):
        for seen_usage in (False, True):
            with self.subTest(seen_usage=seen_usage):
                http = FakeHTTP()
                http.packet({"choices": [{"delta": {"content": "start"}}],
                             "usage": {"prompt_tokens": 6} if seen_usage else None})
                attempts = []
                chat = CoreChat(http, {"Api-Subscription-Key": "test-key"},
                                ("sarvam", "sarvam-105b-conversations", "", None),
                                session_id="s2", turn_id=9, on_attempt=attempts.append)
                ready = asyncio.Event()

                async def consume():
                    async with aclosing(chat.stream_response([], 160)) as stream:
                        async for _ in stream:
                            ready.set()

                task = asyncio.create_task(consume())
                try:
                    await asyncio.wait_for(ready.wait(), 1)
                    await chat.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                finally:
                    if not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                self.assertTrue(http.closed.is_set())
                self.assertEqual(len(attempts), 1)
                self.assertEqual(attempts[0]["status"], "cancelled")
                self.assertEqual(attempts[0]["usage"]["input_tokens"], 6 if seen_usage else None)
                self.assertIsNone(attempts[0]["usage"]["total_tokens"])

    async def test_transport_timeout_and_early_close_are_reported(self):
        attempts = []
        http = FakeHTTP()
        provider = ChatProvider(http, "sarvam", "test-key", timeout=0.05)
        with self.assertRaisesRegex(ProviderError, "timeout"):
            await collect(provider.stream("", [], on_attempt=attempts.append))
        self.assertEqual(attempts[0].status, "timeout")
        http.sarvam("partial")
        async with aclosing(provider.stream("", [], on_attempt=attempts.append)) as stream:
            self.assertEqual((await anext(stream)).text, "partial")
        self.assertEqual(attempts[1].status, "cancelled")
        self.assertTrue(all(value is None for value in attempts[1].as_record()["usage"].values()))


@unittest.skipUnless(Path("evaluation/token_eval.py").exists(), "requires the detached evidence checkout")
class EvidenceCompatibility(unittest.IsolatedAsyncioTestCase):
    def test_glossary_covers_real_suite_topic_keys(self):
        glossary = json.loads(Path("glossary.json").read_text(encoding="utf-8"))
        with Path("suite.tsv").open(encoding="utf-8-sig", newline="") as source:
            topics = {row["topic"] for row in csv.DictReader(source, delimiter="\t")}
        self.assertEqual(set(glossary), topics)

    @unittest.skipUnless(Path("evaluation/attempt_import.py").exists(), "requires the evidence ledger importer")
    async def test_evidence_importer_links_adapter_attempt_by_runtime_ids(self):
        from evaluation.attempt_import import join_attempts
        from evaluation.token_eval import MATCH_FIELDS, read_workload, template

        http = FakeHTTP()
        http.packet({"choices": [], "usage": {"prompt_tokens": 10, "total_tokens": 13}})
        http.finish()
        records = []
        provider = CoreChat(http, {"Api-Subscription-Key": "test-key"},
                            ("sarvam", "sarvam-105b-conversations", "", None),
                            session_id="runtime-session", turn_id=4, on_attempt=records.append)
        await collect(provider.stream_response([], 32))

        workload, sha = read_workload(Path("evaluation/token_workload.example.json"))
        run = template(workload, sha, "optimized")
        run.update({key: "test" for key in MATCH_FIELDS})
        run.update(source="synthetic", provider="sarvam", model="sarvam-105b-conversations")
        run["turns"][0]["status"] = "ok"
        mapping = [{"workload_id": workload[0]["id"], "session_id": "runtime-session",
                    "turn_id": 4, "complete": True}]
        joined, diagnostics = join_attempts(workload, sha, run, mapping, records)
        self.assertEqual(joined["turns"][0]["attempts"], records)
        self.assertIsNone(joined["turns"][0]["attempts"][0]["usage"]["output_tokens"])
        self.assertFalse(diagnostics["complete_attempt_log"])

    async def test_evidence_scorer_accepts_records_and_keeps_unknown_totals_unknown(self):
        from evaluation.token_eval import MATCH_FIELDS, aggregate, read_workload, template

        http = FakeHTTP()
        http.packet({"choices": [], "usage": {"prompt_tokens": 10, "total_tokens": 13,
                                               "completion_tokens_details": {"reasoning_tokens": 2}}})
        http.finish()
        attempts = []
        provider = ChatProvider(http, "sarvam", "test-key")
        await collect(provider.stream("Tutor", [], on_attempt=attempts.append))
        http.status_code = 429
        with self.assertRaises(ProviderError):
            await collect(provider.stream("Tutor", [], retry=True, on_attempt=attempts.append))
        workload, sha = read_workload(Path("evaluation/token_workload.example.json"))
        run = template(workload, sha, "optimized")
        run.update({key: "test" for key in MATCH_FIELDS})
        run.update(source="synthetic", model=provider.model, provider=provider.provider)
        for turn in run["turns"]:
            turn.update(status="ok", attempts=[])
        run["turns"][0]["attempts"] = [attempt.as_record() for attempt in attempts]
        result = aggregate(run, workload, sha)
        self.assertEqual(result["calls_logged"], 2)
        self.assertEqual(result["retry_calls"], 1)
        self.assertEqual(result["usage"]["total_tokens"], {"known_sum": 13, "unknown_observations": 1,
                                                         "complete_total": None})
