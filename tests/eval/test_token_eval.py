"""Synthetic accounting checks; no provider usage or measured savings."""
import copy
import unittest
from pathlib import Path

from evaluation.token_eval import compare, read_workload, template

W, SHA = read_workload(Path(__file__).resolve().parents[2] / "evaluation/token_workload.example.json")


def run(arm):
    r = template(W, SHA, arm)
    r.update(model="synthetic-model", provider="synthetic-provider", hardware_id="fixture",
             settings_hash="fixture-config", rubric_id="fixture-rubric", source="synthetic")
    for row, q in zip(r["turns"], W):
        bypass = arm == "optimized" and q["category"] == "local"
        row.update(status="ok", quality="correct", route="local" if bypass else "llm",
                   elapsed_ms=10, attempts=[] if bypass else [{
                       "attempt_id": q["id"]+"-1", "provider": r["provider"], "model": r["model"],
                       "status": "ok", "retry": False, "usage": {
                           "total_tokens": 100 if arm == "baseline" else 60,
                           "input_tokens": 80 if arm == "baseline" else 40,
                           "output_tokens": 20, "cached_tokens": 10, "reasoning_tokens": 5,
                           "repeated_context_tokens": 50 if arm == "baseline" else 10}}])
    return r


class TokenTests(unittest.TestCase):
    def test_savings_and_bypass(self):
        result = compare(W,SHA,run("baseline"),run("optimized"))
        self.assertEqual(result["baseline"]["usage"]["total_tokens"]["complete_total"], 3000)
        self.assertEqual(result["optimized"]["usage"]["total_tokens"]["complete_total"], 1200)
        self.assertAlmostEqual(result["token_saving_percent"], 60)
        self.assertAlmostEqual(result["optimized_bypass_percent"], 100/3)
        self.assertTrue(result["quality_non_regression"])

    def test_missing_total_not_zero(self):
        o = run("optimized")
        o["turns"][0]["attempts"][0]["usage"]["total_tokens"] = None
        r = compare(W,SHA,run("baseline"),o)
        self.assertIsNone(r["token_saving_percent"])
        self.assertEqual(r["optimized"]["usage"]["total_tokens"]["unknown_observations"],1)

    def test_unknown_call_log(self):
        o = run("optimized")
        o["turns"][0]["attempts"] = None
        r = compare(W,SHA,run("baseline"),o)
        self.assertIsNone(r["optimized_bypass_percent"])
        self.assertIsNone(r["token_saving_percent"])

    def test_cancelled_retry_count(self):
        o = run("optimized")
        a = copy.deepcopy(o["turns"][0]["attempts"][0])
        a.update(attempt_id="extra",status="cancelled",retry=True)
        o["turns"][0]["attempts"].append(a)
        r = compare(W,SHA,run("baseline"),o)
        self.assertEqual(r["optimized"]["cancelled_calls"],1)
        self.assertEqual(r["optimized"]["retry_calls"],1)
        self.assertEqual(r["optimized"]["usage"]["total_tokens"]["complete_total"],1260)

    def test_mismatched_model(self):
        o = run("optimized")
        o["model"] = "different"
        with self.assertRaises(ValueError):
            compare(W,SHA,run("baseline"),o)

    def test_duplicate_turn(self):
        o = run("optimized")
        o["turns"][-1]["id"] = o["turns"][0]["id"]
        with self.assertRaises(ValueError):
            compare(W,SHA,run("baseline"),o)

    def test_duplicate_attempt(self):
        o = run("optimized")
        o["turns"][0]["attempts"] *= 2
        with self.assertRaises(ValueError):
            compare(W,SHA,run("baseline"),o)

    def test_quality_regression(self):
        o = run("optimized")
        o["turns"][0]["quality"] = "incorrect"
        r = compare(W,SHA,run("baseline"),o)
        self.assertFalse(r["quality_non_regression"])
        self.assertEqual(r["quality_regression_ids"],[W[0]["id"]])

    def test_incomplete_quality(self):
        o = run("optimized")
        o["turns"][0]["quality"] = "unreviewed"
        self.assertIsNone(compare(W,SHA,run("baseline"),o)["quality_non_regression"])

    def test_zero_baseline(self):
        b = run("baseline")
        for row in b["turns"]:
            row["attempts"] = []
        self.assertIsNone(compare(W,SHA,b,run("optimized"))["token_saving_percent"])

    def test_actual_billing_distinct(self):
        b, o = run("baseline"), run("optimized")
        b["actual_billing"] = o["actual_billing"] = {"currency":"USD","amount":0}
        b["estimated_list_cost"] = {"currency":"USD","amount":1}
        o["estimated_list_cost"] = {"currency":"USD","amount":0.4}
        r = compare(W,SHA,b,o)
        self.assertIsNone(r["actual_billing_reduction_percent"])
        self.assertEqual(r["estimated_list_cost_reduction_percent"],60)

    def test_no_false_bypass_on_error(self):
        o = run("optimized")
        row = next(r for r in o["turns"] if not r["attempts"])
        row.update(status="error",quality="incorrect")
        r = compare(W,SHA,run("baseline"),o)
        self.assertEqual(r["optimized"]["confirmed_completed_bypasses"],9)
        self.assertIn(row["id"],r["completion_regression_ids"])


if __name__ == "__main__":
    unittest.main()
