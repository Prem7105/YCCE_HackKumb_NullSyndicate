"""Calibration and leakage-free split validation utilities.

Enforces strict separation between:
1. Calibration speakers and held-out evaluation speakers.
2. Each speaker's enrollment segments and test segments.
3. Uncalibrated placeholder thresholds vs calibrated thresholds.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Sequence

from ._math import linear_percentile
from .verification import VerificationThresholds


class DataLeakageError(ValueError):
    """Raised when speaker or segment overlap violates split isolation."""


@dataclass(frozen=True)
class SplitSegmentRecord:
    """Metadata descriptor for split hygiene verification (contains no raw audio/vectors)."""

    speaker_id: str
    segment_id: str
    split: str  # "calibration" | "evaluation"
    role: str   # "enrollment" | "test"

    def __post_init__(self) -> None:
        if not self.speaker_id or not self.segment_id:
            raise ValueError("speaker_id and segment_id must be non-empty")
        if self.split not in ("calibration", "evaluation"):
            raise ValueError(f"split must be 'calibration' or 'evaluation', got {self.split!r}")
        if self.role not in ("enrollment", "test"):
            raise ValueError(f"role must be 'enrollment' or 'test', got {self.role!r}")


@dataclass(frozen=True)
class SplitValidationReport:
    """Summary of split isolation checks."""

    valid: bool
    calibration_speakers: tuple[str, ...]
    evaluation_speakers: tuple[str, ...]
    calibration_enrollment_segments: int
    calibration_test_segments: int
    evaluation_enrollment_segments: int
    evaluation_test_segments: int


@dataclass(frozen=True)
class CalibrationResult:
    """Threshold calibration outcome with explicit calibration validity status."""

    calibrated: bool
    status: str
    thresholds: VerificationThresholds
    calibration_speakers: int
    genuine_count: int
    impostor_count: int
    calibration_far: float | None
    calibration_frr: float | None
    calibration_abstention_rate: float | None
    reason: str | None = None


def validate_speaker_splits(records: Iterable[SplitSegmentRecord]) -> SplitValidationReport:
    """Verify calibration vs evaluation speaker disjointness and enrollment/test separation."""
    cal_speakers: set[str] = set()
    eval_speakers: set[str] = set()
    seen_segments: dict[str, tuple[str, str, str]] = {}

    cal_enroll_by_spk: dict[str, int] = {}
    cal_test_by_spk: dict[str, int] = {}
    eval_enroll_by_spk: dict[str, int] = {}
    eval_test_by_spk: dict[str, int] = {}

    for rec in records:
        prev = seen_segments.get(rec.segment_id)
        if prev is not None:
            raise DataLeakageError(
                f"Segment {rec.segment_id!r} reused across {prev} and "
                f"({rec.speaker_id}, {rec.split}, {rec.role})"
            )
        seen_segments[rec.segment_id] = (rec.speaker_id, rec.split, rec.role)

        if rec.split == "calibration":
            cal_speakers.add(rec.speaker_id)
            target = cal_enroll_by_spk if rec.role == "enrollment" else cal_test_by_spk
        else:
            eval_speakers.add(rec.speaker_id)
            target = eval_enroll_by_spk if rec.role == "enrollment" else eval_test_by_spk
        target[rec.speaker_id] = target.get(rec.speaker_id, 0) + 1

    overlap_speakers = cal_speakers & eval_speakers
    if overlap_speakers:
        raise DataLeakageError(
            f"Calibration and evaluation speakers must be disjoint; overlap={sorted(overlap_speakers)}"
        )

    for spk in sorted(eval_speakers):
        if eval_enroll_by_spk.get(spk, 0) < 1:
            raise DataLeakageError(
                f"Held-out evaluation speaker {spk!r} lacks dedicated evaluation enrollment segments"
            )
        if eval_test_by_spk.get(spk, 0) < 1:
            raise DataLeakageError(
                f"Held-out evaluation speaker {spk!r} lacks evaluation test segments"
            )

    for spk in sorted(cal_speakers):
        if cal_enroll_by_spk.get(spk, 0) < 1 or cal_test_by_spk.get(spk, 0) < 1:
            raise DataLeakageError(
                f"Calibration speaker {spk!r} needs separate enrollment and test segments"
            )

    return SplitValidationReport(
        valid=True,
        calibration_speakers=tuple(sorted(cal_speakers)),
        evaluation_speakers=tuple(sorted(eval_speakers)),
        calibration_enrollment_segments=sum(cal_enroll_by_spk.values()),
        calibration_test_segments=sum(cal_test_by_spk.values()),
        evaluation_enrollment_segments=sum(eval_enroll_by_spk.values()),
        evaluation_test_segments=sum(eval_test_by_spk.values()),
    )


def _validate_scores(scores: Sequence[float], label: str) -> list[float]:
    clean: list[float] = []
    for val in scores:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"{label} score must be numeric")
        f = float(val)
        if not math.isfinite(f) or not -1.0 <= f <= 1.0:
            raise ValueError(f"{label} score out of [-1, 1] or non-finite: {val!r}")
        clean.append(f)
    return clean


def calibrate_thresholds(
    genuine_scores: Sequence[float],
    impostor_scores: Sequence[float],
    *,
    calibration_speakers: int,
    target_max_far: float = 0.05,
    target_max_frr: float = 0.05,
    min_trials_per_class: int = 5,
    min_speakers: int = 2,
    calibration_source: str = "disjoint_calibration_split",
    fallback_thresholds: VerificationThresholds | None = None,
) -> CalibrationResult:
    """Calibrate accept/reject thresholds on disjoint calibration speaker scores.

    Refuses to mark thresholds calibrated when sample or speaker counts are
    insufficient, preventing arbitrary placeholders from appearing validated.
    """
    if not 0.0 <= target_max_far <= 1.0 or not 0.0 <= target_max_frr <= 1.0:
        raise ValueError("target_max_far and target_max_frr must be in [0, 1]")

    gen = _validate_scores(genuine_scores, "genuine")
    imp = _validate_scores(impostor_scores, "impostor")
    base = fallback_thresholds or VerificationThresholds()

    if (
        calibration_speakers < min_speakers
        or len(gen) < min_trials_per_class
        or len(imp) < min_trials_per_class
    ):
        uncal = VerificationThresholds(
            accept_threshold=base.accept_threshold,
            reject_threshold=base.reject_threshold,
            short_command_duration_s=base.short_command_duration_s,
            short_command_accept_margin=base.short_command_accept_margin,
            min_speech_duration_s=base.min_speech_duration_s,
            overlap_policy=base.overlap_policy,
            calibrated=False,
            calibration_source="insufficient_calibration_data",
            calibration_speakers=max(0, int(calibration_speakers)),
        )
        return CalibrationResult(
            calibrated=False,
            status="insufficient_calibration_data",
            thresholds=uncal,
            calibration_speakers=max(0, int(calibration_speakers)),
            genuine_count=len(gen),
            impostor_count=len(imp),
            calibration_far=None,
            calibration_frr=None,
            calibration_abstention_rate=None,
            reason=(
                f"Need >= {min_speakers} calibration speakers and >= {min_trials_per_class} "
                f"trials per class (got speakers={calibration_speakers}, genuine={len(gen)}, "
                f"impostor={len(imp)})"
            ),
        )

    # Choose accept_threshold from impostor upper tail to bound FAR <= target_max_far.
    imp_quantile = linear_percentile(imp, 100.0 * (1.0 - target_max_far))
    assert imp_quantile is not None
    # Step slightly above empirical quantile if needed so strict >= check hits target FAR.
    sorted_imp = sorted(imp)
    accept_thr = imp_quantile
    for candidate in sorted(set(sorted_imp + [min(1.0, imp_quantile + 1e-6)])):
        far_at_c = sum(1 for s in imp if s >= candidate) / len(imp)
        if far_at_c <= target_max_far:
            accept_thr = candidate
            break
    else:
        accept_thr = min(1.0, max(imp) + 1e-6)

    # Choose reject_threshold from genuine lower tail to bound FRR <= target_max_frr.
    gen_quantile = linear_percentile(gen, 100.0 * target_max_frr)
    assert gen_quantile is not None
    sorted_gen = sorted(gen, reverse=True)
    reject_thr = gen_quantile
    for candidate in sorted(set(sorted_gen + [max(-1.0, gen_quantile - 1e-6)]), reverse=True):
        frr_at_c = sum(1 for s in gen if s < candidate) / len(gen)
        if frr_at_c <= target_max_frr:
            reject_thr = candidate
            break
    else:
        reject_thr = max(-1.0, min(gen) - 1e-6)

    if reject_thr > accept_thr:
        # Clean separation: center a small conservative abstention margin at the midpoint.
        midpoint = 0.5 * (reject_thr + accept_thr)
        half_gap = min(0.02, 0.25 * (reject_thr - accept_thr))
        reject_thr = max(-1.0, midpoint - half_gap)
        accept_thr = min(1.0, midpoint + half_gap)

    cal_far = sum(1 for s in imp if s >= accept_thr) / len(imp)
    cal_frr = sum(1 for s in gen if s < reject_thr) / len(gen)
    all_scores = gen + imp
    abstained = sum(1 for s in all_scores if reject_thr <= s < accept_thr)
    cal_abst = abstained / len(all_scores)

    thresholds = VerificationThresholds(
        accept_threshold=accept_thr,
        reject_threshold=reject_thr,
        short_command_duration_s=base.short_command_duration_s,
        short_command_accept_margin=base.short_command_accept_margin,
        min_speech_duration_s=base.min_speech_duration_s,
        overlap_policy=base.overlap_policy,
        calibrated=True,
        calibration_source=calibration_source,
        calibration_speakers=int(calibration_speakers),
    )
    return CalibrationResult(
        calibrated=True,
        status="calibrated",
        thresholds=thresholds,
        calibration_speakers=int(calibration_speakers),
        genuine_count=len(gen),
        impostor_count=len(imp),
        calibration_far=cal_far,
        calibration_frr=cal_frr,
        calibration_abstention_rate=cal_abst,
    )
