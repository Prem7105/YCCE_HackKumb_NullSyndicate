"""Paired denoising & ECAPA speaker verification impact benchmark helpers."""
from __future__ import annotations

from dataclasses import asdict
import math
from typing import Any, Sequence

from speaker import (
    ECAPAEmbeddingExtractor,
    ShadowSpeakerVerifier,
    TemporaryEnrollmentStore,
    VerificationThresholds,
    cosine_similarity,
)
from .adapters import EnhancementAdapterProtocol, EnhancementResult
from .metrics import PairedSignalMetrics, evaluate_enhancement_pair
from .noise import DEFAULT_SNRS_DB, NOISE_TYPES, generate_noise_waveform, mix_at_snr


def run_paired_denoise_benchmark(
    adapters: Sequence[EnhancementAdapterProtocol],
    clean_utterances: Sequence[tuple[str, Sequence[float]]],
    competing_speech: Sequence[float],
    *,
    sample_rate: int = 16_000,
    noise_types: Sequence[str] = NOISE_TYPES,
    snrs_db: Sequence[float] = DEFAULT_SNRS_DB,
    seed: int = 42,
) -> dict[str, Any]:
    """Run clean degradation + paired noise matrix across identical inputs per adapter."""
    clean_rows: list[dict[str, Any]] = []
    noisy_rows: list[dict[str, Any]] = []

    for utt_idx, (utt_id, clean_wave) in enumerate(clean_utterances):
        for adapter in adapters:
            res = adapter.enhance(clean_wave, sample_rate)
            m = evaluate_enhancement_pair(clean_wave, clean_wave, res)
            clean_rows.append(
                {
                    "utterance_id": utt_id,
                    "condition": "clean",
                    "snr_db": None,
                    **asdict(m),
                }
            )

        for n_idx, n_type in enumerate(noise_types):
            raw_noise = generate_noise_waveform(
                n_type,
                len(clean_wave),
                sample_rate,
                seed=seed + utt_idx * 100 + n_idx,
                competing_speech=competing_speech,
            )
            for snr in snrs_db:
                pair = mix_at_snr(clean_wave, raw_noise, snr, noise_type=n_type)
                for adapter in adapters:
                    res: EnhancementResult = adapter.enhance(pair.mixed, sample_rate)
                    m: PairedSignalMetrics = evaluate_enhancement_pair(
                        pair.clean, pair.mixed, res
                    )
                    noisy_rows.append(
                        {
                            "utterance_id": utt_id,
                            "condition": n_type,
                            "target_snr_db": float(snr),
                            "measured_input_snr_db": pair.measured_snr_db,
                            **asdict(m),
                        }
                    )

    return {
        "clean_degradation": clean_rows,
        "noisy_matrix": noisy_rows,
        "summary": summarize_paired_rows(clean_rows, noisy_rows),
    }


def _mean_or_none(vals: Sequence[float | None]) -> float | None:
    clean = [float(v) for v in vals if v is not None and math.isfinite(float(v))]
    return (sum(clean) / len(clean)) if clean else None


def summarize_paired_rows(
    clean_rows: Sequence[dict[str, Any]],
    noisy_rows: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize per-adapter clean degradation and per-noise/SNR averages."""
    adapters = sorted({r["adapter_name"] for r in clean_rows} | {r["adapter_name"] for r in noisy_rows})
    summary: dict[str, Any] = {}
    for name in adapters:
        c_rows = [r for r in clean_rows if r["adapter_name"] == name and r["status"] == "ok"]
        n_rows = [r for r in noisy_rows if r["adapter_name"] == name and r["status"] == "ok"]
        unavail = [r for r in noisy_rows if r["adapter_name"] == name and r["status"] != "ok"]
        if not c_rows and not n_rows:
            summary[name] = {
                "status": unavail[0]["status"] if unavail else "unavailable",
                "reason": unavail[0].get("reason") if unavail else None,
            }
            continue

        by_snr: dict[str, Any] = {}
        for snr in sorted({r["target_snr_db"] for r in n_rows}):
            s_rows = [r for r in n_rows if r["target_snr_db"] == snr]
            by_snr[str(snr)] = {
                "count": len(s_rows),
                "mean_input_snr_db": _mean_or_none([r["input_snr_db"] for r in s_rows]),
                "mean_output_aligned_snr_db": _mean_or_none([r["output_aligned_snr_db"] for r in s_rows]),
                "mean_snr_improvement_db": _mean_or_none([r["snr_improvement_db"] for r in s_rows]),
                "mean_input_si_sdr_db": _mean_or_none([r["input_si_sdr_db"] for r in s_rows]),
                "mean_output_si_sdr_db": _mean_or_none([r["output_si_sdr_db"] for r in s_rows]),
                "mean_si_sdr_improvement_db": _mean_or_none([r["si_sdr_improvement_db"] for r in s_rows]),
                "mean_speech_distortion": _mean_or_none([r["normalized_speech_distortion"] for r in s_rows]),
            }

        by_noise: dict[str, Any] = {}
        for n_type in sorted({r["condition"] for r in n_rows}):
            nt_rows = [r for r in n_rows if r["condition"] == n_type]
            by_noise[n_type] = {
                "count": len(nt_rows),
                "mean_snr_improvement_db": _mean_or_none([r["snr_improvement_db"] for r in nt_rows]),
                "mean_si_sdr_improvement_db": _mean_or_none([r["si_sdr_improvement_db"] for r in nt_rows]),
                "mean_speech_distortion": _mean_or_none([r["normalized_speech_distortion"] for r in nt_rows]),
            }

        summary[name] = {
            "status": "ok",
            "clean_degradation": {
                "count": len(c_rows),
                "mean_si_sdr_db": _mean_or_none([r["output_si_sdr_db"] for r in c_rows]),
                "mean_aligned_snr_db": _mean_or_none([r["output_aligned_snr_db"] for r in c_rows]),
                "mean_speech_distortion": _mean_or_none([r["normalized_speech_distortion"] for r in c_rows]),
                "mean_gain_ratio": _mean_or_none([r["gain_ratio"] for r in c_rows]),
                "clipped_samples_total": sum(r["clipped_samples"] for r in c_rows),
            },
            "noisy_overall": {
                "count": len(n_rows),
                "mean_snr_improvement_db": _mean_or_none([r["snr_improvement_db"] for r in n_rows]),
                "mean_si_sdr_improvement_db": _mean_or_none([r["si_sdr_improvement_db"] for r in n_rows]),
                "mean_speech_distortion": _mean_or_none([r["normalized_speech_distortion"] for r in n_rows]),
                "mean_gain_ratio": _mean_or_none([r["gain_ratio"] for r in n_rows]),
                "mean_xcorr_lag_samples": _mean_or_none([r["xcorr_lag_samples"] for r in n_rows]),
                "mean_xcorr_lag_ms": _mean_or_none([r["xcorr_lag_ms"] for r in n_rows]),
                "mean_processing_ms": _mean_or_none([r["processing_ms"] for r in n_rows]),
                "mean_inference_ms": _mean_or_none([r["inference_ms"] for r in n_rows]),
                "mean_resampling_ms": _mean_or_none([r["resampling_ms"] for r in n_rows]),
                "mean_rtf": _mean_or_none([r["real_time_factor"] for r in n_rows]),
                "max_peak_memory_mb": max((r["peak_memory_mb"] for r in n_rows if r["peak_memory_mb"] is not None), default=None),
                "clipped_samples_total": sum(r["clipped_samples"] for r in n_rows),
                "duration_consistent_all": all(r["duration_consistent"] for r in n_rows),
            },
            "by_snr": by_snr,
            "by_noise": by_noise,
        }
    return summary


def evaluate_speaker_verification_impact(
    extractor: ECAPAEmbeddingExtractor,
    adapters: Sequence[EnhancementAdapterProtocol],
    *,
    enroll_segments: Sequence[Sequence[float]],
    same_speaker_eval: Sequence[tuple[str, Sequence[float]]],
    other_speaker_eval: Sequence[tuple[str, Sequence[float]]],
    short_utterance: Sequence[float],
    overlap_pair: tuple[Sequence[float], Sequence[float]],
    sample_rate: int = 16_000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compare baseline vs enhanced ECAPA similarities using strictly separate enroll/eval data.

    Never tunes thresholds on evaluation samples and never claims FAR/FRR/EER
    without sufficient independent multi-speaker trials.
    """
    if not extractor.ensure_loaded():
        return {
            "status": "model_unavailable",
            "reason": extractor.unavailable_reason,
        }

    store = TemporaryEnrollmentStore()
    sid = "phase2-spk1-clean-enroll"
    store.start_enrollment(
        sid,
        consent_granted=True,
        adult_confirmed=True,
        min_segments=len(enroll_segments),
        min_consistency=0.30,
    )
    try:
        for seg in enroll_segments:
            seg_res = store.add_segment(sid, samples=seg, sample_rate=sample_rate, extractor=extractor)
            if not seg_res.accepted:
                return {"status": "enrollment_failed", "reason": seg_res.reason}
        comp = store.complete_enrollment(sid)
        if not comp.completed:
            return {"status": "enrollment_failed", "reason": comp.reason}

        verifier = ShadowSpeakerVerifier(
            thresholds=VerificationThresholds(
                accept_threshold=0.45,
                reject_threshold=0.25,
                calibrated=False,
                calibration_source="uncalibrated_placeholder_not_for_accuracy_claims",
            ),
            extractor=extractor,
            enrollment_store=store,
        )
        tmpl = store.get_template(sid)
        assert tmpl is not None

        # Precompute clean reference embeddings for clean-speech speaker degradation checks.
        clean_ref_embs: dict[str, tuple[float, ...]] = {}
        for uid, wav in same_speaker_eval:
            ext = extractor.extract_embedding(wav, sample_rate)
            if ext.status == "ok" and ext.embedding is not None:
                clean_ref_embs[uid] = ext.embedding

        # Build test cases: clean, noisy background (10dB, 0dB), short (clean + 10dB), other (clean + 10dB), overlap (0dB).
        results_by_adapter: dict[str, Any] = {}
        for adapter in adapters:
            if not adapter.ensure_loaded():
                results_by_adapter[adapter.name] = {
                    "status": adapter.status,
                    "reason": adapter.unavailable_reason,
                }
                continue

            clean_sims: list[float] = []
            clean_emb_retention: list[float] = []
            noisy10_same_sims: list[float] = []
            noisy0_same_sims: list[float] = []
            other_clean_sims: list[float] = []
            other_noisy10_sims: list[float] = []

            for idx, (uid, wav) in enumerate(same_speaker_eval):
                enh_clean = adapter.enhance(wav, sample_rate)
                if enh_clean.status == "ok" and enh_clean.samples is not None:
                    v = verifier.verify_audio(enh_clean.samples, sample_rate, template=tmpl)
                    if v.similarity is not None:
                        clean_sims.append(v.similarity)
                    e_enh = extractor.extract_embedding(enh_clean.samples, sample_rate)
                    if e_enh.status == "ok" and e_enh.embedding is not None and uid in clean_ref_embs:
                        clean_emb_retention.append(
                            cosine_similarity(clean_ref_embs[uid], e_enh.embedding)
                        )

                bg = generate_noise_waveform("background", len(wav), sample_rate, seed=seed + idx)
                for snr, bucket in ((10.0, noisy10_same_sims), (0.0, noisy0_same_sims)):
                    pair = mix_at_snr(wav, bg, snr, noise_type="background")
                    enh_n = adapter.enhance(pair.mixed, sample_rate)
                    if enh_n.status == "ok" and enh_n.samples is not None:
                        v = verifier.verify_audio(enh_n.samples, sample_rate, template=tmpl)
                        if v.similarity is not None:
                            bucket.append(v.similarity)

            for idx, (_, wav) in enumerate(other_speaker_eval):
                enh_oc = adapter.enhance(wav, sample_rate)
                if enh_oc.status == "ok" and enh_oc.samples is not None:
                    v = verifier.verify_audio(enh_oc.samples, sample_rate, template=tmpl)
                    if v.similarity is not None:
                        other_clean_sims.append(v.similarity)
                bg = generate_noise_waveform("background", len(wav), sample_rate, seed=seed + 50 + idx)
                pair = mix_at_snr(wav, bg, 10.0, noise_type="background")
                enh_on = adapter.enhance(pair.mixed, sample_rate)
                if enh_on.status == "ok" and enh_on.samples is not None:
                    v = verifier.verify_audio(enh_on.samples, sample_rate, template=tmpl)
                    if v.similarity is not None:
                        other_noisy10_sims.append(v.similarity)

            # Short utterance (~0.7s) clean and 10 dB background
            short_bg = generate_noise_waveform("background", len(short_utterance), sample_rate, seed=seed + 99)
            short_10 = mix_at_snr(short_utterance, short_bg, 10.0, noise_type="background")
            enh_sc = adapter.enhance(short_utterance, sample_rate)
            enh_sn = adapter.enhance(short_10.mixed, sample_rate)
            v_sc = verifier.verify_audio(enh_sc.samples, sample_rate, template=tmpl) if enh_sc.samples else None
            v_sn = verifier.verify_audio(enh_sn.samples, sample_rate, template=tmpl) if enh_sn.samples else None

            # Overlapping speech (target + competing speaker at 0 dB)
            tgt_ov, oth_ov = overlap_pair
            ov_len = min(len(tgt_ov), len(oth_ov))
            ov_mix = mix_at_snr(tgt_ov[:ov_len], oth_ov[:ov_len], 0.0, noise_type="competing_speech")
            enh_ov = adapter.enhance(ov_mix.mixed, sample_rate)
            v_ov_flagged = (
                verifier.verify_audio(enh_ov.samples, sample_rate, template=tmpl, overlap_detected=True)
                if enh_ov.samples
                else None
            )
            v_ov_raw = (
                verifier.verify_audio(enh_ov.samples, sample_rate, template=tmpl, overlap_detected=False)
                if enh_ov.samples
                else None
            )

            results_by_adapter[adapter.name] = {
                "status": "ok",
                "same_speaker_clean_mean_sim": _mean_or_none(clean_sims),
                "clean_speaker_embedding_retention": _mean_or_none(clean_emb_retention),
                "same_speaker_10db_mean_sim": _mean_or_none(noisy10_same_sims),
                "same_speaker_0db_mean_sim": _mean_or_none(noisy0_same_sims),
                "other_speaker_clean_mean_sim": _mean_or_none(other_clean_sims),
                "other_speaker_10db_mean_sim": _mean_or_none(other_noisy10_sims),
                "short_utterance_clean": {
                    "similarity": v_sc.similarity if v_sc else None,
                    "decision": v_sc.decision if v_sc else None,
                },
                "short_utterance_10db": {
                    "similarity": v_sn.similarity if v_sn else None,
                    "decision": v_sn.decision if v_sn else None,
                },
                "overlap_0db": {
                    "raw_unflagged_similarity": v_ov_raw.similarity if v_ov_raw else None,
                    "raw_unflagged_decision": v_ov_raw.decision if v_ov_raw else None,
                    "conservative_flagged_decision": v_ov_flagged.decision if v_ov_flagged else None,
                    "conservative_accepted": v_ov_flagged.accepted if v_ov_flagged else None,
                },
            }

        return {
            "status": "ok",
            "calibrated": False,
            "accuracy_far_frr_eer_claimed": False,
            "note": (
                "Two public SpeechBrain speakers (disjoint enroll spk1_snt1..2 vs held-out eval); "
                "reports raw cosine similarity impact only, not validated FAR/FRR/EER."
            ),
            "adapters": results_by_adapter,
        }
    finally:
        store.on_stop()
