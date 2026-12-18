"""Synthetic release evidence checks. No actual stage measurements."""
import json
import unittest
from pathlib import Path

import bench
from evaluation.release_check import assess, CUTOFF_COVERAGE, NETWORK_CASES, summarize_noise

TEMPLATE = Path(__file__).resolve().parents[2] / "evaluation/release.example.json"


def fixture():
    return {
        "source":"synthetic", "candidate_sha":"a"*40, "manifest_sha256":"b"*64,
        "calibration_reference":"synthetic only", "ttfa_source":"loopback",
        "rows":[{"id":q["id"],"off":" ".join(q["terms"].split(";")),"on":" ".join(q["terms"].split(";")),
                 "ttfa_ms":700,"cut_ms":None,"stale_frames":0,"status":"ok"} for q in bench.suite],
        "interruptions":[{"attempt_id":f"{a}-{b}","language":a,"phase":b,"cut_ms":100,
                           "stale_frames":0,"source":"loopback","silence_duration_ms":50,"late_bleed":False}
                          for a,b in sorted(CUTOFF_COVERAGE)],
        "rapid_double_interruption_verified":True,"live_unseen_mic_verified":True,
        "vocabulary_ack_verified":True,
        "noise":[{"mode":"ambient","duration_s":120,"false_starts":1},
                 {"mode":"playback","duration_s":120,"false_starts":0}],
        "corrections":{"attempted":5,"missed":1},
        "network":[{"case":c,"status":"pass"} for c in sorted(NETWORK_CASES)],
        "visual":{"source":"synthetic","valid_samples":10,"stale_paints":0,"p95_absolute_ms":20.0,
                  "missing_expected":[],"unknown_clock_comparisons":0},
        "tokens":{"source":"synthetic","quality_fully_reviewed":True,"quality_non_regression":True,
                  "token_saving_percent":60},
        "clean_clone_verified":True,
    }


class ReleaseTests(unittest.TestCase):
    def test_template_pending(self):
        r = assess(json.loads(TEMPLATE.read_text()))
        self.assertEqual(r["status"],"pending_or_failed")
        self.assertIsNone(r["numeric_gates"])

    def test_synthetic_cannot_pass(self):
        r = assess(fixture())
        self.assertEqual(r["numeric_gates"]["ttfa"]["gate"],"pass")
        self.assertEqual(r["status"],"pending_or_failed")

    def test_estimate_rejected(self):
        d = fixture()
        d["ttfa_source"] = "buffer estimate"
        r = assess(d)
        self.assertTrue(any("calibrated audible-output" in s for s in r["blockers"]))

    def test_late_audio(self):
        d = fixture()
        d["interruptions"][0]["late_bleed"] = True
        self.assertTrue(any("no-late-bleed" in x for x in assess(d)["blockers"]))

    def test_short_silence(self):
        d = fixture()
        d["interruptions"][0]["silence_duration_ms"] = 49
        self.assertTrue(any(">=50 ms" in x for x in assess(d)["blockers"]))

    def test_missing_phase(self):
        d = fixture()
        d["interruptions"].pop()
        self.assertTrue(any("early/middle/late" in x for x in assess(d)["blockers"]))

    def test_noise_rate(self):
        r = assess(fixture())
        self.assertEqual(r["noise"]["windows"]["ambient"]["false_starts_per_min"],0.5)

    def test_missed_corrections_invalid(self):
        with self.assertRaises(ValueError):
            summarize_noise([], {"attempted":1,"missed":2})

    def test_cutoff_boundary(self):
        d = fixture()
        d["interruptions"][0]["cut_ms"] = 300
        self.assertEqual(assess(d)["numeric_gates"]["interruptions"]["gate"],"fail")

    def test_network_missing(self):
        d = fixture()
        d["network"].pop()
        self.assertFalse(assess(d)["network"]["complete"])


if __name__ == "__main__":
    unittest.main()
