"""Reproducible offline paired denoising & ECAPA impact benchmark runner (Phase 2).

Uses public Apache-2.0 SpeechBrain ASR samples cached outside the repository:
- Enrollment: spk1_snt1.wav, spk1_snt2.wav (disjoint from evaluation clips)
- Denoise / Same-speaker eval: spk1_snt3.wav, spk1_snt4.wav, spk1_snt5.wav
- Competing / Other-speaker eval: spk2_snt1.wav, spk2_snt2.wav, spk2_snt3.wav
- Short utterance eval (0.7s): spk1_snt6.wav[:11200]
- Overlap eval: spk1_snt6.wav + spk2_snt4.wav at 0 dB
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import urllib.request
import wave

EXPERIMENT_ROOT = Path(__file__).resolve().parent
if str(EXPERIMENT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXPERIMENT_ROOT))

from enhancement import (  # noqa: E402
    DEFAULT_SNRS_DB,
    NOISE_TYPES,
    DeepFilterNetAdapter,
    MetricGANPlusAdapter,
    PassthroughBaselineAdapter,
    RNNoiseAdapter,
    evaluate_speaker_verification_impact,
    run_paired_denoise_benchmark,
)
from speaker import ECAPAEmbeddingExtractor, ExtractorConfig, resolve_cache_dir  # noqa: E402

PUBLIC_SAMPLE_BASE = "https://raw.githubusercontent.com/speechbrain/speechbrain/develop/tests/samples/ASR"
SAMPLE_FILES = (
    "spk1_snt1.wav",
    "spk1_snt2.wav",
    "spk1_snt3.wav",
    "spk1_snt4.wav",
    "spk1_snt5.wav",
    "spk1_snt6.wav",
    "spk2_snt1.wav",
    "spk2_snt2.wav",
    "spk2_snt3.wav",
    "spk2_snt4.wav",
)


def _read_wav(path: Path) -> tuple[list[float], int]:
    try:
        import soundfile as sf

        data, sr = sf.read(str(path), dtype="float32", always_2d=False)
        return data.tolist(), int(sr)
    except ImportError:
        with wave.open(str(path), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            width = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
        if width != 2:
            raise RuntimeError(f"Unsupported sample width {width} without soundfile")
        import array

        pcm = array.array("h")
        pcm.frombytes(frames)
        if sys.byteorder != "little":
            pcm.byteswap()
        floats = [v / 32768.0 for v in pcm]
        if channels == 1:
            return floats, sr
        return [sum(floats[i : i + channels]) / channels for i in range(0, len(floats), channels)], sr


def _ensure_samples(sample_dir: Path, *, allow_download: bool) -> dict[str, tuple[list[float], int]]:
    resolved = resolve_cache_dir(sample_dir)
    resolved.mkdir(parents=True, exist_ok=True)
    loaded: dict[str, tuple[list[float], int]] = {}
    for name in SAMPLE_FILES:
        dest = resolved / name
        if not dest.exists():
            if not allow_download:
                raise FileNotFoundError(f"Missing public sample {dest} and downloads disabled")
            urllib.request.urlretrieve(f"{PUBLIC_SAMPLE_BASE}/{name}", dest)
        loaded[name] = _read_wav(dest)
    return loaded


def run_benchmark(
    *,
    device: str = "auto",
    include_metricgan: bool = True,
    include_metricgan_cpu: bool = False,
    cache_dir: Path | None = None,
    sample_dir: Path | None = None,
    local_files_only: bool = False,
    allow_download: bool = True,
) -> dict:
    resolved_cache = resolve_cache_dir(cache_dir)
    resolved_samples = resolve_cache_dir(sample_dir or (resolved_cache.parent / "public_samples"))
    clips = _ensure_samples(resolved_samples, allow_download=allow_download)

    enroll_segments = [clips["spk1_snt1.wav"][0], clips["spk1_snt2.wav"][0]]
    same_eval = [(name, clips[name][0]) for name in ("spk1_snt3.wav", "spk1_snt4.wav", "spk1_snt5.wav")]
    other_eval = [(name, clips[name][0]) for name in ("spk2_snt1.wav", "spk2_snt2.wav", "spk2_snt3.wav")]
    short_utt = clips["spk1_snt6.wav"][0][:11_200]  # 0.70 s at 16 kHz
    overlap_pair = (clips["spk1_snt6.wav"][0], clips["spk2_snt4.wav"][0])
    competing_ref = clips["spk2_snt1.wav"][0]

    adapters = [
        PassthroughBaselineAdapter(),
        RNNoiseAdapter(device="cpu"),
        DeepFilterNetAdapter(),
    ]
    if include_metricgan:
        adapters.append(
            MetricGANPlusAdapter(
                device=device,
                cache_dir=str(resolved_cache),
                local_files_only=local_files_only,
            )
        )
    if include_metricgan_cpu:
        mg_cpu = MetricGANPlusAdapter(
            device="cpu",
            cache_dir=str(resolved_cache),
            local_files_only=local_files_only,
        )
        # Distinguish label if both CUDA and CPU MetricGAN+ runs are requested together.
        mg_cpu.name = "metricgan_plus_cpu"  # type: ignore[misc]
        adapters.append(mg_cpu)

    paired = run_paired_denoise_benchmark(
        adapters,
        clean_utterances=same_eval,
        competing_speech=competing_ref,
        sample_rate=16_000,
        noise_types=NOISE_TYPES,
        snrs_db=DEFAULT_SNRS_DB,
        seed=42,
    )

    extractor = ECAPAEmbeddingExtractor(
        ExtractorConfig(
            device=device,
            cache_dir=resolved_cache,
            local_files_only=local_files_only,
        )
    )
    ecapa_impact = evaluate_speaker_verification_impact(
        extractor,
        adapters,
        enroll_segments=enroll_segments,
        same_speaker_eval=same_eval,
        other_speaker_eval=other_eval,
        short_utterance=short_utt,
        overlap_pair=overlap_pair,
        sample_rate=16_000,
        seed=42,
    )

    return {
        "kind": "offline_enhancement_benchmark",
        "device_requested": device,
        "noise_types": list(NOISE_TYPES),
        "snrs_db": list(DEFAULT_SNRS_DB),
        "adapter_status": {
            a.name: {
                "ready": a.is_ready,
                "status": a.status,
                "native_sample_rate": a.native_sample_rate,
                "license": a.model_license,
                "revision": a.model_revision,
                "unavailable_reason": a.unavailable_reason,
            }
            for a in adapters
        },
        "paired_summary": paired["summary"],
        "ecapa_impact": ecapa_impact,
        "ecapa_runtime": extractor.runtime_summary(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--skip-metricgan", action="store_true")
    parser.add_argument("--compare-metricgan-cpu", action="store_true")
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--sample-dir", type=Path, default=None)
    parser.add_argument("--local-files-only", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    report = run_benchmark(
        device=args.device,
        include_metricgan=not args.skip_metricgan,
        include_metricgan_cpu=args.compare_metricgan_cpu,
        cache_dir=args.cache_dir,
        sample_dir=args.sample_dir,
        local_files_only=args.local_files_only,
        allow_download=not args.skip_download,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
