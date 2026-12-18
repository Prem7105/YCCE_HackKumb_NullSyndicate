import copy
import json
from pathlib import Path
import unittest
from evaluation.classroom.scorer import identity, nearest_rank, score_trials

FIXTURE = Path(__file__).resolve().parents[2] / "evaluation/classroom/trials.example.json"


class TrialScorerTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def first(self, **updates):
        row = copy.deepcopy(self.rows[0])
        row.update(updates)
        return row

    def assert_excluded(self, row, reason):
        report = score_trials([row])
        self.assertEqual(report["excluded_count"], 1)
        self.assertIn(reason, report["exclusion_reasons"])

    def test_kit_fixture_exact_counts(self):
        report = score_trials(self.rows)
        source = report["by_source"]["synthetic"]
        self.assertEqual(report["valid_count"], 2)
        self.assertEqual(source["detection_ms"]["samples_ms"], [64, 72])
        self.assertEqual(source["detection_ms"]["p50_ms"], 64)
        self.assertEqual(source["false_accepts"], 1)
        self.assertEqual(source["false_accept_rate"], 1)
        self.assertEqual(source["acoustic_cutoff"]["n"], 0)
        self.assertIsNone(source["acoustic_cutoff"]["p50_ms"])
        self.assertEqual(source["cutoff_gate"], "unverified")

    def test_duplicate_excludes_both(self):
        report = score_trials([self.rows[0], self.rows[0]])
        self.assertEqual(report["excluded_count"], 2)
        self.assertEqual(report["exclusion_reasons"]["duplicate_trial_id"], 2)

    def test_mixed_candidates_rejected(self):
        report = score_trials([self.rows[0], self.first(sha="a"*40)])
        self.assertTrue(report["mixed_candidates"])
        self.assertEqual(report["valid_count"], 0)

    def test_inconsistent_session(self):
        report = score_trials([self.first(session="one"), self.first(session="two", trial_id="new")])
        self.assertEqual(report["exclusion_reasons"]["inconsistent_run_session"], 2)

    def test_null_is_not_zero(self):
        r = score_trials([self.first(candidate_frame=None, accepted_frame=None,
                                      first_silent_frame=None, rejected_packets=None,
                                      stale_rendered_samples=None, accepted=None)])
        trial = r["trials"][0]
        self.assertIsNone(trial["detection_ms"])
        self.assertIsNone(trial["stale_rendered_samples"])
        self.assertIsNone(trial["rejected_packets"])
        self.assertEqual(r["by_source"]["synthetic"]["abstentions"], 1)

    def test_bad_type_and_nonfinite(self):
        for field, value, reason in [
            ("snr_db", float("nan"), "bad:snr_db"),
            ("accepted_vad_ms", float("inf"), "bad:accepted_vad_ms"),
            ("accepted", 1, "bad:accepted"),
            ("sample_rate", True, "bad:sample_rate"),
            ("source", [], "bad:source"),
            ("v", True, "unsupported_version"),
            ("rejected_packets", -1, "bad:rejected_packets"),
        ]:
            with self.subTest(field=field):
                self.assert_excluded(self.first(**{field: value}), reason)

    def test_missing_field(self):
        row = self.first()
        del row["sample_rate"]
        self.assert_excluded(row, "missing:sample_rate")

    def test_impossible_chronology(self):
        self.assert_excluded(self.first(candidate_frame=18000), "onset_out_of_order")

    def test_no_accepted_frame(self):
        self.assert_excluded(self.first(accepted=False), "accepted_frame_without_acceptance")

    def test_declared_invalid(self):
        self.assert_excluded(self.first(invalid_reason="invalid capture"), "declared_invalid")

    def test_software_cut_requires_same_clock_and_active_playback(self):
        no_clock = score_trials([self.first(tutor_playback_active=True)])["trials"][0]
        self.assertIsNone(no_clock["software_cut_ms"])
        self.assertIn("same_clock_unconfirmed", no_clock["diagnostics"])
        r = score_trials([self.first(tutor_playback_active=True, clock_id="worklet",
                                     silence_clock_id="worklet")])["trials"][0]
        self.assertEqual(r["software_cut_ms"], 0)
        self.assertIsNone(r["acoustic"])

    def test_negative_software_offset_retained_as_diagnostic(self):
        r = score_trials([self.first(first_silent_frame=17023)])["trials"][0]
        self.assertIn("negative_software_offset", r["diagnostics"])
        self.assertIsNone(r["software_cut_ms"])

    def test_nonphysical_calibration_rejected(self):
        self.assert_excluded(self.first(calibrated=True), "nonphysical_calibration")

    def test_unsupported_estimate(self):
        self.assert_excluded(self.first(estimated_cutoff_ms=65), "unsupported_estimate")
        r = score_trials([self.first(estimated_cutoff_ms=65, estimate_method="browser output estimate")])["trials"][0]
        self.assertEqual(r["estimated_cutoff_ms"], 65)
        self.assertIsNone(r["acoustic"])

    def test_valid_calibration_is_not_a_complete_gate(self):
        row = self.first(source="physical", calibrated=True, tutor_playback_active=True,
                         physical_onset_ms=100, accepted_vad_ms=164, tutor_silence_ms=250)
        missing = score_trials([row])["trials"][0]
        self.assertEqual(missing["acoustic_unverified_reason"], "missing_private_manifest")
        manifest = {identity(row): dict(reviewed=True, clocks_aligned=True,
                        tutor_signal_identified=True, capture_consent=True,
                        post_cut_checked=True, capture_ref="synthetic-test-only",
                        uncertainty_ms=5, silence_duration_ms=50, late_bleed=False)}
        report = score_trials([row], calibration=manifest)
        self.assertEqual(report["trials"][0]["acoustic"]["accepted_to_silence_ms"], 86)
        self.assertEqual(report["trials"][0]["acoustic"]["physical_to_silence_ms"], 150)
        self.assertEqual(report["by_source"]["physical"]["cutoff_gate"], "unverified")
        # A valid failure cannot be disguised by another source.
        row["tutor_silence_ms"] = 464
        self.assertEqual(score_trials([row], calibration=manifest)["by_source"]["physical"]["cutoff_gate"], "fail")
        manifest[identity(row)]["silence_duration_ms"] = 49
        self.assertEqual(score_trials([row], calibration=manifest)["trials"][0]["acoustic_unverified_reason"], "insufficient_silence")

    def test_source_separation(self):
        report = score_trials([self.rows[0], self.first(source="replay", trial_id="replay")])
        self.assertEqual(report["by_source"]["synthetic"]["attempts"], 1)
        self.assertEqual(report["by_source"]["replay"]["attempts"], 1)

    def test_stale_and_rejected_not_equivalent(self):
        m = score_trials([self.first(rejected_packets=20, stale_rendered_samples=0)])["by_source"]["synthetic"]
        self.assertEqual(m["stale_trials"], 0)
        m = score_trials([self.first(rejected_packets=0, stale_rendered_samples=1)])["by_source"]["synthetic"]
        self.assertEqual(m["stale_trials"], 1)
        self.assertEqual(m["cutoff_gate"], "fail")

    def test_nearest_rank(self):
        self.assertEqual(nearest_rank([8, 2, 1, 4], 50), 2)
        self.assertEqual(nearest_rank([8, 2, 1, 4], 95), 8)
        self.assertIsNone(nearest_rank([], 95))
        with self.assertRaises(ValueError):
            nearest_rank([float("nan")], 95)

    def test_non_object_rows(self):
        self.assert_excluded([], "not_object")

    def test_empty_is_not_pass(self):
        report = score_trials([])
        self.assertEqual(report["valid_count"], 0)
        self.assertEqual(report["by_source"], {})


if __name__ == "__main__":
    unittest.main()
