"""Deterministic classroom noise synthesis and exact-SNR mixing utilities.

Pure-Python stdlib implementation so deterministic noise-mixing tests require
no optional libraries.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Sequence

NOISE_TYPES = ("fan", "keyboard", "impulse_clapping", "background", "competing_speech")
DEFAULT_SNRS_DB = (0.0, 5.0, 10.0, 20.0)


@dataclass(frozen=True)
class MixedSignalPair:
    """Aligned clean reference, scaled noise, and mixed waveform at verified SNR."""

    clean: tuple[float, ...]
    noise: tuple[float, ...]
    mixed: tuple[float, ...]
    noise_type: str
    target_snr_db: float
    measured_snr_db: float
    scale_factor: float


def generate_noise_waveform(
    noise_type: str,
    num_samples: int,
    sample_rate: int = 16_000,
    *,
    seed: int = 42,
    competing_speech: Sequence[float] | None = None,
) -> list[float]:
    """Generate deterministic classroom noise of exact length `num_samples`."""
    if num_samples <= 0:
        raise ValueError("num_samples must be positive")
    if noise_type not in NOISE_TYPES:
        raise ValueError(f"Unsupported noise_type: {noise_type!r}")
    rng = random.Random(seed)

    if noise_type == "fan":
        # Low-frequency motor harmonics + smoothed airflow pink/brown rumble.
        out: list[float] = []
        lp = 0.0
        for n in range(num_samples):
            t = n / sample_rate
            hum = (
                0.45 * math.sin(2.0 * math.pi * 60.0 * t)
                + 0.30 * math.sin(2.0 * math.pi * 120.0 * t + 0.4)
                + 0.15 * math.sin(2.0 * math.pi * 180.0 * t + 1.1)
            )
            lp = 0.94 * lp + 0.06 * rng.gauss(0.0, 1.0)
            out.append(0.35 * hum + 0.65 * lp)
        return out

    if noise_type == "keyboard":
        # Bursty mechanical keystroke clicks (4-7 clicks/s) on quiet room floor.
        out = [0.02 * rng.gauss(0.0, 1.0) for _ in range(num_samples)]
        pos = int(0.08 * sample_rate)
        while pos < num_samples:
            decay_len = min(int(0.025 * sample_rate), num_samples - pos)
            f1 = rng.uniform(1800.0, 4200.0)
            amp = rng.uniform(0.6, 1.0)
            for k in range(decay_len):
                env = math.exp(-k / (0.004 * sample_rate))
                out[pos + k] += amp * env * math.sin(2.0 * math.pi * f1 * k / sample_rate)
            pos += int(rng.uniform(0.11, 0.28) * sample_rate)
        return out

    if noise_type == "impulse_clapping":
        # Sparse sharp hand-clap / desk-knock bursts with short reverberant tail.
        out = [0.01 * rng.gauss(0.0, 1.0) for _ in range(num_samples)]
        step = max(1, int(0.55 * sample_rate))
        pos = int(0.20 * sample_rate)
        while pos < num_samples:
            burst_len = min(int(0.09 * sample_rate), num_samples - pos)
            for k in range(burst_len):
                env = math.exp(-k / (0.014 * sample_rate))
                out[pos + k] += env * rng.gauss(0.0, 1.0)
            pos += step
        return out

    if noise_type == "background":
        # Amplitude-modulated speech-bandpass room babble proxy.
        out = []
        bp_prev = 0.0
        lp = 0.0
        for n in range(num_samples):
            t = n / sample_rate
            raw = rng.gauss(0.0, 1.0)
            lp = 0.72 * lp + 0.28 * raw
            hp = lp - bp_prev
            bp_prev = 0.85 * lp
            mod = 0.55 + 0.45 * math.sin(2.0 * math.pi * 2.8 * t + 0.5)
            out.append(mod * hp)
        return out

    # competing_speech
    if competing_speech is None or not competing_speech:
        raise ValueError("competing_speech waveform required for noise_type='competing_speech'")
    comp = list(competing_speech)
    return [comp[i % len(comp)] for i in range(num_samples)]


def mix_at_snr(
    clean_samples: Sequence[float],
    noise_samples: Sequence[float],
    snr_db: float,
    *,
    noise_type: str = "background",
    peak_ceiling: float = 0.95,
) -> MixedSignalPair:
    """Mix clean speech and noise at exact target SNR without clipping either reference."""
    if len(clean_samples) == 0 or len(noise_samples) < len(clean_samples):
        raise ValueError("clean_samples must be non-empty and noise_samples at least as long")
    if not math.isfinite(snr_db):
        raise ValueError("snr_db must be finite")

    n = len(clean_samples)
    c_mean = math.fsum(clean_samples) / n
    c = [float(x) - c_mean for x in clean_samples]
    n_slice = [float(noise_samples[i]) for i in range(n)]
    n_mean = math.fsum(n_slice) / n
    n_zero = [x - n_mean for x in n_slice]

    c_energy = math.fsum(x * x for x in c)
    n_energy = math.fsum(x * x for x in n_zero)
    if c_energy <= 1e-12 or n_energy <= 1e-12:
        raise ValueError("Clean or noise signal has zero energy")

    gain = math.sqrt(c_energy / (n_energy * (10.0 ** (snr_db / 10.0))))
    scaled_noise = [x * gain for x in n_zero]
    mixed = [c[i] + scaled_noise[i] for i in range(n)]

    peak = max(max(abs(x) for x in mixed), max(abs(x) for x in c))
    scale_factor = 1.0
    if peak > peak_ceiling and peak > 0.0:
        scale_factor = peak_ceiling / peak
        c = [x * scale_factor for x in c]
        scaled_noise = [x * scale_factor for x in scaled_noise]
        mixed = [x * scale_factor for x in mixed]

    c_fin = math.fsum(x * x for x in c)
    n_fin = math.fsum(x * x for x in scaled_noise)
    measured_snr = 10.0 * math.log10(c_fin / n_fin)

    return MixedSignalPair(
        clean=tuple(c),
        noise=tuple(scaled_noise),
        mixed=tuple(mixed),
        noise_type=noise_type,
        target_snr_db=float(snr_db),
        measured_snr_db=measured_snr,
        scale_factor=scale_factor,
    )
