"""Deterministic dependency-free unit tests for Phase 2 enhancement harness.

Runs without model weights, PyTorch, NumPy, GPU, or microphone input.
Verifies lazy loading, explicit unavailability, resampling, alignment lag,
SNR/SI-SDR metrics, clipping/invalid output detection, and disjoint speaker
impact checks.
"""
from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EXPERIMENT_ROOT = Path(__file__).resolve().parents[1]
if str(EXPERIMENT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXPERIMENT_ROOT))

import enhancement  # noqa: E402
from enhancement import (  # noqa: E402
    DEFAULT_SNRS_DB,
    NOISE_TYPES,
    DeepFilterNetAdapter,
    EnhancementResult,
    MetricGANPlusAdapter,
    PassthroughBaselineAdapter,
    RNNoiseAdapter,
    compute_si_sdr_and_distortion,
    compute_snr_db,
    estimate_xcorr_lag,
    evaluate_enhancement_pair,
    evaluate_speaker_verification_impact,
    generate_noise_waveform,
    mix_at_snr,
    resample_audio,
    run_paired_denoise_benchmark,
)
from speaker import ExtractionResult, l2_normalize, preprocess_audio  # noqa: E402


def _make_speech_like_burst(duration_s: float = 1.0, sample_rate: int = 16_000, amp: float = 0.25) -> list[float]:
    n = int(round(duration_s * sample_rate))
    out: list[float] = []
    for i in range(n):
        t = i / sample_rate
        env = 1.0 if 0.15 <= t <= 0.85 else 0.05
        out.append(amp * env * (0.6 * math.sin(2.0 * math.pi * 210.0 * t) + 0.4 * math.sin(2.0 * math.pi * 430.0 * t)))
    return out


class _FakeShiftAndScaleAdapter:
    """Test double simulating fixed lag, gain scaling, and optional clipping."""

    name = "fake_delayed_denoiser"
    native_sample_rate = 16_000
    model_license = "MIT-test"
    model_revision = "test-0"

    def __init__(self, *, lag_samples: int = 0, scale: float = 1.0, clip_index: int | None = None) -> None:
        self.lag_samples = lag_samples
        self.scale = scale
        self.clip_index = clip_index

    @property
    def is_ready(self) -> bool:
        return True

    @property
    def status(self) -> str:
        return "ready"

    @property
    def unavailable_reason(self) -> str | None:
        return None

    def ensure_loaded(self) -> bool:
        return True

    def enhance(self, samples, sample_rate: int = 16_000) -> EnhancementResult:
        arr = [float(x) * self.scale for x in samples]
        if self.lag_samples > 0:
            arr = [0.0] * self.lag_samples + arr[: len(arr) - self.lag_samples]
        if self.clip_index is not None and 0 <= self.clip_index < len(arr):
            arr[self.clip_index] = 1.0
        clipped = sum(1 for x in arr if abs(x) >= 0.999)
        overflow = sum(1 for x in arr if abs(x) > 1.0)
        return EnhancementResult(
            status="ok",
            adapter_name=self.name,
            samples=tuple(arr),
            sample_rate=sample_rate,
            native_sample_rate=16_000,
            input_num_samples=len(samples),
            output_num_samples=len(arr),
            duration_consistent=(len(arr) == len(samples)),
            cold_start_ms=0.0,
            processing_ms=2.5,
            inference_ms=2.0,
            resampling_ms=0.5,
            algorithmic_delay_ms=self.lag_samples * 1000.0 / sample_rate,
            peak_memory_mb=0.1,
            clipped_samples=clipped,
            overflow_samples=overflow,
            max_abs=max(abs(x) for x in arr),
            device="cpu",
            model_license=self.model_license,
            model_revision=self.model_revision,
        )


class _FakeInvalidOutputAdapter:
    name = "fake_nan"
    native_sample_rate = 16_000
    model_license = "N/A"
    model_revision = None
    is_ready = True
    status = "ready"
    unavailable_reason = None

    def ensure_loaded(self) -> bool:
        return True

    def enhance(self, samples, sample_rate: int = 16_000) -> EnhancementResult:
        return EnhancementResult(
            status="invalid_output",
            adapter_name=self.name,
            sample_rate=sample_rate,
            native_sample_rate=16_000,
            input_num_samples=len(samples),
            reason="Simulated non-finite output",
        )


class TestLazyAndUnavailableAdapters(unittest.TestCase):
    def test_lazy_import_and_explicit_unavailable_states(self) -> None:
        probe = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    f"import sys; sys.path.insert(0, {str(EXPERIMENT_ROOT)!r}); "
                    "import enhancement; "
                    "assert all(m not in sys.modules for m in ('pyrnnoise', 'speechbrain', 'torch', 'df'))"
                ),
            ],
            check=False,
        )
        self.assertEqual(probe.returncode, 0)

        # DeepFilterNet reports explicit unavailable state without crashing.
        df = DeepFilterNetAdapter()
        self.assertEqual(df.status, "unloaded")
        self.assertFalse(df.ensure_loaded())
        self.assertEqual(df.status, "unavailable")
        self.assertIsNotNone(df.unavailable_reason)
        res_df = df.enhance(_make_speech_like_burst(0.5), 16_000)
        self.assertEqual(res_df.status, "model_unavailable")
        self.assertIsNone(res_df.samples)

        # RNNoise explicitly rejects CUDA requests without pretending to use GPU.
        rn_cuda = RNNoiseAdapter(device="cuda")
        self.assertFalse(rn_cuda.ensure_loaded())
        self.assertEqual(rn_cuda.status, "unavailable")

        # MetricGAN+ reports explicit unavailable when local cache is empty & offline.
        with tempfile.TemporaryDirectory() as tmp_dir:
            mg = MetricGANPlusAdapter(
                device="cpu",
                cache_dir=str(Path(tmp_dir) / "empty_mg"),
                local_files_only=True,
            )
            self.assertFalse(mg.ensure_loaded())
            self.assertEqual(mg.status, "unavailable")
            self.assertIsNotNone(mg.unavailable_reason)


class TestBaselineResamplingAndValidation(unittest.TestCase):
    def test_passthrough_validation_stereo_and_resample(self) -> None:
        base = PassthroughBaselineAdapter()
        wave = _make_speech_like_burst(0.5, 16_000)
        res = base.enhance(wave, 16_000)
        self.assertEqual(res.status, "ok")
        self.assertTrue(res.duration_consistent)
        self.assertEqual(res.output_num_samples, len(wave))
        self.assertEqual(res.clipped_samples, 0)

        # Stereo -> mono collapse + 48k -> 16k resample.
        tone_48k = _make_speech_like_burst(0.25, 48_000)
        stereo = [tone_48k, tone_48k]
        res_48 = base.enhance(stereo, 48_000)
        self.assertEqual(res_48.status, "ok")
        self.assertEqual(res_48.sample_rate, 16_000)
        self.assertEqual(res_48.output_num_samples, 4_000)

        # Roundtrip resampling preserves duration.
        up, _ = resample_audio(wave, 16_000, 48_000)
        down, _ = resample_audio(up, 48_000, 16_000)
        self.assertEqual(len(up), 24_000)
        self.assertEqual(len(down), len(wave))

        # Invalid sample rate, empty input, NaN rejected cleanly.
        self.assertEqual(base.enhance(wave, 100).status, "invalid_sample_rate")
        self.assertEqual(base.enhance([], 16_000).status, "invalid_input")
        bad = list(wave)
        bad[10] = float("nan")
        self.assertEqual(base.enhance(bad, 16_000).status, "invalid_input")


class TestNoiseMixingAndSignalMetrics(unittest.TestCase):
    def test_noise_generators_and_exact_snr_levels(self) -> None:
        clean = _make_speech_like_burst(0.8, 16_000)
        comp = _make_speech_like_burst(0.8, 16_000, amp=0.18)
        for n_type in NOISE_TYPES:
            noise = generate_noise_waveform(n_type, len(clean), 16_000, seed=42, competing_speech=comp)
            self.assertEqual(len(noise), len(clean))
            for snr in DEFAULT_SNRS_DB:
                pair = mix_at_snr(clean, noise, snr, noise_type=n_type)
                self.assertAlmostEqual(pair.measured_snr_db, snr, places=5)
                self.assertEqual(len(pair.mixed), len(clean))

    def test_lag_alignment_si_sdr_and_clipping(self) -> None:
        clean = _make_speech_like_burst(0.6, 16_000)
        bg = generate_noise_waveform("background", len(clean), 16_000, seed=7)
        pair = mix_at_snr(clean, bg, 5.0, noise_type="background")

        # 1) Exact clean identity has zero lag and high SI-SDR.
        base = PassthroughBaselineAdapter()
        clean_res = base.enhance(clean, 16_000)
        clean_metrics = evaluate_enhancement_pair(clean, clean, clean_res)
        self.assertEqual(clean_metrics.xcorr_lag_samples, 0)
        self.assertGreater(clean_metrics.output_si_sdr_db, 50.0)
        self.assertAlmostEqual(clean_metrics.normalized_speech_distortion, 0.0, places=6)

        # 2) Delayed clean replica (+80 samples = 5 ms) detected by xcorr alignment.
        delayed_adapter = _FakeShiftAndScaleAdapter(lag_samples=80, scale=0.8, clip_index=500)
        del_res = delayed_adapter.enhance(clean, 16_000)
        align = estimate_xcorr_lag(clean, del_res.samples, 16_000)
        self.assertEqual(align.lag_samples, 80)
        self.assertAlmostEqual(align.lag_ms, 5.0, places=3)

        del_metrics = evaluate_enhancement_pair(clean, pair.mixed, del_res)
        self.assertEqual(del_metrics.clipped_samples, 1)
        self.assertGreater(del_metrics.si_sdr_improvement_db, 0.0)
        self.assertIsNotNone(del_metrics.real_time_factor)

        # 3) SNR helper and SI-SDR helper sanity.
        snr_in = compute_snr_db(pair.clean, pair.mixed)
        self.assertAlmostEqual(snr_in, 5.0, places=4)
        si_in, dist_in, _ = compute_si_sdr_and_distortion(pair.clean, pair.mixed)
        self.assertAlmostEqual(si_in, 5.0, places=1)
        self.assertGreater(dist_in, 0.4)

    def test_paired_benchmark_harness_handles_invalid_and_unavailable(self) -> None:
        clean = _make_speech_like_burst(0.5, 16_000)
        comp = _make_speech_like_burst(0.5, 16_000, amp=0.2)
        report = run_paired_denoise_benchmark(
            adapters=[PassthroughBaselineAdapter(), DeepFilterNetAdapter(), _FakeInvalidOutputAdapter()],
            clean_utterances=[("utt1", clean)],
            competing_speech=comp,
            noise_types=("fan", "keyboard"),
            snrs_db=(10.0, 20.0),
            seed=42,
        )
        summary = report["summary"]
        self.assertEqual(summary["baseline_passthrough"]["status"], "ok")
        self.assertEqual(summary["deepfilternet"]["status"], "model_unavailable")
        self.assertEqual(summary["fake_nan"]["status"], "invalid_output")
        self.assertEqual(summary["baseline_passthrough"]["noisy_overall"]["count"], 4)
        self.assertAlmostEqual(summary["baseline_passthrough"]["noisy_overall"]["mean_snr_improvement_db"], 0.0, places=4)

    def test_speaker_verification_impact_offline_contract(self) -> None:
        class _ToneExtractor:
            is_ready = True
            status = "ready"
            unavailable_reason = None
            embedding_dim = 4

            def ensure_loaded(self) -> bool:
                return True

            def extract_embedding(self, samples, sample_rate: int = 16_000) -> ExtractionResult:
                mono, val = preprocess_audio(samples, sample_rate)
                if not val.valid:
                    return ExtractionResult(status=val.status, audio_validation=val, reason=val.reason)
                # Project onto 210 Hz (target) vs 370 Hz (other) mathematically without numpy.
                c1 = sum(x * math.sin(2.0 * math.pi * 210.0 * i / sample_rate) for i, x in enumerate(mono))
                c2 = sum(x * math.sin(2.0 * math.pi * 370.0 * i / sample_rate) for i, x in enumerate(mono))
                vec = l2_normalize([abs(c1) + 1e-6, abs(c2) + 1e-6, 0.0, 0.0])
                return ExtractionResult(
                    status="ok",
                    embedding=vec,
                    embedding_dim=4,
                    audio_validation=val,
                    device="cpu",
                    inference_ms=1.0,
                )

        def _tone(freq: float, dur: float = 0.8) -> list[float]:
            return [0.25 * math.sin(2.0 * math.pi * freq * i / 16_000) for i in range(int(dur * 16_000))]

        impact = evaluate_speaker_verification_impact(
            _ToneExtractor(),  # type: ignore[arg-type]
            [PassthroughBaselineAdapter(), DeepFilterNetAdapter()],
            enroll_segments=[_tone(210.0, 0.9), _tone(210.0, 0.9)],
            same_speaker_eval=[("s1", _tone(210.0, 0.9))],
            other_speaker_eval=[("o1", _tone(370.0, 0.9))],
            short_utterance=_tone(210.0, 0.7),
            overlap_pair=(_tone(210.0, 0.9), _tone(370.0, 0.9)),
            seed=42,
        )
        self.assertEqual(impact["status"], "ok")
        self.assertFalse(impact["calibrated"])
        self.assertFalse(impact["accuracy_far_frr_eer_claimed"])
        base_res = impact["adapters"]["baseline_passthrough"]
        self.assertGreater(base_res["same_speaker_clean_mean_sim"], 0.95)
        self.assertLess(base_res["other_speaker_clean_mean_sim"], 0.20)
        self.assertFalse(base_res["overlap_0db"]["conservative_accepted"])
        self.assertEqual(impact["adapters"]["deepfilternet"]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main(verbosity=2)
