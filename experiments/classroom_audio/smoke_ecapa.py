"""Real-model ECAPA-TDNN smoke test using public non-private SpeechBrain samples.

Keeps all downloaded weights and public WAV samples outside the repository.
Reports real neural inference timing, verified embedding dimensions, and
redacted cosine similarity results separately from synthetic self-tests.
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

from speaker import (  # noqa: E402
    MODEL_LICENSE,
    MODEL_REVISION,
    MODEL_SOURCE,
    ECAPAEmbeddingExtractor,
    ExtractorConfig,
    ShadowSpeakerVerifier,
    TemporaryEnrollmentStore,
    TrialObservation,
    VerificationThresholds,
    resolve_cache_dir,
    summarize_verification_metrics,
    trial_from_verification,
)

# Public Apache-2.0 SpeechBrain sample audio referenced in spkrec-ecapa-voxceleb README.
PUBLIC_SAMPLE_URLS = {
    "spk1_snt1.wav": "https://raw.githubusercontent.com/speechbrain/speechbrain/develop/tests/samples/ASR/spk1_snt1.wav",
    "spk1_snt2.wav": "https://raw.githubusercontent.com/speechbrain/speechbrain/develop/tests/samples/ASR/spk1_snt2.wav",
    "spk2_snt1.wav": "https://raw.githubusercontent.com/speechbrain/speechbrain/develop/tests/samples/ASR/spk2_snt1.wav",
}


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
            raise RuntimeError(f"Unsupported WAV sample width {width} without soundfile")
        import array

        pcm = array.array("h")
        pcm.frombytes(frames)
        if sys.byteorder != "little":
            pcm.byteswap()
        floats = [v / 32768.0 for v in pcm]
        if channels == 1:
            return floats, sr
        mono = [
            sum(floats[i : i + channels]) / channels
            for i in range(0, len(floats), channels)
        ]
        return mono, sr


def _ensure_public_samples(sample_dir: Path, *, allow_download: bool) -> dict[str, Path]:
    resolved = resolve_cache_dir(sample_dir)
    resolved.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for name, url in PUBLIC_SAMPLE_URLS.items():
        dest = resolved / name
        if not dest.exists():
            if not allow_download:
                raise FileNotFoundError(f"Public sample {dest} missing and downloads disabled")
            urllib.request.urlretrieve(url, dest)
        paths[name] = dest
    return paths


def run_smoke(
    *,
    device: str = "auto",
    cache_dir: Path | None = None,
    sample_dir: Path | None = None,
    local_files_only: bool = False,
    allow_download: bool = True,
) -> dict:
    resolved_cache = resolve_cache_dir(cache_dir)
    resolved_samples = resolve_cache_dir(
        sample_dir or (resolved_cache.parent / "public_samples")
    )

    cfg = ExtractorConfig(
        source=MODEL_SOURCE,
        revision=MODEL_REVISION,
        device=device,
        cache_dir=resolved_cache,
        local_files_only=local_files_only,
    )
    extractor = ECAPAEmbeddingExtractor(cfg)
    ready = extractor.ensure_loaded()
    if not ready:
        return {
            "kind": "real_model_smoke",
            "status": extractor.status,
            "ready": False,
            "unavailable_reason": extractor.unavailable_reason,
            "model_source": MODEL_SOURCE,
            "model_revision": MODEL_REVISION,
            "model_license": MODEL_LICENSE,
        }

    samples_map = _ensure_public_samples(resolved_samples, allow_download=allow_download)
    s1_a, sr1a = _read_wav(samples_map["spk1_snt1.wav"])
    s1_b, sr1b = _read_wav(samples_map["spk1_snt2.wav"])
    s2_a, sr2a = _read_wav(samples_map["spk2_snt1.wav"])

    store = TemporaryEnrollmentStore()
    session_id = "smoke-public-adult"
    store.start_enrollment(
        session_id,
        consent_granted=True,
        adult_confirmed=True,
        min_segments=1,
        min_consistency=0.30,
    )
    seg_res = store.add_segment(session_id, samples=s1_a, sample_rate=sr1a, extractor=extractor)
    comp_res = store.complete_enrollment(session_id)

    verifier = ShadowSpeakerVerifier(
        thresholds=VerificationThresholds(
            accept_threshold=0.45,
            reject_threshold=0.25,
            calibrated=False,
            calibration_source="uncalibrated_smoke_placeholder",
        ),
        extractor=extractor,
        enrollment_store=store,
    )
    same_res = verifier.verify_audio(s1_b, sr1b, session_id=session_id)
    diff_res = verifier.verify_audio(s2_a, sr2a, session_id=session_id)
    # Conservative overlap check using real neural embeddings (mixed-speech flag).
    ov_ext = extractor.extract_embedding(s1_b, sr1b)
    ov_res = verifier.verify_embedding(
        ov_ext.embedding,
        store.get_template(session_id),
        speech_duration_s=ov_ext.audio_validation.active_speech_s if ov_ext.audio_validation else None,
        overlap_detected=True,
        inference_ms=ov_ext.inference_ms,
    )

    obs = [
        TrialObservation(
            truth="target",
            decision=same_res.decision,
            similarity=same_res.similarity,
            decision_latency_ms=same_res.decision_latency_ms,
            inference_ms=same_res.inference_ms,
            lang="en-IN",
            condition="public_same_speaker",
        ),
        TrialObservation(
            truth="other",
            decision=diff_res.decision,
            similarity=diff_res.similarity,
            decision_latency_ms=diff_res.decision_latency_ms,
            inference_ms=diff_res.inference_ms,
            lang="en-IN",
            condition="public_other_speaker",
        ),
        TrialObservation(
            truth="overlap",
            decision=ov_res.decision,
            similarity=ov_res.similarity,
            decision_latency_ms=ov_res.decision_latency_ms,
            inference_ms=ov_res.inference_ms,
            lang="en-IN",
            condition="public_overlap_flagged",
        ),
    ]
    metrics = summarize_verification_metrics(
        obs,
        enrollment_latencies_ms=[comp_res.enrollment_latency_ms] if comp_res.enrollment_latency_ms is not None else (),
        cold_start_ms=extractor.cold_start_ms,
        is_real_data=True,
        min_eer_per_class=10,
    )
    dev_tag = (extractor.device or "unknown").replace(":", "-")
    trials = [
        trial_from_verification(
            same_res,
            run_id=f"ecapa-smoke-{dev_tag}",
            trial_id="pub-same-1",
            condition="public_same_speaker",
            truth="target",
            source="replay",
            lang="en-IN",
            sample_rate=16_000,
        ),
        trial_from_verification(
            diff_res,
            run_id=f"ecapa-smoke-{dev_tag}",
            trial_id="pub-other-1",
            condition="public_other_speaker",
            truth="other",
            source="replay",
            lang="en-IN",
            sample_rate=16_000,
        ),
    ]
    stop_cleanup = store.on_stop()

    return {
        "kind": "real_model_smoke",
        "status": "ok",
        "ready": True,
        "runtime": extractor.runtime_summary(),
        "enrollment": {
            "segment_accepted": seg_res.accepted,
            "completed": comp_res.completed,
            "embedding_dim": comp_res.embedding_dim,
            "enrollment_latency_ms": comp_res.enrollment_latency_ms,
        },
        "comparisons": {
            "same_speaker": {
                "decision": same_res.decision,
                "accepted": same_res.accepted,
                "similarity": same_res.similarity,
                "inference_ms": same_res.inference_ms,
                "decision_latency_ms": same_res.decision_latency_ms,
                "calibrated": same_res.calibrated,
            },
            "other_speaker": {
                "decision": diff_res.decision,
                "accepted": diff_res.accepted,
                "similarity": diff_res.similarity,
                "inference_ms": diff_res.inference_ms,
                "decision_latency_ms": diff_res.decision_latency_ms,
                "calibrated": diff_res.calibrated,
            },
            "overlap_flagged": {
                "decision": ov_res.decision,
                "accepted": ov_res.accepted,
                "similarity": ov_res.similarity,
            },
        },
        "metrics": metrics,
        "redacted_trials": trials,
        "cleanup": stop_cleanup,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--sample-dir", type=Path, default=None)
    parser.add_argument("--local-files-only", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    report = run_smoke(
        device=args.device,
        cache_dir=args.cache_dir,
        sample_dir=args.sample_dir,
        local_files_only=args.local_files_only,
        allow_download=not args.skip_download,
    )
    print(json.dumps(report, indent=2))
    return 0 if report.get("ready") else 1


if __name__ == "__main__":
    raise SystemExit(main())
