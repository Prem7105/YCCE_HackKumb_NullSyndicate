"""Evaluation metrics for shadow-mode classroom speaker verification.

Principles:
- Separate genuine, impostor, overlap, silence, and unknown trials.
- Report exact numerators and denominators; return None when denominators are zero
  or measurements are missing.
- Never report EER from missing or purely synthetic data unless explicitly tagged.
- Keep cold-start, warm inference, decision, and enrollment latencies separate.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable, Sequence

from ._math import linear_percentile
from .verification import (
    ALL_DECISIONS,
    DECISION_INSUFFICIENT_SPEECH,
    DECISION_MODEL_UNAVAILABLE,
    DECISION_OTHER,
    DECISION_TARGET,
    DECISION_UNCERTAIN,
)

ALLOWED_TRUTHS = frozenset({"target", "other", "silence", "overlap", "unknown"})


@dataclass(frozen=True)
class TrialObservation:
    """Single evaluated verification trial without private vectors or names."""

    truth: str
    decision: str
    similarity: float | None = None
    decision_latency_ms: float | None = None
    inference_ms: float | None = None
    lang: str | None = None
    condition: str | None = None

    def __post_init__(self) -> None:
        if self.truth not in ALLOWED_TRUTHS:
            raise ValueError(f"Unsupported truth value: {self.truth!r}")
        if self.decision not in ALL_DECISIONS:
            raise ValueError(f"Unsupported decision value: {self.decision!r}")
        if self.similarity is not None:
            if isinstance(self.similarity, bool) or not isinstance(self.similarity, (int, float)):
                raise ValueError("similarity must be float or None")
            if not math.isfinite(self.similarity) or not -1.0 <= self.similarity <= 1.0:
                raise ValueError(f"similarity out of range [-1, 1]: {self.similarity!r}")
        for name, val in (
            ("decision_latency_ms", self.decision_latency_ms),
            ("inference_ms", self.inference_ms),
        ):
            if val is not None:
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise ValueError(f"{name} must be float or None")
                if not math.isfinite(val) or val < 0.0:
                    raise ValueError(f"{name} must be finite and non-negative, got {val!r}")


def summarize_distribution(values: Sequence[float]) -> dict[str, Any]:
    """Compute distribution stats without inventing values when empty."""
    if not values:
        return {
            "count": 0,
            "mean": None,
            "std": None,
            "min": None,
            "p50": None,
            "p95": None,
            "max": None,
        }
    clean = [float(v) for v in values]
    for v in clean:
        if not math.isfinite(v):
            raise ValueError("Distribution contains non-finite value")
    n = len(clean)
    mean = math.fsum(clean) / n
    var = math.fsum((v - mean) ** 2 for v in clean) / n
    return {
        "count": n,
        "mean": mean,
        "std": math.sqrt(var),
        "min": min(clean),
        "p50": linear_percentile(clean, 50.0),
        "p95": linear_percentile(clean, 95.0),
        "max": max(clean),
    }


def compute_eer(
    genuine_scores: Sequence[float],
    impostor_scores: Sequence[float],
    *,
    is_real_data: bool = False,
    allow_synthetic: bool = False,
    min_per_class: int = 10,
) -> dict[str, Any]:
    """Compute Equal Error Rate only when sufficient non-fabricated data exists."""
    gen = [float(x) for x in genuine_scores]
    imp = [float(x) for x in impostor_scores]
    for x in gen + imp:
        if not math.isfinite(x) or not -1.0 <= x <= 1.0:
            raise ValueError(f"Invalid score for EER: {x!r}")

    if not is_real_data and not allow_synthetic:
        return {
            "available": False,
            "eer": None,
            "threshold": None,
            "status": "unavailable_no_real_data",
            "genuine_count": len(gen),
            "impostor_count": len(imp),
        }
    if len(gen) < min_per_class or len(imp) < min_per_class:
        return {
            "available": False,
            "eer": None,
            "threshold": None,
            "status": "unavailable_insufficient_samples",
            "genuine_count": len(gen),
            "impostor_count": len(imp),
        }

    thresholds = sorted(set(gen + imp))
    best_diff = float("inf")
    best_eer = None
    best_thr = None
    for thr in thresholds:
        far = sum(1 for s in imp if s >= thr) / len(imp)
        frr = sum(1 for s in gen if s < thr) / len(gen)
        diff = abs(far - frr)
        if diff < best_diff:
            best_diff = diff
            best_eer = 0.5 * (far + frr)
            best_thr = thr
    return {
        "available": True,
        "eer": best_eer,
        "threshold": best_thr,
        "status": "computed_real" if is_real_data else "computed_synthetic_only",
        "genuine_count": len(gen),
        "impostor_count": len(imp),
    }


def _safe_rate(numerator: int, denominator: int) -> float | None:
    return (numerator / denominator) if denominator > 0 else None


def summarize_verification_metrics(
    observations: Iterable[TrialObservation],
    *,
    enrollment_latencies_ms: Sequence[float] = (),
    cold_start_ms: float | None = None,
    is_real_data: bool = False,
    allow_synthetic_eer: bool = False,
    min_eer_per_class: int = 10,
) -> dict[str, Any]:
    """Aggregate verification counts, rates, denominators, similarity stats, and latencies."""
    obs_list = list(observations)
    if cold_start_ms is not None and (not math.isfinite(cold_start_ms) or cold_start_ms < 0.0):
        raise ValueError("cold_start_ms must be finite and non-negative or None")
    for val in enrollment_latencies_ms:
        if not math.isfinite(val) or val < 0.0:
            raise ValueError("enrollment_latencies_ms must contain finite non-negative numbers")

    by_truth: dict[str, list[TrialObservation]] = {t: [] for t in sorted(ALLOWED_TRUTHS)}
    for obs in obs_list:
        by_truth[obs.truth].append(obs)

    target_obs = by_truth["target"]
    other_obs = by_truth["other"]
    overlap_obs = by_truth["overlap"]
    silence_obs = by_truth["silence"]
    unknown_obs = by_truth["unknown"]

    target_attempts = len(target_obs)
    other_attempts = len(other_obs)
    overlap_attempts = len(overlap_obs)

    target_accepted = sum(1 for o in target_obs if o.decision == DECISION_TARGET)
    target_rejected_other = sum(1 for o in target_obs if o.decision == DECISION_OTHER)
    target_abstained = sum(1 for o in target_obs if o.decision == DECISION_UNCERTAIN)
    target_insufficient = sum(1 for o in target_obs if o.decision == DECISION_INSUFFICIENT_SPEECH)
    target_unavailable = sum(1 for o in target_obs if o.decision == DECISION_MODEL_UNAVAILABLE)
    target_decided = target_accepted + target_rejected_other

    false_accepts = sum(1 for o in other_obs if o.decision == DECISION_TARGET)
    other_rejected = sum(1 for o in other_obs if o.decision == DECISION_OTHER)
    other_abstained = sum(1 for o in other_obs if o.decision == DECISION_UNCERTAIN)
    other_insufficient = sum(1 for o in other_obs if o.decision == DECISION_INSUFFICIENT_SPEECH)
    other_unavailable = sum(1 for o in other_obs if o.decision == DECISION_MODEL_UNAVAILABLE)
    other_decided = false_accepts + other_rejected

    overlap_false_accepts = sum(1 for o in overlap_obs if o.decision == DECISION_TARGET)
    overlap_abstained = sum(1 for o in overlap_obs if o.decision == DECISION_UNCERTAIN)
    overlap_rejected = sum(1 for o in overlap_obs if o.decision == DECISION_OTHER)

    total_attempts = len(obs_list)
    abstentions = sum(1 for o in obs_list if o.decision == DECISION_UNCERTAIN)
    decided_total = sum(1 for o in obs_list if o.decision in (DECISION_TARGET, DECISION_OTHER))
    insufficient_total = sum(1 for o in obs_list if o.decision == DECISION_INSUFFICIENT_SPEECH)
    unavailable_total = sum(1 for o in obs_list if o.decision == DECISION_MODEL_UNAVAILABLE)
    evaluable_total = total_attempts - unavailable_total

    genuine_sims = [o.similarity for o in target_obs if o.similarity is not None]
    impostor_sims = [o.similarity for o in other_obs if o.similarity is not None]
    overlap_sims = [o.similarity for o in overlap_obs if o.similarity is not None]

    decision_latencies = [o.decision_latency_ms for o in obs_list if o.decision_latency_ms is not None]
    warm_inferences = [o.inference_ms for o in obs_list if o.inference_ms is not None]

    eer_info = compute_eer(
        genuine_sims,
        impostor_sims,
        is_real_data=is_real_data,
        allow_synthetic=allow_synthetic_eer,
        min_per_class=min_eer_per_class,
    )

    return {
        "counts": {
            "total_attempts": total_attempts,
            "evaluable_total": evaluable_total,
            "target_attempts": target_attempts,
            "other_attempts": other_attempts,
            "overlap_attempts": overlap_attempts,
            "silence_attempts": len(silence_obs),
            "unknown_attempts": len(unknown_obs),
            "target_accepted": target_accepted,
            "false_rejects": target_rejected_other,
            "target_abstained": target_abstained,
            "target_insufficient_speech": target_insufficient,
            "target_unavailable": target_unavailable,
            "false_accepts": false_accepts,
            "other_rejected": other_rejected,
            "other_abstained": other_abstained,
            "other_insufficient_speech": other_insufficient,
            "other_unavailable": other_unavailable,
            "overlap_false_accepts": overlap_false_accepts,
            "overlap_abstained": overlap_abstained,
            "overlap_rejected": overlap_rejected,
            "abstentions": abstentions,
            "decided_total": decided_total,
            "insufficient_speech_total": insufficient_total,
            "model_unavailable_total": unavailable_total,
            "missing_similarity_count": sum(1 for o in obs_list if o.similarity is None),
            "missing_decision_latency_count": sum(1 for o in obs_list if o.decision_latency_ms is None),
            "missing_inference_latency_count": sum(1 for o in obs_list if o.inference_ms is None),
        },
        "rates": {
            "false_acceptance_rate": _safe_rate(false_accepts, other_attempts),
            "decided_false_acceptance_rate": _safe_rate(false_accepts, other_decided),
            "false_rejection_rate": _safe_rate(target_rejected_other, target_attempts),
            "target_non_accept_rate": _safe_rate(target_attempts - target_accepted, target_attempts),
            "decided_false_rejection_rate": _safe_rate(target_rejected_other, target_decided),
            "abstention_rate": _safe_rate(abstentions, evaluable_total),
            "coverage": _safe_rate(decided_total, evaluable_total),
            "overlap_false_accept_rate": _safe_rate(overlap_false_accepts, overlap_attempts),
        },
        "denominators": {
            "false_acceptance_rate": other_attempts,
            "decided_false_acceptance_rate": other_decided,
            "false_rejection_rate": target_attempts,
            "target_non_accept_rate": target_attempts,
            "decided_false_rejection_rate": target_decided,
            "abstention_rate": evaluable_total,
            "coverage": evaluable_total,
            "overlap_false_accept_rate": overlap_attempts,
        },
        "similarity": {
            "genuine": summarize_distribution(genuine_sims),
            "impostor": summarize_distribution(impostor_sims),
            "overlap": summarize_distribution(overlap_sims),
        },
        "latency_ms": {
            "cold_start_ms": cold_start_ms,
            "decision": summarize_distribution(decision_latencies),
            "warm_inference": summarize_distribution(warm_inferences),
            "enrollment": summarize_distribution(list(enrollment_latencies_ms)),
        },
        "eer": eer_info,
    }
