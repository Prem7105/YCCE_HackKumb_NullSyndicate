"""Offline integration tests using Member 3's finalized attempt record schema."""
import unittest
from pathlib import Path

from evaluation.attempt_import import core_snapshot_ledger, join_attempts
from evaluation.token_eval import aggregate, compare, read_workload, template

W, SHA = read_workload(Path(__file__).resolve().parents[2] / "evaluation/token_workload.example.json")


def fixture(arm="baseline"):
    run = template(W, SHA, arm)
    run.update(provider="gemini", model="gemini-3.1-flash-lite",
               hardware_id="synthetic", settings_hash="test", rubric_id="test", source="synthetic")
    mapping = []
    for i, row in enumerate(run["turns"]):
        row.update(status="ok", quality="correct")
        mapping.append({"workload_id": row["id"], "session_id": "s-" + W[i]["session"],
                        "turn_id": i % 10 + 1, "complete": True})
    return run, mapping


def attempt(entry, aid="1", **changes):
    return dict(session_id=entry["session_id"], turn_id=entry["turn_id"], attempt_id=aid,
                provider="gemini", model="gemini-3.1-flash-lite", status="ok", retry=False,
                usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 18,
                       "cached_tokens": 2, "reasoning_tokens": 3, "repeated_context_tokens": None}) | changes


class AttemptImportTests(unittest.TestCase):
    def test_identical_turn_ids_in_different_sessions_join_correctly(self):
        r, m = fixture()
        output, report = join_attempts(W, SHA, r, m, [attempt(m[0]), attempt(m[10], "2")])
        self.assertEqual(output["turns"][0]["attempts"][0]["attempt_id"], "1")
        self.assertEqual(output["turns"][10]["attempts"][0]["attempt_id"], "2")
        self.assertEqual(output["turns"][1]["attempts"], [])
        self.assertIsNone(r["turns"][0]["attempts"])
        self.assertTrue(report["same_model_comparison_ready"])
        self.assertEqual(aggregate(output, W, SHA)["usage"]["total_tokens"]["complete_total"], 36)

    def test_retries_and_null_totals(self):
        r, m = fixture()
        records = [attempt(m[0], status="cancelled", usage={"input_tokens": 9}),
                   attempt(m[0], "2", retry=True), attempt(m[0], "3", status="timeout", usage=None)]
        output, report = join_attempts(W, SHA, r, m, records)
        result = aggregate(output, W, SHA)
        self.assertEqual(result["calls_logged"], 3)
        self.assertEqual(result["retry_calls"], 1)
        self.assertEqual(result["cancelled_calls"], 1)
        self.assertIsNone(result["usage"]["total_tokens"]["complete_total"])
        self.assertEqual(result["usage"]["total_tokens"]["known_sum"], 18)
        self.assertTrue(report["same_model"])

    def test_partial_records_preserved_without_claiming_zero_calls(self):
        r, m = fixture()
        m[0]["complete"] = False
        output, report = join_attempts(W, SHA, r, m[:-1], [attempt(m[0])])
        self.assertIsNone(output["turns"][0]["attempts"])
        self.assertIsNone(output["turns"][-1]["attempts"])
        self.assertEqual(report["partial_attempts"][m[0]["workload_id"]][0]["attempt_id"], "1")
        self.assertFalse(report["same_model_comparison_ready"])
        self.assertIsNone(aggregate(output, W, SHA)["bypass_percent"])

    def test_model_fallback_separate_even_when_partial(self):
        r, m = fixture()
        records = [attempt(m[0]), attempt(m[0], "2", provider="sarvam", model="sarvam-105b-conversations", retry=True)]
        output, report = join_attempts(W, SHA, r, m, records)
        self.assertFalse(report["same_model_comparison_ready"])
        self.assertEqual(len(report["provider_model_breakdown_observed_only"]), 2)
        with self.assertRaisesRegex(ValueError, "Provider/model changed"):
            aggregate(output, W, SHA)
        m[0]["complete"] = False
        _, report = join_attempts(W, SHA, r, m, records)
        self.assertFalse(report["same_model"])

    def test_reject_unmapped_duplicate_pending_and_populated(self):
        r, m = fixture()
        cases = [
            (m, [attempt(m[0], session_id="unknown")]),
            (m, [attempt(m[0]), attempt(m[1])]),
            (m + [m[0]], []),
            (m, [attempt(m[0], usage={"total_tokens": -1})]),
            (m, [attempt(m[0], usage={"total_tokens": 1, "input_tokens": 2})]),
        ]
        for mapping, ledger in cases:
            with self.subTest(mapping=len(mapping), ledger=len(ledger)), self.assertRaises(ValueError):
                join_attempts(W, SHA, r, mapping, ledger)
        r["turns"][0]["status"] = "pending"
        with self.assertRaisesRegex(ValueError, "Pending"):
            join_attempts(W, SHA, r, m, [])
        r["turns"][0]["attempts"] = []
        with self.assertRaisesRegex(ValueError, "overwrite"):
            join_attempts(W, SHA, r, m, [])

    def test_existing_scorer_unchanged(self):
        b, m = fixture()
        o, n = fixture("optimized")
        b, _ = join_attempts(W, SHA, b, m, [attempt(m[0]), attempt(m[1], "2")])
        o, _ = join_attempts(W, SHA, o, n, [attempt(n[0])])
        result = compare(W, SHA, b, o)
        self.assertEqual(result["token_saving_percent"], 50)
        self.assertTrue(result["quality_non_regression"])


class CoreSnapshotTests(unittest.TestCase):
    def snapshot(self):
        run, mapping = fixture("optimized")
        entry = mapping[0]
        run["turns"][0]["route"] = "repeat"
        row = dict(session_id=entry["session_id"], turn_id=entry["turn_id"],
                   status="ok", local_bypass=True, route="repeat", attempts=[])
        snapshot = dict(session=entry["session_id"], evaluation_mode="optimized",
                        token_ledger=[row], token_attempts=[])
        return run, mapping[:1], snapshot, row

    def test_core_zero_and_missing_log_distinction(self):
        run, mapping, snapshot, row = self.snapshot()
        flat = core_snapshot_ledger(run, mapping, [snapshot])
        result, report = join_attempts(W, SHA, run, mapping, flat)
        self.assertEqual(result["turns"][0]["attempts"], [])
        self.assertIsNone(result["turns"][1]["attempts"])
        self.assertFalse(report["complete_attempt_log"])
        row["attempts"] = None
        with self.assertRaisesRegex(ValueError, "finalized"):
            core_snapshot_ledger(run, mapping, [snapshot])
        mapping[0]["complete"] = False
        self.assertEqual(core_snapshot_ledger(run, mapping, [snapshot]), [])

    def test_reject_unverified_zero_request_and_wrong_arm(self):
        run, mapping, snapshot, row = self.snapshot()
        row["local_bypass"] = False
        with self.assertRaisesRegex(ValueError, "verified local bypass"):
            core_snapshot_ledger(run, mapping, [snapshot])
        row["local_bypass"] = True
        snapshot["evaluation_mode"] = "baseline"
        with self.assertRaisesRegex(ValueError, "evaluation_mode"):
            core_snapshot_ledger(run, mapping, [snapshot])

    def test_flat_row_exact_match_with_missing_counts(self):
        run, mapping, snapshot, row = self.snapshot()
        record = attempt(mapping[0], status="error", usage={"total_tokens": None})
        row.update(local_bypass=False, attempts=[{k:v for k,v in record.items()
                   if k not in ("session_id","turn_id")}])
        snapshot["token_attempts"] = [record]
        self.assertEqual(core_snapshot_ledger(run, mapping, [snapshot]), [record])
        snapshot["token_attempts"] = [dict(record, status="ok")]
        with self.assertRaisesRegex(ValueError, "exports disagree"):
            core_snapshot_ledger(run, mapping, [snapshot])
