"""Signal-level paired audio enhancement quality and latency metrics.

Pure-Python stdlib implementation (with optional NumPy acceleration when
available) so deterministic offline tests never require NumPy or PyTorch.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from .adapters import EnhancementResult

EPS = 1e-12


@dataclass(frozen=True)
class AlignmentResult:
    """Lag-aligned segments between clean reference and candidate waveform."""

    lag_samples: int
    lag_ms: float
    peak_correlation: float
    aligned_ref: tuple[float, ...]
    aligned_est: tuple[float, ...]


@dataclass(frozen=True)
class PairedSignalMetrics:
    """Paired objective quality, latency, lag, clipping, and distortion summary."""

    adapter_name: str
    status: str
    sample_rate: int
    audio_duration_s: float
    input_snr_db: float | None
    output_unaligned_snr_db: float | None
    output_aligned_snr_db: float | None
    snr_improvement_db: float | None
    input_si_sdr_db: float | None
    output_si_sdr_db: float | None
    si_sdr_improvement_db: float | None
    normalized_speech_distortion: float | None
    gain_ratio: float | None
    xcorr_lag_samples: int | None
    xcorr_lag_ms: float | None
    xcorr_peak: float | None
    processing_ms: float | None
    inference_ms: float | None
    resampling_ms: float | None
    algorithmic_delay_ms: float | None
    real_time_factor: float | None
    peak_memory_mb: float | None
    clipped_samples: int
    overflow_samples: int
    duration_consistent: bool
    reason: str | None = None


def _rms(vec: Sequence[float]) -> float:
    return math.sqrt(math.fsum(x * x for x in vec) / len(vec)) if vec else 0.0


def _aligned_slices(ref: Sequence[float], est: Sequence[float], lag: int) -> tuple[Sequence[float], Sequence[float]]:
    n = min(len(ref), len(est))
    if lag >= 0:
        return ref[: n - lag], est[lag:n]
    shift = -lag
    return ref[shift:n], est[: n - shift]


def estimate_xcorr_lag(
    reference: Sequence[float],
    estimate: Sequence[float],
    sample_rate: int,
    *,
    max_lag_ms: float = 50.0,
) -> AlignmentResult:
    """Find integer lag in [-max_lag, +max_lag] maximizing normalized correlation.

    Positive lag_samples means `estimate` is delayed relative to `reference`,
    so `estimate[t + lag]` aligns with `reference[t]`.
    """
    n = min(len(reference), len(estimate))
    if n == 0:
        raise ValueError("Cannot align empty waveforms")
    ref = list(reference[:n])
    est = list(estimate[:n])
    max_lag = min(n // 2, max(0, int(round((max_lag_ms / 1000.0) * sample_rate))))

    try:
        import numpy as np

        r_arr = np.asarray(ref, dtype=np.float64)
        e_arr = np.asarray(est, dtype=np.float64)
        lags = np.arange(-max_lag, max_lag + 1)
        fft_len = 1 << (2 * n - 1).bit_length()
        cc_full = np.fft.irfft(np.fft.rfft(e_arr, fft_len) * np.conj(np.fft.rfft(r_arr, fft_len)), fft_len)
        raw_dot = cc_full[lags % fft_len]
        pr = np.concatenate(([0.0], np.cumsum(r_arr)))
        pr2 = np.concatenate(([0.0], np.cumsum(r_arr * r_arr)))
        pe = np.concatenate(([0.0], np.cumsum(e_arr)))
        pe2 = np.concatenate(([0.0], np.cumsum(e_arr * e_arr)))
        r_start = np.maximum(0, -lags)
        r_end = np.minimum(n, n - lags)
        e_start = np.maximum(0, lags)
        e_end = np.minimum(n, n + lags)
        cnt = (r_end - r_start).astype(np.float64)
        sum_r = pr[r_end] - pr[r_start]
        sum_r2 = pr2[r_end] - pr2[r_start]
        sum_e = pe[e_end] - pe[e_start]
        sum_e2 = pe2[e_end] - pe2[e_start]
        num = raw_dot - (sum_r * sum_e) / cnt
        var_r = np.maximum(0.0, sum_r2 - (sum_r * sum_r) / cnt)
        var_e = np.maximum(0.0, sum_e2 - (sum_e * sum_e) / cnt)
        denom = np.sqrt(var_r * var_e)
        corr = np.where(denom > EPS, num / denom, 0.0)
        idx = int(np.argmax(corr))
        best_lag = int(lags[idx])
        best_corr = float(corr[idx])
    except ImportError:
        best_lag = 0
        best_corr = -float("inf")
        for lag in range(-max_lag, max_lag + 1):
            r_seg, e_seg = _aligned_slices(ref, est, lag)
            if not r_seg:
                continue
            m_r = math.fsum(r_seg) / len(r_seg)
            m_e = math.fsum(e_seg) / len(e_seg)
            r0 = [x - m_r for x in r_seg]
            e0 = [x - m_e for x in e_seg]
            norm_r = math.sqrt(math.fsum(x * x for x in r0))
            norm_e = math.sqrt(math.fsum(x * x for x in e0))
            denom = norm_r * norm_e
            corr = (math.fsum(a * b for a, b in zip(r0, e0)) / denom) if denom > EPS else 0.0
            if corr > best_corr:
                best_corr = corr
                best_lag = lag

    r_al, e_al = _aligned_slices(ref, est, best_lag)
    return AlignmentResult(
        lag_samples=best_lag,
        lag_ms=best_lag * 1000.0 / sample_rate,
        peak_correlation=best_corr if math.isfinite(best_corr) else 0.0,
        aligned_ref=tuple(float(x) for x in r_al),
        aligned_est=tuple(float(x) for x in e_al),
    )


def compute_snr_db(reference: Sequence[float], estimate: Sequence[float]) -> float | None:
    """Compute classical SNR in dB; returns None if reference has zero energy or error is zero."""
    n = min(len(reference), len(estimate))
    if n == 0:
        return None
    try:
        import numpy as np

        r = np.asarray(reference[:n], dtype=np.float64)
        e = np.asarray(estimate[:n], dtype=np.float64)
        sig_power = float(np.dot(r, r))
        diff = e - r
        err_power = float(np.dot(diff, diff))
    except ImportError:
        sig_power = math.fsum(reference[i] * reference[i] for i in range(n))
        err_power = math.fsum((estimate[i] - reference[i]) ** 2 for i in range(n))
    if sig_power <= EPS:
        return None
    if err_power <= EPS:
        return 100.0  # Exact match upper bound for clean identity passthrough
    return 10.0 * math.log10(sig_power / err_power)


def compute_si_sdr_and_distortion(
    reference: Sequence[float],
    estimate: Sequence[float],
) -> tuple[float | None, float | None, float | None]:
    """Return (si_sdr_db, normalized_speech_distortion, gain_ratio) on aligned signals."""
    n = min(len(reference), len(estimate))
    if n == 0:
        return None, None, None
    try:
        import numpy as np

        r = np.asarray(reference[:n], dtype=np.float64)
        e = np.asarray(estimate[:n], dtype=np.float64)
        s = r - np.mean(r)
        y = e - np.mean(e)
        s_energy = float(np.dot(s, s))
        y_energy = float(np.dot(y, y))
        if s_energy <= EPS or y_energy <= EPS:
            return None, None, None
        alpha = float(np.dot(y, s)) / s_energy
        if abs(alpha) <= EPS:
            return None, None, math.sqrt(y_energy / s_energy)
        e_target = alpha * s
        e_res = y - e_target
        target_energy = float(np.dot(e_target, e_target))
        res_energy = float(np.dot(e_res, e_res))
    except ImportError:
        r_mean = math.fsum(reference[:n]) / n
        e_mean = math.fsum(estimate[:n]) / n
        s = [reference[i] - r_mean for i in range(n)]
        y = [estimate[i] - e_mean for i in range(n)]
        s_energy = math.fsum(x * x for x in s)
        y_energy = math.fsum(x * x for x in y)
        if s_energy <= EPS or y_energy <= EPS:
            return None, None, None
        alpha = math.fsum(a * b for a, b in zip(y, s)) / s_energy
        if abs(alpha) <= EPS:
            return None, None, math.sqrt(y_energy / s_energy)
        e_target = [alpha * x for x in s]
        e_res = [yi - ti for yi, ti in zip(y, e_target)]
        target_energy = math.fsum(x * x for x in e_target)
        res_energy = math.fsum(x * x for x in e_res)
    if res_energy <= EPS:
        si_sdr = 100.0
        norm_dist = 0.0
    else:
        si_sdr = 10.0 * math.log10(target_energy / res_energy)
        norm_dist = math.sqrt(res_energy / target_energy)
    gain_ratio = math.sqrt(y_energy / s_energy)
    return si_sdr, norm_dist, gain_ratio


def evaluate_enhancement_pair(
    clean_reference: Sequence[float],
    noisy_input: Sequence[float],
    enhanced_result: EnhancementResult,
    *,
    max_lag_ms: float = 50.0,
) -> PairedSignalMetrics:
    """Evaluate enhanced output against clean reference and noisy input with lag alignment."""
    sr = enhanced_result.sample_rate
    duration_s = len(noisy_input) / sr if sr > 0 else 0.0
    input_snr = compute_snr_db(clean_reference, noisy_input)
    input_si_sdr, _, _ = compute_si_sdr_and_distortion(clean_reference, noisy_input)

    if enhanced_result.status != "ok" or enhanced_result.samples is None:
        return PairedSignalMetrics(
            adapter_name=enhanced_result.adapter_name,
            status=enhanced_result.status,
            sample_rate=sr,
            audio_duration_s=duration_s,
            input_snr_db=input_snr,
            output_unaligned_snr_db=None,
            output_aligned_snr_db=None,
            snr_improvement_db=None,
            input_si_sdr_db=input_si_sdr,
            output_si_sdr_db=None,
            si_sdr_improvement_db=None,
            normalized_speech_distortion=None,
            gain_ratio=None,
            xcorr_lag_samples=None,
            xcorr_lag_ms=None,
            xcorr_peak=None,
            processing_ms=enhanced_result.processing_ms,
            inference_ms=enhanced_result.inference_ms,
            resampling_ms=enhanced_result.resampling_ms,
            algorithmic_delay_ms=enhanced_result.algorithmic_delay_ms,
            real_time_factor=None,
            peak_memory_mb=enhanced_result.peak_memory_mb,
            clipped_samples=enhanced_result.clipped_samples,
            overflow_samples=enhanced_result.overflow_samples,
            duration_consistent=enhanced_result.duration_consistent,
            reason=enhanced_result.reason,
        )

    est = enhanced_result.samples
    unaligned_snr = compute_snr_db(clean_reference, est)
    align = estimate_xcorr_lag(clean_reference, est, sr, max_lag_ms=max_lag_ms)
    aligned_snr = compute_snr_db(align.aligned_ref, align.aligned_est)
    snr_imp = (
        aligned_snr - input_snr
        if (aligned_snr is not None and input_snr is not None)
        else None
    )
    out_si_sdr, norm_dist, gain_ratio = compute_si_sdr_and_distortion(
        align.aligned_ref, align.aligned_est
    )
    si_sdr_imp = (
        out_si_sdr - input_si_sdr
        if (out_si_sdr is not None and input_si_sdr is not None)
        else None
    )
    rtf = (
        (enhanced_result.processing_ms / 1000.0) / duration_s
        if (enhanced_result.processing_ms is not None and duration_s > 0.0)
        else None
    )

    return PairedSignalMetrics(
        adapter_name=enhanced_result.adapter_name,
        status="ok",
        sample_rate=sr,
        audio_duration_s=duration_s,
        input_snr_db=input_snr,
        output_unaligned_snr_db=unaligned_snr,
        output_aligned_snr_db=aligned_snr,
        snr_improvement_db=snr_imp,
        input_si_sdr_db=input_si_sdr,
        output_si_sdr_db=out_si_sdr,
        si_sdr_improvement_db=si_sdr_imp,
        normalized_speech_distortion=norm_dist,
        gain_ratio=gain_ratio,
        xcorr_lag_samples=align.lag_samples,
        xcorr_lag_ms=align.lag_ms,
        xcorr_peak=align.peak_correlation,
        processing_ms=enhanced_result.processing_ms,
        inference_ms=enhanced_result.inference_ms,
        resampling_ms=enhanced_result.resampling_ms,
        algorithmic_delay_ms=enhanced_result.algorithmic_delay_ms,
        real_time_factor=rtf,
        peak_memory_mb=enhanced_result.peak_memory_mb,
        clipped_samples=enhanced_result.clipped_samples,
        overflow_samples=enhanced_result.overflow_samples,
        duration_consistent=enhanced_result.duration_consistent,
    )
