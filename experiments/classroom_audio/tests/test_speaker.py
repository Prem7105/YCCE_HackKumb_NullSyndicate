"""Deterministic dependency-free unit tests for shadow speaker verification.

Runs without model downloads, GPU, microphone, API credentials, or real
biometrics. Uses strictly fabricated mathematical embeddings and synthetic
non-speech waveforms.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

EXPERIMENT_ROOT = Path(__file__).resolve().parents[1]
if str(EXPERIMENT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXPERIMENT_ROOT))

import speaker  # noqa: E402
from speaker import (  # noqa: E402
    DECISION_INSUFFICIENT_SPEECH,
    DECISION_MODEL_UNAVAILABLE,
    DECISION_OTHER,
    DECISION_TARGET,
    DECISION_UNCERTAIN,
    DEFAULT_BASE_SHA,
    NATIVE_SAMPLE_RATE,
    TRIAL_FIELDS,
    DataLeakageError,
    ECAPAEmbeddingExtractor,
    ExtractionResult,
    ExtractorConfig,
    SegmentQualityPolicy,
    ShadowSpeakerVerifier,
    SplitSegmentRecord,
    TemporaryEnrollmentStore,
    TrialObservation,
    VerificationThresholds,
    build_private_run_manifest_entry,
    build_redacted_trial_row,
    calibrate_thresholds,
    compute_eer,
    cosine_similarity,
    export_trials_json,
    l2_normalize,
    preprocess_audio,
    resolve_cache_dir,
    summarize_verification_metrics,
    trial_from_verification,
    validate_speaker_splits,
)


def _basis(dim: int, index: int, value: float = 1.0) -> list[float]:
    vec = [0.0] * dim
    vec[index] = value
    return vec


def _make_tone(freq_hz: float = 220.0, duration_s: float = 1.0, sample_rate: int = 16_000, amp: float = 0.15) -> list[float]:
    total = int(round(duration_s * sample_rate))
    return [amp * math.sin(2.0 * math.pi * freq_hz * i / sample_rate) for i in range(total)]


class _UnavailableExtractor:
    is_ready = False
    status = "unavailable"
    unavailable_reason = "Simulated missing SpeechBrain model"
    embedding_dim = None

    def extract_embedding(self, samples, sample_rate: int) -> ExtractionResult:
        _, val = preprocess_audio(samples, sample_rate)
        if not val.valid:
            return ExtractionResult(status=val.status, audio_validation=val, reason=val.reason)
        return ExtractionResult(
            status="model_unavailable",
            audio_validation=val,
            reason=self.unavailable_reason,
        )


class _FakeDeterministicExtractor:
    """Test double mapping known synthetic audio amplitudes to fixed math vectors."""

    def __init__(self, vector: list[float]) -> None:
        self._vec = l2_normalize(vector)
        self.is_ready = True
        self.status = "ready"
        self.unavailable_reason = None
        self.embedding_dim = len(self._vec)

    def extract_embedding(self, samples, sample_rate: int) -> ExtractionResult:
        _, val = preprocess_audio(samples, sample_rate)
        if not val.valid:
            return ExtractionResult(status=val.status, audio_validation=val, reason=val.reason)
        return ExtractionResult(
            status="ok",
            embedding=self._vec,
            embedding_dim=len(self._vec),
            norm_before_normalization=1.0,
            audio_validation=val,
            device="cpu",
            inference_ms=1.25,
            cold_start_ms=5.0,
        )


class TestLazyImportAndMath(unittest.TestCase):
    def test_lazy_imports_do_not_require_ml_runtime(self) -> None:
        # Importing speaker in a fresh interpreter must not load torch or speechbrain.
        probe = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    f"import sys; sys.path.insert(0, {str(EXPERIMENT_ROOT)!r}); "
                    "import speaker; "
                    "assert 'speechbrain' not in sys.modules and 'torch' not in sys.modules"
                ),
            ],
            check=False,
        )
        self.assertEqual(probe.returncode, 0)
        ext = ECAPAEmbeddingExtractor()
        self.assertFalse(ext.is_ready)
        self.assertEqual(ext.status, "unloaded")
        self.assertIsNone(ext.embedding_dim)

    def test_identical_different_and_orthogonal_embeddings(self) -> None:
        a = _basis(8, 0, 3.0)
        a_scaled = _basis(8, 0, 0.25)
        b_ortho = _basis(8, 1, 2.0)
        b_opp = _basis(8, 0, -2.0)

        self.assertAlmostEqual(cosine_similarity(a, a_scaled), 1.0, places=9)
        self.assertAlmostEqual(cosine_similarity(a, b_ortho), 0.0, places=9)
        self.assertAlmostEqual(cosine_similarity(a, b_opp), -1.0, places=9)

    def test_invalid_vectors_rejected(self) -> None:
        with self.assertRaises(ValueError):
            l2_normalize([0.0, 0.0, 0.0])
        with self.assertRaises(ValueError):
            cosine_similarity([0.0, 0.0], [1.0, 0.0])
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, float("nan")], [1.0, 0.0])
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, float("inf")], [1.0, 0.0])
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, float("-inf")], [1.0, 0.0])
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, 0.0, 0.0], [1.0, 0.0])
        with self.assertRaises(ValueError):
            l2_normalize([])
        with self.assertRaises(ValueError):
            l2_normalize([[1.0, 0.0]])  # type: ignore[arg-type]

    def test_cache_dir_rejects_git_repo_path(self) -> None:
        with self.assertRaises(ValueError):
            resolve_cache_dir(EXPERIMENT_ROOT / "bad_cache")


class TestAudioPreprocessing(unittest.TestCase):
    def test_empty_silence_short_and_nonfinite_audio(self) -> None:
        _, res_empty = preprocess_audio([], NATIVE_SAMPLE_RATE)
        self.assertFalse(res_empty.valid)
        self.assertEqual(res_empty.status, "empty_input")

        _, res_silence = preprocess_audio([0.0] * 16_000, NATIVE_SAMPLE_RATE)
        self.assertFalse(res_silence.valid)
        self.assertEqual(res_silence.status, "silence")

        # 64 ms audio (1024 samples at 16 kHz) must be rejected as insufficient speech.
        _, res_64ms = preprocess_audio(_make_tone(duration_s=0.064), NATIVE_SAMPLE_RATE)
        self.assertFalse(res_64ms.valid)
        self.assertEqual(res_64ms.status, "insufficient_speech")

        bad_wave = _make_tone(duration_s=1.0)
        bad_wave[50] = float("nan")
        _, res_nan = preprocess_audio(bad_wave, NATIVE_SAMPLE_RATE)
        self.assertFalse(res_nan.valid)
        self.assertEqual(res_nan.status, "invalid_sample")

        bad_inf = _make_tone(duration_s=1.0)
        bad_inf[100] = float("inf")
        _, res_inf = preprocess_audio(bad_inf, NATIVE_SAMPLE_RATE)
        self.assertFalse(res_inf.valid)
        self.assertEqual(res_inf.status, "invalid_sample")

        # Clipping above max_clip_ratio rejected.
        clipped = [1.0] * 16_000
        _, res_clip = preprocess_audio(clipped, NATIVE_SAMPLE_RATE)
        self.assertFalse(res_clip.valid)
        self.assertEqual(res_clip.status, "excessive_clipping")

        # Excessive duration rejected.
        cfg = ExtractorConfig(max_duration_s=2.0)
        _, res_long = preprocess_audio(_make_tone(duration_s=2.5), NATIVE_SAMPLE_RATE, cfg)
        self.assertFalse(res_long.valid)
        self.assertEqual(res_long.status, "excessive_duration")

    def test_mono_downmix_and_resample(self) -> None:
        tone = _make_tone(duration_s=1.0, sample_rate=8_000, amp=0.2)
        stereo = [tone, tone]  # (channels=2, samples)
        mono, val = preprocess_audio(stereo, 8_000)
        self.assertTrue(val.valid)
        self.assertEqual(val.channels_collapsed, 2)
        self.assertEqual(val.sample_rate, NATIVE_SAMPLE_RATE)
        self.assertEqual(len(mono), 16_000)


class TestTemporaryEnrollmentLifecycle(unittest.TestCase):
    def test_consent_and_quality_requirements(self) -> None:
        store = TemporaryEnrollmentStore()
        with self.assertRaises(PermissionError):
            store.start_enrollment("s1", consent_granted=False, adult_confirmed=True)
        with self.assertRaises(PermissionError):
            store.start_enrollment("s1", consent_granted=True, adult_confirmed=False)

        store.start_enrollment("s1", consent_granted=True, adult_confirmed=True, min_segments=2)
        bad_quality = store.add_segment(
            "s1",
            embedding=_basis(8, 0),
            quality_ok=False,
            quality_reason="Excessive background babble",
        )
        self.assertFalse(bad_quality.accepted)
        self.assertEqual(bad_quality.status, "poor_quality")

        # Silence audio segment fails quality via extractor validation.
        ext = _FakeDeterministicExtractor(_basis(8, 0))
        poor_audio = store.add_segment("s1", samples=[0.0] * 16_000, sample_rate=16_000, extractor=ext)
        self.assertFalse(poor_audio.accepted)
        self.assertEqual(poor_audio.status, "silence")

    def test_inconsistent_enrollment_rejected(self) -> None:
        store = TemporaryEnrollmentStore()
        store.start_enrollment(
            "s1",
            consent_granted=True,
            adult_confirmed=True,
            min_segments=2,
            min_consistency=0.75,
        )
        seg1 = store.add_segment("s1", embedding=_basis(8, 0))
        self.assertTrue(seg1.accepted)
        seg2_diff = store.add_segment("s1", embedding=_basis(8, 1))
        self.assertFalse(seg2_diff.accepted)
        self.assertEqual(seg2_diff.status, "inconsistent_segment")
        # Attempting completion with only 1 accepted segment fails cleanly.
        comp = store.complete_enrollment("s1")
        self.assertFalse(comp.completed)
        self.assertEqual(comp.status, "insufficient_segments")

    def test_complete_repeat_delete_disconnect_stop_and_session_isolation(self) -> None:
        store = TemporaryEnrollmentStore()
        # Session A enrolls speaker 0.
        store.start_enrollment("sess-a", consent_granted=True, adult_confirmed=True, min_segments=2)
        self.assertTrue(store.add_segment("sess-a", embedding=[1.0, 0.1, 0.0, 0.0]).accepted)
        self.assertTrue(store.add_segment("sess-a", embedding=[1.0, -0.1, 0.0, 0.0]).accepted)
        comp_a = store.complete_enrollment("sess-a")
        self.assertTrue(comp_a.completed)
        self.assertEqual(comp_a.embedding_dim, 4)

        # Session B enrolls orthogonal speaker 2.
        store.start_enrollment("sess-b", consent_granted=True, adult_confirmed=True, min_segments=2)
        self.assertTrue(store.add_segment("sess-b", embedding=[0.0, 0.0, 1.0, 0.0]).accepted)
        self.assertTrue(store.add_segment("sess-b", embedding=[0.0, 0.0, 1.0, 0.05]).accepted)
        comp_b = store.complete_enrollment("sess-b")
        self.assertTrue(comp_b.completed)

        # Ensure repr does not leak embedding floats.
        tmpl_a = store.get_template("sess-a")
        assert tmpl_a is not None
        self.assertNotIn("0.99", repr(tmpl_a))

        # Session isolation: probe for A matches A and rejects B.
        verifier = ShadowSpeakerVerifier(enrollment_store=store)
        res_aa = verifier.verify_embedding([1.0, 0.0, 0.0, 0.0], store.get_template("sess-a"))
        res_ab = verifier.verify_embedding([1.0, 0.0, 0.0, 0.0], store.get_template("sess-b"))
        self.assertEqual(res_aa.decision, DECISION_TARGET)
        self.assertEqual(res_ab.decision, DECISION_OTHER)

        # Repeated enrollment with allow_reenroll=False refuses overwrite.
        denied = store.start_enrollment(
            "sess-a", consent_granted=True, adult_confirmed=True, allow_reenroll=False
        )
        self.assertFalse(denied["started"])
        self.assertEqual(denied["status"], "already_enrolled")

        # Repeated enrollment with allow_reenroll=True replaces cleanly without mixing old vectors.
        restarted = store.start_enrollment(
            "sess-a", consent_granted=True, adult_confirmed=True, min_segments=2, allow_reenroll=True
        )
        self.assertTrue(restarted["started"])
        self.assertEqual(restarted["reenrollment_count"], 1)
        self.assertIsNone(store.get_template("sess-a"))
        self.assertTrue(store.add_segment("sess-a", embedding=[0.0, 1.0, 0.0, 0.0]).accepted)
        self.assertTrue(store.add_segment("sess-a", embedding=[0.0, 1.0, 0.0, 0.0]).accepted)
        self.assertTrue(store.complete_enrollment("sess-a").completed)
        # Old speaker 0 now rejected for sess-a; sess-b untouched.
        self.assertEqual(
            verifier.verify_embedding([1.0, 0.0, 0.0, 0.0], store.get_template("sess-a")).decision,
            DECISION_OTHER,
        )
        self.assertEqual(
            verifier.verify_embedding([0.0, 0.0, 1.0, 0.0], store.get_template("sess-b")).decision,
            DECISION_TARGET,
        )

        # Template deletion zeroizes RAM template and does not affect sess-b.
        old_tmpl = store.get_template("sess-a")
        del_res = store.delete_template("sess-a")
        self.assertTrue(del_res["deleted"])
        self.assertIsNone(store.get_template("sess-a"))
        assert old_tmpl is not None
        self.assertTrue(old_tmpl.is_deleted)
        self.assertEqual(verifier.verify_embedding([0.0, 1.0, 0.0, 0.0], old_tmpl).decision, DECISION_UNCERTAIN)
        self.assertIsNotNone(store.get_template("sess-b"))

        # Disconnect & stop cleanup clear remaining RAM state.
        store.on_disconnect("sess-b")
        self.assertIsNone(store.get_template("sess-b"))
        store.start_enrollment("sess-c", consent_granted=True, adult_confirmed=True, min_segments=2)
        store.add_segment("sess-c", embedding=[0.0, 0.0, 0.0, 1.0])
        reset_info = store.reset_enrollment("sess-c")
        self.assertTrue(reset_info["reset"])
        self.assertEqual(store.get_status("sess-c")["segment_count"], 0)
        store.start_enrollment("sess-c", consent_granted=True, adult_confirmed=True, min_segments=1)
        store.add_segment("sess-c", embedding=[0.0, 0.0, 0.0, 1.0])
        store.complete_enrollment("sess-c")
        stop_info = store.on_stop()
        self.assertEqual(stop_info["cleared_sessions"], 1)
        self.assertEqual(store.active_session_ids(), ())


class TestVerificationBoundariesAndModes(unittest.TestCase):
    def test_thresholds_boundaries_uncertainty_and_short_commands(self) -> None:
        thr = VerificationThresholds(
            accept_threshold=0.60,
            reject_threshold=0.30,
            short_command_duration_s=1.0,
            short_command_accept_margin=0.10,
            min_speech_duration_s=0.5,
        )
        verifier = ShadowSpeakerVerifier(thresholds=thr)
        tmpl = [1.0, 0.0]

        # Exact accept boundary: [cos, sin] with cos = 0.60
        at_accept = [0.60, math.sqrt(1.0 - 0.60**2)]
        res_acc = verifier.verify_embedding(at_accept, tmpl, speech_duration_s=1.2)
        self.assertEqual(res_acc.decision, DECISION_TARGET)
        self.assertTrue(res_acc.accepted)
        self.assertFalse(res_acc.calibrated)
        self.assertTrue(res_acc.shadow_mode)
        self.assertFalse(res_acc.mutates_playback)

        # Short command (<1.0s) raises effective accept threshold to 0.70 -> falls into uncertain.
        res_short = verifier.verify_embedding(at_accept, tmpl, speech_duration_s=0.7)
        self.assertEqual(res_short.decision, DECISION_UNCERTAIN)
        self.assertIsNone(res_short.accepted)
        self.assertTrue(res_short.abstained)
        self.assertTrue(res_short.short_command)

        # Below min_speech_duration_s -> insufficient_speech.
        res_too_short = verifier.verify_embedding(tmpl, tmpl, speech_duration_s=0.25)
        self.assertEqual(res_too_short.decision, DECISION_INSUFFICIENT_SPEECH)
        self.assertIsNone(res_too_short.accepted)

        # Exact reject boundary (0.30) is inside abstention [0.30, 0.60).
        at_reject = [0.30, math.sqrt(1.0 - 0.30**2)]
        res_unc = verifier.verify_embedding(at_reject, tmpl, speech_duration_s=1.5)
        self.assertEqual(res_unc.decision, DECISION_UNCERTAIN)
        self.assertTrue(res_unc.abstained)

        # Just below reject boundary -> other.
        below_reject = [0.29, math.sqrt(1.0 - 0.29**2)]
        res_other = verifier.verify_embedding(below_reject, tmpl, speech_duration_s=1.5)
        self.assertEqual(res_other.decision, DECISION_OTHER)
        self.assertFalse(res_other.accepted)

    def test_overlap_rejection_and_missing_model(self) -> None:
        verifier = ShadowSpeakerVerifier(extractor=_UnavailableExtractor())
        tmpl = [1.0, 0.0, 0.0, 0.0]

        # Even identical embedding with overlap_detected=True must NOT auto-accept.
        res_ov = verifier.verify_embedding(tmpl, tmpl, speech_duration_s=1.5, overlap_detected=True)
        self.assertNotEqual(res_ov.decision, DECISION_TARGET)
        self.assertFalse(res_ov.accepted)
        self.assertTrue(res_ov.overlap_detected)

        # Missing model returns model_unavailable cleanly.
        res_unavail = verifier.verify_audio(_make_tone(duration_s=1.0), 16_000, template=tmpl)
        self.assertEqual(res_unavail.decision, DECISION_MODEL_UNAVAILABLE)
        self.assertIsNone(res_unavail.accepted)

        # Real adapter with empty local-only external cache dir reports unavailable without crashing.
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            real_ext = ECAPAEmbeddingExtractor(
                ExtractorConfig(cache_dir=Path(tmp_dir) / "empty_hf", local_files_only=True, device="cpu")
            )
            loaded = real_ext.ensure_loaded()
            self.assertFalse(loaded)
            self.assertEqual(real_ext.status, "unavailable")
            self.assertIsNotNone(real_ext.unavailable_reason)

        # Invalid probe dimensions/NaN/zero-norm fail strictly.
        with self.assertRaises(ValueError):
            verifier.verify_embedding([1.0, 0.0], tmpl)
        with self.assertRaises(ValueError):
            verifier.verify_embedding([0.0, 0.0, 0.0, 0.0], tmpl)
        with self.assertRaises(ValueError):
            verifier.verify_embedding([1.0, float("nan"), 0.0, 0.0], tmpl)


class TestCalibrationMetricsAndTrials(unittest.TestCase):
    def test_split_leakage_prevention_and_calibration(self) -> None:
        clean_records = [
            SplitSegmentRecord("cal1", "c1_e1", "calibration", "enrollment"),
            SplitSegmentRecord("cal1", "c1_t1", "calibration", "test"),
            SplitSegmentRecord("cal2", "c2_e1", "calibration", "enrollment"),
            SplitSegmentRecord("cal2", "c2_t1", "calibration", "test"),
            SplitSegmentRecord("eval1", "e1_e1", "evaluation", "enrollment"),
            SplitSegmentRecord("eval1", "e1_t1", "evaluation", "test"),
        ]
        report = validate_speaker_splits(clean_records)
        self.assertTrue(report.valid)
        self.assertEqual(report.calibration_speakers, ("cal1", "cal2"))
        self.assertEqual(report.evaluation_speakers, ("eval1",))

        # Speaker shared between calibration & evaluation must fail.
        with self.assertRaises(DataLeakageError):
            validate_speaker_splits(
                clean_records + [SplitSegmentRecord("cal1", "e_leak", "evaluation", "test")]
            )

        # Reused segment across enrollment and test must fail.
        with self.assertRaises(DataLeakageError):
            validate_speaker_splits(
                clean_records[:-1] + [SplitSegmentRecord("eval1", "e1_e1", "evaluation", "test")]
            )

        # Eval speaker without dedicated enrollment must fail.
        with self.assertRaises(DataLeakageError):
            validate_speaker_splits(
                clean_records + [SplitSegmentRecord("eval2", "e2_t1", "evaluation", "test")]
            )

        # Insufficient calibration data refuses to mark calibrated.
        insufficient = calibrate_thresholds([0.8, 0.9], [0.1, 0.2], calibration_speakers=1)
        self.assertFalse(insufficient.calibrated)
        self.assertEqual(insufficient.status, "insufficient_calibration_data")

        # Sufficient disjoint calibration scores succeed.
        cal = calibrate_thresholds(
            genuine_scores=[0.75, 0.80, 0.82, 0.78, 0.85, 0.77],
            impostor_scores=[0.10, 0.15, 0.22, 0.18, 0.25, 0.12],
            calibration_speakers=3,
            min_trials_per_class=5,
        )
        self.assertTrue(cal.calibrated)
        self.assertTrue(cal.thresholds.calibrated)
        self.assertLessEqual(cal.thresholds.reject_threshold, cal.thresholds.accept_threshold)

    def test_metric_denominators_and_missing_measurements(self) -> None:
        obs = [
            TrialObservation("target", DECISION_TARGET, similarity=0.85, decision_latency_ms=4.0, inference_ms=2.0),
            TrialObservation("target", DECISION_OTHER, similarity=0.10, decision_latency_ms=5.0, inference_ms=3.0),
            TrialObservation("target", DECISION_UNCERTAIN, similarity=0.40, decision_latency_ms=6.0, inference_ms=None),
            TrialObservation("target", DECISION_INSUFFICIENT_SPEECH, similarity=None, decision_latency_ms=1.0),
            TrialObservation("other", DECISION_TARGET, similarity=0.70, decision_latency_ms=4.5, inference_ms=2.5),
            TrialObservation("other", DECISION_OTHER, similarity=0.05, decision_latency_ms=3.5, inference_ms=2.0),
            TrialObservation("other", DECISION_UNCERTAIN, similarity=0.35, decision_latency_ms=4.0, inference_ms=2.0),
            TrialObservation("overlap", DECISION_UNCERTAIN, similarity=0.80, decision_latency_ms=5.0, inference_ms=2.5),
            TrialObservation("silence", DECISION_INSUFFICIENT_SPEECH, similarity=None, decision_latency_ms=0.5),
        ]
        summary = summarize_verification_metrics(obs, is_real_data=False)
        self.assertEqual(summary["denominators"]["false_rejection_rate"], 4)
        self.assertAlmostEqual(summary["rates"]["false_rejection_rate"], 1 / 4)
        self.assertAlmostEqual(summary["rates"]["target_non_accept_rate"], 3 / 4)
        self.assertEqual(summary["denominators"]["false_acceptance_rate"], 3)
        self.assertAlmostEqual(summary["rates"]["false_acceptance_rate"], 1 / 3)
        self.assertEqual(summary["denominators"]["abstention_rate"], 9)
        self.assertAlmostEqual(summary["rates"]["abstention_rate"], 3 / 9)
        self.assertAlmostEqual(summary["rates"]["coverage"], 4 / 9)
        self.assertEqual(summary["counts"]["overlap_false_accepts"], 0)
        self.assertEqual(summary["counts"]["missing_similarity_count"], 2)
        self.assertIsNone(summary["latency_ms"]["cold_start_ms"])
        self.assertEqual(summary["latency_ms"]["enrollment"]["count"], 0)
        self.assertIsNone(summary["latency_ms"]["enrollment"]["p50"])
        self.assertFalse(summary["eer"]["available"])
        self.assertIsNone(summary["eer"]["eer"])

        # Empty observations produce None rates, never divide-by-zero or fake 0.0.
        empty_summary = summarize_verification_metrics([])
        self.assertIsNone(empty_summary["rates"]["false_acceptance_rate"])
        self.assertIsNone(empty_summary["rates"]["false_rejection_rate"])
        self.assertIsNone(empty_summary["rates"]["coverage"])
        self.assertFalse(compute_eer([], [], is_real_data=True)["available"])

    def test_redacted_trial_exporter_schema_and_null_preservation(self) -> None:
        verifier = ShadowSpeakerVerifier()
        res = verifier.verify_embedding([1.0, 0.0], [1.0, 0.0], speech_duration_s=1.2)
        row = trial_from_verification(
            res,
            sha=DEFAULT_BASE_SHA,
            run_id="synthetic-01",
            trial_id="t1",
            condition="target",
            truth="target",
            source="synthetic",
            lang="hi-IN",
            snr_db=10,
            candidate_frame=16000,
            accepted_frame=17024,
            rejected_packets=5,
        )
        self.assertEqual(tuple(row.keys()), TRIAL_FIELDS)
        self.assertIsNone(row["first_silent_frame"])
        self.assertIsNone(row["stale_rendered_samples"])
        self.assertIsNone(row["physical_onset_ms"])
        self.assertIsNone(row["accepted_vad_ms"])
        self.assertIsNone(row["tutor_silence_ms"])
        self.assertEqual(row["rejected_packets"], 5)

        payload = export_trials_json([row])
        parsed = json.loads(payload)
        self.assertEqual(len(parsed), 1)
        self.assertNotIn("embedding", parsed[0])
        self.assertNotIn("similarity", parsed[0])

        # Duplicate (sha, run_id, trial_id) must fail.
        with self.assertRaises(ValueError):
            export_trials_json([row, row])

        # Private keys must be rejected.
        with self.assertRaises(ValueError):
            build_redacted_trial_row(
                run_id="r1",
                trial_id="x",
                condition="target",
                truth="target",
                accepted=True,
                source="synthetic",
                detector="ecapa-tdnn-shadow",
                sample_rate=16000,
                calibrated=False,
                extra_context={"embedding": [0.1, 0.2]},
            )

        manifest_entry = build_private_run_manifest_entry(
            run_id="synthetic-01", tutor_playback_active=False, recorded_duration_s=2.0
        )
        self.assertFalse(manifest_entry["tutor_playback_active"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
