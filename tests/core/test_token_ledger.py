import unittest
import asyncio
from unittest.mock import patch

import app
from app import StreamingChat
from session import Session


class TokenLedgerTests(unittest.TestCase):
    def test_verified_local_bypass_exports_analyzer_row(self):
        state = Session()
        state.start_turn(1)
        route, bypass = app.evaluation_route("repeat", "optimized")
        state.ledger_route(1, route, local_bypass=bypass)
        state.finish_ledger(1, "ok")
        row = state.snapshot()["token_ledger"][0]
        self.assertEqual(row["attempts"], [])
        self.assertEqual((row["status"], row["quality"]), ("ok", "unreviewed"))
        self.assertTrue(row["local_bypass"])
        self.assertEqual(row["turn_id"], 1)

    def test_attempts_track_retry_partial_usage_and_cancellation(self):
        state = Session()
        state.start_turn(3)
        state.ledger_route(3, "question", local_bypass=False)
        first = state.begin_attempt(3, "sarvam", "model-a", retry=False)
        state.finish_attempt(3, first, "error", {"input_tokens": 20})
        second = state.begin_attempt(3, "gemini", "model-b", retry=True)
        state.finish_attempt(3, second, "cancelled", {
            "input_tokens": 9, "cached_tokens": 2, "reasoning_tokens": 1,
        })
        state.finish_ledger(3, "cancelled")
        attempts = state.snapshot()["token_ledger"][0]["attempts"]
        self.assertEqual([a["status"] for a in attempts], ["error", "cancelled"])
        self.assertEqual([a["retry"] for a in attempts], [False, True])
        self.assertEqual(attempts[0]["usage"]["input_tokens"], 20)
        self.assertIsNone(attempts[0]["usage"]["total_tokens"])
        self.assertEqual(attempts[1]["usage"]["cached_tokens"], 2)
        self.assertEqual(attempts[1]["usage"]["reasoning_tokens"], 1)
        self.assertIsNone(attempts[1]["usage"]["repeated_context_tokens"])

    def test_provider_callback_is_correlated_and_idempotent(self):
        state = Session()
        state.start_turn(4)
        state.ledger_route(4, "question", local_bypass=False)
        attempt = state.begin_attempt(4, "sarvam", "model", retry=True)
        record = {
            "session_id": state.id, "turn_id": 4, "attempt_id": "provider-id",
            "provider": "sarvam", "model": "model", "status": "cancelled", "retry": True,
            "usage": {"input_tokens": 8, "total_tokens": 8},
        }
        state.capture_provider_attempt(4, attempt, record)
        state.capture_provider_attempt(4, attempt, record)
        self.assertEqual(attempt["attempt_id"], "provider-id")
        self.assertEqual(attempt["usage"]["input_tokens"], 8)
        self.assertIsNone(attempt["usage"]["cached_tokens"])
        state.capture_provider_attempt(5, attempt, record)
        self.assertEqual(attempt["status"], "cancelled")
        state.finish_ledger(4, "cancelled")
        flat = state.snapshot()["token_attempts"]
        self.assertEqual((flat[0]["session_id"], flat[0]["turn_id"]), (state.id, 4))
        self.assertEqual(flat[0]["attempt_id"], "provider-id")

    def test_inflight_usage_is_incomplete_until_finalized(self):
        state = Session()
        state.start_turn(1)
        state.ledger_route(1, "question", local_bypass=False)
        attempt = state.begin_attempt(1, "sarvam", "model", retry=False)
        state.finish_attempt(1, attempt, "ok", {"total_tokens": 4})
        snapshot = state.snapshot()
        self.assertIsNone(snapshot["token_ledger"][0]["attempts"])
        self.assertEqual(snapshot["token_attempts"], [])

    def test_sessions_and_attempt_ids_are_isolated(self):
        left, right = Session(), Session()
        for state in (left, right):
            state.start_turn(1)
            state.ledger_route(1, "question", local_bypass=False)
            attempt = state.begin_attempt(1, "sarvam", "model", retry=False)
            state.finish_attempt(1, attempt, "ok", {})
            state.finish_ledger(1, "ok")
        lrow = left.snapshot()["token_ledger"][0]
        rrow = right.snapshot()["token_ledger"][0]
        self.assertNotEqual(lrow["session_id"], rrow["session_id"])
        self.assertNotEqual(lrow["attempts"][0]["attempt_id"], rrow["attempts"][0]["attempt_id"])
        self.assertTrue(all(value is None for value in rrow["attempts"][0]["usage"].values()))

    def test_baseline_forces_chat_and_optimized_routes_locally(self):
        self.assertEqual(app.evaluation_route("repeat", "baseline"), ("baseline.full_context", False))
        self.assertEqual(app.evaluation_route("repeat", "optimized"), ("repeat", True))
        self.assertEqual(app.evaluation_route("question", "optimized"), ("question", False))

    def test_snapshot_revisions_increase_and_only_export_public_ids(self):
        state = Session()
        first = state.snapshot()
        second = state.snapshot()
        self.assertGreater(second["revision"], first["revision"])
        self.assertEqual(second["session"], state.id)
        self.assertEqual(second["evaluation_mode"], "optimized")

    def test_native_provider_partial_usage_merges_without_summing_subcounts(self):
        groq = StreamingChat(None, {}, ("groq", "model-a", "key", None))
        groq.read_delta({"choices": [], "usage": {
            "prompt_tokens": 10, "prompt_tokens_details": {"cached_tokens": 3},
        }})
        groq.read_delta({"choices": [], "usage": {
            "completion_tokens": 4, "total_tokens": 14,
            "completion_tokens_details": {"reasoning_tokens": 2},
        }})
        self.assertEqual(groq.get_usage(), {
            "input_tokens": 10, "cached_tokens": 3, "output_tokens": 4,
            "total_tokens": 14, "reasoning_tokens": 2,
        })
        ollama = StreamingChat(None, {}, ("ollama", "model-b", "", "http://127.0.0.1:11434"))
        ollama.read_delta({"done": True, "prompt_eval_count": 6, "eval_count": 2})
        self.assertEqual(ollama.get_usage(), {"input_tokens": 6, "output_tokens": 2})

    def test_model_changing_fallback_is_flagged_for_separate_run(self):
        state = Session()
        state.start_turn(1)
        state.ledger_route(1, "question", local_bypass=False)
        for provider, model, retry in (("sarvam", "model-a", False), ("gemini", "model-b", True)):
            attempt = state.begin_attempt(1, provider, model, retry=retry)
            state.finish_attempt(1, attempt, "error" if not retry else "ok", {})
        row = state.snapshot()["token_ledger"][0]
        self.assertFalse(row["comparison_valid"])
        self.assertEqual(row["comparison_reason"], "provider_model_fallback")


class VocabularyAdapterTests(unittest.IsolatedAsyncioTestCase):
    class Provider:
        def __init__(self):
            self.queue = asyncio.Queue()
            self.request = None

        async def update_terms(self, terms, **context):
            self.request = {"terms": list(terms), **context}

        async def events(self):
            while True:
                yield await self.queue.get()

    async def test_confirmed_vocabulary_requires_matching_revision_and_terms(self):
        connection = app.VoiceConnection(None, {}, None)
        connection.state.terms = ["old"]
        connection.state.terms_revision = 1
        revision = connection.state.begin_terms(["new"], 2)
        provider = self.Provider()
        with patch.object(app, "USE_INDIC_ADAPTERS", True):
            done = await connection.send_config(provider, ["new"], revision=revision)
            self.assertEqual(provider.request, {
                "terms": ["new"], "session": connection.state.id, "turn": None, "revision": 2,
            })
            reader = asyncio.create_task(connection.recognition_output(provider, connection.epoch,
                                                                        asyncio.Event(), {}))
            await provider.queue.put({"event": "config.updated", "vocabulary": {
                "session": connection.state.id, "turn": None, "revision": 2,
                "status": "applied", "terms": ["new"],
            }})
            self.assertTrue(await connection.await_config(done, connection.epoch, revision))
            self.assertEqual((connection.state.terms_revision, connection.state.terms), (2, ["new"]))
            ack = next(event for event in connection.control if event["kind"] == "ack")
            self.assertEqual((ack["revision"], ack["terms"]), (2, ["new"]))
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

    async def test_unsupported_vocabulary_keeps_last_confirmed_terms(self):
        connection = app.VoiceConnection(None, {}, None)
        connection.state.terms = ["old"]
        connection.state.terms_revision = 1
        revision = connection.state.begin_terms(["new"], 2)
        provider = self.Provider()
        with patch.object(app, "USE_INDIC_ADAPTERS", True):
            done = await connection.send_config(provider, ["new"], revision=revision)
            reader = asyncio.create_task(connection.recognition_output(provider, connection.epoch,
                                                                        asyncio.Event(), {}))
            await provider.queue.put({"event": "error", "code": "keyterms_not_acknowledged",
                                      "is_fatal": False, "vocabulary": {
                "session": connection.state.id, "turn": None, "revision": 2,
                "status": "unsupported", "terms": None,
            }})
            self.assertFalse(await connection.await_config(done, connection.epoch, revision))
            self.assertEqual((connection.state.terms_revision, connection.state.terms), (1, ["old"]))
            errors = [event for event in connection.control if event["kind"] == "error"]
            self.assertEqual(errors[-1]["code"], "terms_unsupported")
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)


if __name__ == "__main__":
    unittest.main()
