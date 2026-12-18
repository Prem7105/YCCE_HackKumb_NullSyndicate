"""Shadow-mode ECAPA-TDNN speaker verification engine.

Operates strictly in shadow mode:
- Never interrupts, mutes, or modifies production audio/playback.
- Never authorizes users or gates production turns.
- Handles short commands and overlapping speech conservatively.
- Explicitly tracks calibration status so default thresholds are never
  misrepresented as validated.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any, Literal

from ._math import cosine_similarity, l2_normalize
from .enrollment import TemporaryEnrollmentStore, TemporarySpeakerTemplate
from .extractor import EmbeddingExtractorProtocol, ExtractionResult

DECISION_TARGET = "target"
DECISION_OTHER = "other"
DECISION_UNCERTAIN = "uncertain"
DECISION_INSUFFICIENT_SPEECH = "insufficient_speech"
DECISION_MODEL_UNAVAILABLE = "model_unavailable"

ALL_DECISIONS = frozenset(
    {
        DECISION_TARGET,
        DECISION_OTHER,
        DECISION_UNCERTAIN,
        DECISION_INSUFFICIENT_SPEECH,
        DECISION_MODEL_UNAVAILABLE,
    }
)


@dataclass(frozen=True)
class VerificationThresholds:
    """Acceptance/rejection thresholds with explicit abstention gap and calibration status."""

    accept_threshold: float = 0.45
    reject_threshold: float = 0.25
    short_command_duration_s: float = 1.0
    short_command_accept_margin: float = 0.05
    min_speech_duration_s: float = 0.5
    overlap_policy: Literal["uncertain", "other"] = "uncertain"
    calibrated: bool = False
    calibration_source: str = "uncalibrated_default_placeholder"
    calibration_speakers: int = 0

    def __post_init__(self) -> None:
        for name, val in (
            ("accept_threshold", self.accept_threshold),
            ("reject_threshold", self.reject_threshold),
            ("short_command_accept_margin", self.short_command_accept_margin),
        ):
            if not math.isfinite(val):
                raise ValueError(f"{name} must be finite")
        if not -1.0 <= self.reject_threshold <= self.accept_threshold <= 1.0:
            raise ValueError(
                "Thresholds must satisfy -1.0 <= reject_threshold <= accept_threshold <= 1.0"
            )
        if self.short_command_accept_margin < 0.0:
            raise ValueError("short_command_accept_margin must be non-negative")
        if self.min_speech_duration_s <= 0.0 or self.short_command_duration_s < self.min_speech_duration_s:
            raise ValueError("Invalid duration thresholds")
        if self.overlap_policy not in ("uncertain", "other"):
            raise ValueError("overlap_policy must be 'uncertain' or 'other'")

    def effective_accept_threshold(self, speech_duration_s: float | None) -> float:
        """Raise acceptance bar conservatively for short commands."""
        if speech_duration_s is not None and speech_duration_s < self.short_command_duration_s:
            return min(1.0, self.accept_threshold + self.short_command_accept_margin)
        return self.accept_threshold


@dataclass(frozen=True)
class VerificationResult:
    """Redacted shadow speaker verification outcome."""

    decision: str
    accepted: bool | None
    abstained: bool
    similarity: float | None
    calibrated: bool
    calibration_source: str
    accept_threshold_used: float
    reject_threshold_used: float
    decision_latency_ms: float
    inference_ms: float | None = None
    embedding_dim: int | None = None
    speech_duration_s: float | None = None
    short_command: bool = False
    overlap_detected: bool = False
    shadow_mode: bool = True
    mutates_playback: bool = False
    reason: str | None = None


class ShadowSpeakerVerifier:
    """Cosine-similarity shadow speaker verifier against temporary RAM templates."""

    def __init__(
        self,
        thresholds: VerificationThresholds | None = None,
        *,
        extractor: EmbeddingExtractorProtocol | None = None,
        enrollment_store: TemporaryEnrollmentStore | None = None,
    ) -> None:
        self.thresholds = thresholds or VerificationThresholds()
        self.extractor = extractor
        self.enrollment_store = enrollment_store

    def verify_embedding(
        self,
        probe_embedding: Any,
        template: TemporarySpeakerTemplate | Any,
        *,
        speech_duration_s: float | None = None,
        overlap_detected: bool = False,
        model_available: bool = True,
        inference_ms: float | None = None,
    ) -> VerificationResult:
        """Verify a probe embedding vector against a template or raw vector."""
        start = time.perf_counter()
        cfg = self.thresholds

        if not model_available:
            return VerificationResult(
                decision=DECISION_MODEL_UNAVAILABLE,
                accepted=None,
                abstained=False,
                similarity=None,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=cfg.accept_threshold,
                reject_threshold_used=cfg.reject_threshold,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                inference_ms=inference_ms,
                speech_duration_s=speech_duration_s,
                overlap_detected=overlap_detected,
                reason="Speaker model unavailable",
            )

        if template is None:
            return VerificationResult(
                decision=DECISION_UNCERTAIN,
                accepted=None,
                abstained=True,
                similarity=None,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=cfg.accept_threshold,
                reject_threshold_used=cfg.reject_threshold,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                inference_ms=inference_ms,
                speech_duration_s=speech_duration_s,
                overlap_detected=overlap_detected,
                reason="No active enrolled speaker template",
            )

        if isinstance(template, TemporarySpeakerTemplate):
            if template.is_deleted:
                return VerificationResult(
                    decision=DECISION_UNCERTAIN,
                    accepted=None,
                    abstained=True,
                    similarity=None,
                    calibrated=cfg.calibrated,
                    calibration_source=cfg.calibration_source,
                    accept_threshold_used=cfg.accept_threshold,
                    reject_threshold_used=cfg.reject_threshold,
                    decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                    inference_ms=inference_ms,
                    speech_duration_s=speech_duration_s,
                    overlap_detected=overlap_detected,
                    reason="Enrolled template has been deleted",
                )
            template_vec = template.get_vector()
        else:
            template_vec = l2_normalize(template, name="template_embedding")

        if speech_duration_s is not None:
            if not math.isfinite(speech_duration_s) or speech_duration_s < 0.0:
                raise ValueError("speech_duration_s must be finite and non-negative")
            if speech_duration_s < cfg.min_speech_duration_s:
                return VerificationResult(
                    decision=DECISION_INSUFFICIENT_SPEECH,
                    accepted=None,
                    abstained=False,
                    similarity=None,
                    calibrated=cfg.calibrated,
                    calibration_source=cfg.calibration_source,
                    accept_threshold_used=cfg.accept_threshold,
                    reject_threshold_used=cfg.reject_threshold,
                    decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                    inference_ms=inference_ms,
                    embedding_dim=len(template_vec),
                    speech_duration_s=speech_duration_s,
                    overlap_detected=overlap_detected,
                    reason=(
                        f"Speech duration {speech_duration_s:.3f}s is below minimum "
                        f"{cfg.min_speech_duration_s:.3f}s"
                    ),
                )

        # Validate normalization, finiteness, zero-norm, and matching dimensions strictly.
        probe_vec = l2_normalize(probe_embedding, expected_dim=len(template_vec), name="probe_embedding")
        sim = cosine_similarity(probe_vec, template_vec, expected_dim=len(template_vec))

        short_cmd = (
            speech_duration_s is not None and speech_duration_s < cfg.short_command_duration_s
        )
        accept_thr = cfg.effective_accept_threshold(speech_duration_s)
        reject_thr = cfg.reject_threshold

        # ECAPA-TDNN does not perform source separation; never auto-accept overlapping speech.
        if overlap_detected:
            decision = cfg.overlap_policy
            return VerificationResult(
                decision=decision,
                accepted=False,
                abstained=(decision == DECISION_UNCERTAIN),
                similarity=sim,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=accept_thr,
                reject_threshold_used=reject_thr,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                inference_ms=inference_ms,
                embedding_dim=len(template_vec),
                speech_duration_s=speech_duration_s,
                short_command=short_cmd,
                overlap_detected=True,
                reason=(
                    "Conservative rejection for overlapping speech; ECAPA-TDNN "
                    "cannot isolate mixed speakers"
                ),
            )

        if sim >= accept_thr:
            decision = DECISION_TARGET
            accepted: bool | None = True
            abstained = False
            reason = None
        elif sim < reject_thr:
            decision = DECISION_OTHER
            accepted = False
            abstained = False
            reason = None
        else:
            decision = DECISION_UNCERTAIN
            accepted = None
            abstained = True
            reason = (
                "Short command fell in conservative margin"
                if short_cmd and sim >= cfg.accept_threshold
                else "Similarity falls inside abstention region"
            )

        return VerificationResult(
            decision=decision,
            accepted=accepted,
            abstained=abstained,
            similarity=sim,
            calibrated=cfg.calibrated,
            calibration_source=cfg.calibration_source,
            accept_threshold_used=accept_thr,
            reject_threshold_used=reject_thr,
            decision_latency_ms=(time.perf_counter() - start) * 1000.0,
            inference_ms=inference_ms,
            embedding_dim=len(template_vec),
            speech_duration_s=speech_duration_s,
            short_command=short_cmd,
            overlap_detected=False,
            reason=reason,
        )

    def verify_audio(
        self,
        samples: Any,
        sample_rate: int,
        *,
        session_id: str | None = None,
        template: TemporarySpeakerTemplate | Any = None,
        overlap_detected: bool = False,
        extractor: EmbeddingExtractorProtocol | None = None,
    ) -> VerificationResult:
        """Extract embedding from audio and verify against session or supplied template."""
        start = time.perf_counter()
        cfg = self.thresholds
        ext = extractor or self.extractor

        resolved_template = template
        if resolved_template is None and session_id is not None and self.enrollment_store is not None:
            resolved_template = self.enrollment_store.get_template(session_id)

        if ext is None:
            return VerificationResult(
                decision=DECISION_MODEL_UNAVAILABLE,
                accepted=None,
                abstained=False,
                similarity=None,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=cfg.accept_threshold,
                reject_threshold_used=cfg.reject_threshold,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                overlap_detected=overlap_detected,
                reason="No embedding extractor configured",
            )

        extraction: ExtractionResult = ext.extract_embedding(samples, sample_rate)
        speech_s = extraction.audio_validation.active_speech_s if extraction.audio_validation else None

        if extraction.status == "model_unavailable":
            return VerificationResult(
                decision=DECISION_MODEL_UNAVAILABLE,
                accepted=None,
                abstained=False,
                similarity=None,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=cfg.accept_threshold,
                reject_threshold_used=cfg.reject_threshold,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                inference_ms=extraction.inference_ms,
                speech_duration_s=speech_s,
                overlap_detected=overlap_detected,
                reason=extraction.reason,
            )

        if extraction.status in ("empty_input", "silence", "insufficient_speech", "insufficient_duration"):
            return VerificationResult(
                decision=DECISION_INSUFFICIENT_SPEECH,
                accepted=None,
                abstained=False,
                similarity=None,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=cfg.accept_threshold,
                reject_threshold_used=cfg.reject_threshold,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                inference_ms=extraction.inference_ms,
                speech_duration_s=speech_s,
                overlap_detected=overlap_detected,
                reason=extraction.reason or extraction.status,
            )

        if extraction.status != "ok" or extraction.embedding is None:
            return VerificationResult(
                decision=DECISION_UNCERTAIN,
                accepted=None,
                abstained=True,
                similarity=None,
                calibrated=cfg.calibrated,
                calibration_source=cfg.calibration_source,
                accept_threshold_used=cfg.accept_threshold,
                reject_threshold_used=cfg.reject_threshold,
                decision_latency_ms=(time.perf_counter() - start) * 1000.0,
                inference_ms=extraction.inference_ms,
                speech_duration_s=speech_s,
                overlap_detected=overlap_detected,
                reason=extraction.reason or extraction.status,
            )

        result = self.verify_embedding(
            extraction.embedding,
            resolved_template,
            speech_duration_s=speech_s,
            overlap_detected=overlap_detected,
            model_available=True,
            inference_ms=extraction.inference_ms,
        )
        # Preserve total audio-to-decision wall time.
        total_ms = (time.perf_counter() - start) * 1000.0
        return VerificationResult(
            decision=result.decision,
            accepted=result.accepted,
            abstained=result.abstained,
            similarity=result.similarity,
            calibrated=result.calibrated,
            calibration_source=result.calibration_source,
            accept_threshold_used=result.accept_threshold_used,
            reject_threshold_used=result.reject_threshold_used,
            decision_latency_ms=total_ms,
            inference_ms=result.inference_ms,
            embedding_dim=result.embedding_dim,
            speech_duration_s=result.speech_duration_s,
            short_command=result.short_command,
            overlap_detected=result.overlap_detected,
            shadow_mode=True,
            mutates_playback=False,
            reason=result.reason,
        )
