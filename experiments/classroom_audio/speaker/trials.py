"""Redacted trial exporter compatible with CONTRACTS.md and fixtures/trials.json.

Preserves the exact 22-field trial schema expected by Member 5:
- Never fabricates physical onset, acoustic cutoff, VAD acceptance, playback
  timing, or stale rendered samples (leaves unavailable fields as null).
- Keeps rejected_packets strictly distinct from stale_rendered_samples.
- Strips and blocks raw audio, speaker embeddings, participant names, and
  identity-linked similarity scores.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
from typing import Any, Iterable

from .verification import VerificationResult

TRIAL_SCHEMA_VERSION = 1
DEFAULT_BASE_SHA = "65a3f4e89506eeee3b68f90d2a1bf99d25beac64"
TRIAL_FIELDS: tuple[str, ...] = (
    "v",
    "sha",
    "run_id",
    "trial_id",
    "condition",
    "lang",
    "snr_db",
    "truth",
    "accepted",
    "source",
    "detector",
    "sample_rate",
    "candidate_frame",
    "accepted_frame",
    "first_silent_frame",
    "stale_rendered_samples",
    "rejected_packets",
    "calibrated",
    "physical_onset_ms",
    "accepted_vad_ms",
    "tutor_silence_ms",
    "invalid_reason",
)

ALLOWED_TRUTH = frozenset({"target", "other", "silence", "overlap", "unknown"})
ALLOWED_SOURCES = frozenset({"synthetic", "replay", "physical"})
FORBIDDEN_PRIVATE_KEYS = frozenset(
    {
        "embedding",
        "embeddings",
        "vector",
        "vectors",
        "template",
        "voice_profile",
        "audio",
        "raw_audio",
        "pcm",
        "wav",
        "samples",
        "name",
        "speaker_name",
        "participant_name",
        "user_name",
        "identity",
        "similarity",
        "score",
        "scores",
    }
)
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _check_non_negative_int_or_none(value: Any, label: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a non-negative integer or None, got {value!r}")
    return value


def _check_finite_float_or_none(value: Any, label: str, *, allow_negative: bool = False) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number or None, got {value!r}")
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f"{label} must be finite, got {value!r}")
    if not allow_negative and val < 0.0:
        raise ValueError(f"{label} must be non-negative, got {value!r}")
    return val


def build_redacted_trial_row(
    *,
    sha: str = DEFAULT_BASE_SHA,
    run_id: str,
    trial_id: str,
    condition: str,
    truth: str,
    accepted: bool | None,
    source: str,
    detector: str,
    sample_rate: int | None,
    calibrated: bool,
    lang: str | None = None,
    snr_db: float | int | None = None,
    candidate_frame: int | None = None,
    accepted_frame: int | None = None,
    first_silent_frame: int | None = None,
    stale_rendered_samples: int | None = None,
    rejected_packets: int | None = None,
    physical_onset_ms: float | None = None,
    accepted_vad_ms: float | None = None,
    tutor_silence_ms: float | None = None,
    invalid_reason: str | None = None,
    extra_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate and construct one redacted Member-5-compatible trial record."""
    if extra_context:
        leaked = FORBIDDEN_PRIVATE_KEYS & {k.lower() for k in extra_context.keys()}
        if leaked:
            raise ValueError(f"Refusing to export unredacted private fields: {sorted(leaked)}")
        unknown_keys = set(extra_context.keys()) - set(TRIAL_FIELDS)
        if unknown_keys:
            raise ValueError(f"Extra fields outside trials.json schema are prohibited: {sorted(unknown_keys)}")

    if not isinstance(sha, str) or not _SHA_RE.fullmatch(sha):
        raise ValueError(f"sha must be a 40-char lowercase hex commit hash, got {sha!r}")
    for label, text in (("run_id", run_id), ("trial_id", trial_id), ("condition", condition), ("detector", detector)):
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{label} must be a non-empty string")
    if truth not in ALLOWED_TRUTH:
        raise ValueError(f"truth must be one of {sorted(ALLOWED_TRUTH)}, got {truth!r}")
    if accepted is not None and type(accepted) is not bool:
        raise ValueError(f"accepted must be bool or None, got {accepted!r}")
    if source not in ALLOWED_SOURCES:
        raise ValueError(f"source must be one of {sorted(ALLOWED_SOURCES)}, got {source!r}")
    if type(calibrated) is not bool:
        raise ValueError("calibrated must be bool")
    if sample_rate is not None and (type(sample_rate) is not int or sample_rate <= 0):
        raise ValueError(f"sample_rate must be a positive int or None, got {sample_rate!r}")
    if lang is not None and (not isinstance(lang, str) or not lang.strip()):
        raise ValueError("lang must be a non-empty string or None")
    if invalid_reason is not None and (not isinstance(invalid_reason, str) or not invalid_reason.strip()):
        raise ValueError("invalid_reason must be a non-empty string or None")

    row = {
        "v": TRIAL_SCHEMA_VERSION,
        "sha": sha,
        "run_id": run_id.strip(),
        "trial_id": trial_id.strip(),
        "condition": condition.strip(),
        "lang": lang.strip() if lang is not None else None,
        "snr_db": _check_finite_float_or_none(snr_db, "snr_db", allow_negative=True),
        "truth": truth,
        "accepted": accepted,
        "source": source,
        "detector": detector.strip(),
        "sample_rate": sample_rate,
        "candidate_frame": _check_non_negative_int_or_none(candidate_frame, "candidate_frame"),
        "accepted_frame": _check_non_negative_int_or_none(accepted_frame, "accepted_frame"),
        "first_silent_frame": _check_non_negative_int_or_none(first_silent_frame, "first_silent_frame"),
        "stale_rendered_samples": _check_non_negative_int_or_none(
            stale_rendered_samples, "stale_rendered_samples"
        ),
        "rejected_packets": _check_non_negative_int_or_none(rejected_packets, "rejected_packets"),
        "calibrated": calibrated,
        "physical_onset_ms": _check_finite_float_or_none(physical_onset_ms, "physical_onset_ms"),
        "accepted_vad_ms": _check_finite_float_or_none(accepted_vad_ms, "accepted_vad_ms"),
        "tutor_silence_ms": _check_finite_float_or_none(tutor_silence_ms, "tutor_silence_ms"),
        "invalid_reason": invalid_reason.strip() if invalid_reason is not None else None,
    }
    assert tuple(row.keys()) == TRIAL_FIELDS
    return row


def trial_from_verification(
    result: VerificationResult,
    *,
    sha: str = DEFAULT_BASE_SHA,
    run_id: str,
    trial_id: str,
    condition: str,
    truth: str,
    source: str,
    detector: str = "ecapa-tdnn-shadow",
    sample_rate: int | None = 16_000,
    lang: str | None = None,
    snr_db: float | int | None = None,
    candidate_frame: int | None = None,
    accepted_frame: int | None = None,
    rejected_packets: int | None = None,
    invalid_reason: str | None = None,
) -> dict[str, Any]:
    """Convert a shadow VerificationResult into a redacted trial row without fabrication.

    Shadow speaker verification never cuts tutor playback or captures physical
    output timing, so playback cut frames, physical onset, accepted VAD,
    tutor silence, and stale rendered samples remain strictly null (None).
    """
    derived_invalid = invalid_reason
    if derived_invalid is None and result.decision in ("insufficient_speech", "model_unavailable"):
        derived_invalid = result.reason or result.decision

    return build_redacted_trial_row(
        sha=sha,
        run_id=run_id,
        trial_id=trial_id,
        condition=condition,
        lang=lang,
        snr_db=snr_db,
        truth=truth,
        accepted=result.accepted,
        source=source,
        detector=detector,
        sample_rate=sample_rate,
        candidate_frame=candidate_frame,
        accepted_frame=accepted_frame,
        first_silent_frame=None,
        stale_rendered_samples=None,
        rejected_packets=rejected_packets,
        calibrated=result.calibrated,
        physical_onset_ms=None,
        accepted_vad_ms=None,
        tutor_silence_ms=None,
        invalid_reason=derived_invalid,
    )


def validate_trials_batch(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate exact schema compliance and (sha, run_id, trial_id) uniqueness."""
    validated: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Trial row {idx} must be a dict")
        leaked = FORBIDDEN_PRIVATE_KEYS & {k.lower() for k in row.keys()}
        if leaked:
            raise ValueError(f"Trial row {idx} contains forbidden private fields: {sorted(leaked)}")
        if tuple(row.keys()) != TRIAL_FIELDS and set(row.keys()) != set(TRIAL_FIELDS):
            raise ValueError(
                f"Trial row {idx} keys do not match exact schema: {list(row.keys())}"
            )
        if row.get("v") != TRIAL_SCHEMA_VERSION:
            raise ValueError(f"Trial row {idx} has invalid schema version v={row.get('v')!r}")
        rebuilt = build_redacted_trial_row(
            sha=row["sha"],
            run_id=row["run_id"],
            trial_id=row["trial_id"],
            condition=row["condition"],
            lang=row["lang"],
            snr_db=row["snr_db"],
            truth=row["truth"],
            accepted=row["accepted"],
            source=row["source"],
            detector=row["detector"],
            sample_rate=row["sample_rate"],
            candidate_frame=row["candidate_frame"],
            accepted_frame=row["accepted_frame"],
            first_silent_frame=row["first_silent_frame"],
            stale_rendered_samples=row["stale_rendered_samples"],
            rejected_packets=row["rejected_packets"],
            calibrated=row["calibrated"],
            physical_onset_ms=row["physical_onset_ms"],
            accepted_vad_ms=row["accepted_vad_ms"],
            tutor_silence_ms=row["tutor_silence_ms"],
            invalid_reason=row["invalid_reason"],
        )
        key = (rebuilt["sha"], rebuilt["run_id"], rebuilt["trial_id"])
        if key in seen_keys:
            raise ValueError(f"Duplicate (sha, run_id, trial_id) key: {key}")
        seen_keys.add(key)
        validated.append(rebuilt)
    return validated


def export_trials_json(rows: Iterable[dict[str, Any]], output_path: str | Path | None = None) -> str:
    """Validate and serialize redacted trials to JSON (optionally writing to output_path)."""
    validated = validate_trials_batch(rows)
    payload = json.dumps(validated, indent=2, ensure_ascii=False) + "\n"
    if output_path is not None:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(payload, encoding="utf-8")
    return payload


def build_private_run_manifest_entry(
    *,
    run_id: str,
    tutor_playback_active: bool,
    recorded_duration_s: float | None = None,
    device_condition: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build a non-biometric run manifest entry (kept separate from trials.json)."""
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("run_id must be non-empty")
    if type(tutor_playback_active) is not bool:
        raise ValueError("tutor_playback_active must be bool")
    dur = _check_finite_float_or_none(recorded_duration_s, "recorded_duration_s")
    return {
        "run_id": run_id.strip(),
        "tutor_playback_active": tutor_playback_active,
        "recorded_duration_s": dur,
        "device_condition": device_condition.strip() if isinstance(device_condition, str) and device_condition.strip() else None,
        "notes": notes.strip() if isinstance(notes, str) and notes.strip() else None,
    }
