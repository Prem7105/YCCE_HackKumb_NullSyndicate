"""In-memory, opt-in temporary speaker enrollment for consenting adults.

Privacy guarantees:
- Requires explicit adult + consent confirmation before accepting segments.
- Stores temporary normalized voice templates ONLY in RAM.
- Never persists audio, embeddings, identities, or templates to disk.
- Clears raw segment embeddings once a temporary template is built.
- Overwrites RAM vector buffers with zeros on delete, disconnect, or stop.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

from ._math import cosine_similarity, l2_normalize
from .extractor import EmbeddingExtractorProtocol, ExtractionResult

STATE_IDLE = "idle"
STATE_ENROLLING = "enrolling"
STATE_ENROLLED = "enrolled"
STATE_DELETED = "deleted"


@dataclass(frozen=True)
class SegmentQualityPolicy:
    """Quality thresholds for accepting an enrollment segment."""

    min_duration_s: float = 0.8
    min_active_speech_s: float = 0.5
    min_rms: float = 0.003
    max_clip_ratio: float = 0.02


@dataclass(frozen=True)
class EnrollmentSegmentResult:
    """Outcome of adding one enrollment segment."""

    accepted: bool
    status: str
    session_id: str
    segment_count: int
    embedding_dim: int | None = None
    consistency_min: float | None = None
    consistency_mean: float | None = None
    extraction_ms: float | None = None
    reason: str | None = None


@dataclass(frozen=True)
class EnrollmentCompletionResult:
    """Outcome of finalizing a temporary speaker template."""

    completed: bool
    status: str
    session_id: str
    segment_count: int
    embedding_dim: int | None = None
    min_pairwise_consistency: float | None = None
    mean_pairwise_consistency: float | None = None
    enrollment_latency_ms: float | None = None
    processing_latency_ms: float | None = None
    reason: str | None = None


class TemporarySpeakerTemplate:
    """RAM-only normalized speaker template with redacted repr and zeroization."""

    def __init__(
        self,
        session_id: str,
        vector: list[float],
        segment_count: int,
        min_pairwise_consistency: float,
        created_at_monotonic: float,
    ) -> None:
        self.session_id = session_id
        self._vector: list[float] = list(vector)
        self.embedding_dim: int = len(self._vector)
        self.segment_count: int = segment_count
        self.min_pairwise_consistency: float = min_pairwise_consistency
        self.created_at_monotonic: float = created_at_monotonic
        self._deleted: bool = False

    @property
    def is_deleted(self) -> bool:
        return self._deleted

    def get_vector(self) -> tuple[float, ...]:
        """Return an immutable copy of the normalized template vector."""
        if self._deleted or not self._vector:
            raise RuntimeError(f"Template for session {self.session_id!r} has been deleted")
        return tuple(self._vector)

    def zeroize(self) -> None:
        """Overwrite RAM embedding buffer with zeros and mark deleted."""
        for idx in range(len(self._vector)):
            self._vector[idx] = 0.0
        self._vector.clear()
        self._deleted = True

    def __repr__(self) -> str:
        return (
            f"TemporarySpeakerTemplate(session_id={self.session_id!r}, "
            f"dim={self.embedding_dim}, segments={self.segment_count}, deleted={self._deleted})"
        )


@dataclass
class _SessionEnrollmentState:
    session_id: str
    state: str = STATE_IDLE
    consent_granted: bool = False
    adult_confirmed: bool = False
    min_segments: int = 2
    max_segments: int = 8
    min_consistency: float = 0.55
    quality_policy: SegmentQualityPolicy = field(default_factory=SegmentQualityPolicy)
    segments: list[list[float]] = field(default_factory=list)
    embedding_dim: int | None = None
    started_at_monotonic: float | None = None
    processing_ms_accum: float = 0.0
    template: TemporarySpeakerTemplate | None = None
    reenrollment_count: int = 0

    def zeroize_segments(self) -> None:
        for seg in self.segments:
            for idx in range(len(seg)):
                seg[idx] = 0.0
        self.segments.clear()

    def zeroize_all(self) -> None:
        self.zeroize_segments()
        if self.template is not None:
            self.template.zeroize()
            self.template = None
        self.consent_granted = False
        self.adult_confirmed = False
        self.embedding_dim = None
        self.started_at_monotonic = None
        self.processing_ms_accum = 0.0

    def __repr__(self) -> str:
        return (
            f"_SessionEnrollmentState(session_id={self.session_id!r}, state={self.state!r}, "
            f"segments={len(self.segments)}, has_template={self.template is not None})"
        )


class TemporaryEnrollmentStore:
    """Per-session RAM-only enrollment manager."""

    def __init__(self) -> None:
        self._sessions: dict[str, _SessionEnrollmentState] = {}

    @staticmethod
    def _validate_session_id(session_id: str) -> str:
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("session_id must be a non-empty string")
        return session_id.strip()

    def active_session_ids(self) -> tuple[str, ...]:
        """Return session IDs currently holding enrollment state or templates in RAM."""
        return tuple(self._sessions.keys())

    def get_status(self, session_id: str) -> dict[str, Any]:
        """Return redacted per-session status without any biometric vector data."""
        sid = self._validate_session_id(session_id)
        entry = self._sessions.get(sid)
        if entry is None:
            return {
                "session_id": sid,
                "state": STATE_IDLE,
                "has_template": False,
                "segment_count": 0,
                "embedding_dim": None,
                "consent_granted": False,
                "adult_confirmed": False,
                "reenrollment_count": 0,
            }
        return {
            "session_id": sid,
            "state": entry.state,
            "has_template": entry.template is not None and not entry.template.is_deleted,
            "segment_count": len(entry.segments),
            "embedding_dim": entry.template.embedding_dim if entry.template else entry.embedding_dim,
            "consent_granted": entry.consent_granted,
            "adult_confirmed": entry.adult_confirmed,
            "reenrollment_count": entry.reenrollment_count,
        }

    def get_template(self, session_id: str) -> TemporarySpeakerTemplate | None:
        """Return active RAM template for session_id, or None if absent/deleted."""
        sid = self._validate_session_id(session_id)
        entry = self._sessions.get(sid)
        if entry is None or entry.template is None or entry.template.is_deleted:
            return None
        return entry.template

    def start_enrollment(
        self,
        session_id: str,
        *,
        consent_granted: bool,
        adult_confirmed: bool,
        min_segments: int = 2,
        max_segments: int = 8,
        min_consistency: float = 0.55,
        quality_policy: SegmentQualityPolicy | None = None,
        allow_reenroll: bool = True,
    ) -> dict[str, Any]:
        """Start opt-in adult enrollment for a session."""
        sid = self._validate_session_id(session_id)
        if not consent_granted or not adult_confirmed:
            raise PermissionError("Explicit consenting adult confirmation is required before enrollment")
        if min_segments < 1 or max_segments < min_segments:
            raise ValueError("Invalid min_segments / max_segments bounds")
        if not -1.0 <= min_consistency <= 1.0:
            raise ValueError("min_consistency must be in [-1.0, 1.0]")

        existing = self._sessions.get(sid)
        reenroll_count = 0
        if existing is not None:
            if existing.state == STATE_ENROLLED and not allow_reenroll:
                return {
                    "started": False,
                    "status": "already_enrolled",
                    "session_id": sid,
                    "reason": "Session already holds an active temporary template and allow_reenroll=False",
                }
            reenroll_count = existing.reenrollment_count + (1 if existing.state != STATE_IDLE else 0)
            existing.zeroize_all()

        entry = _SessionEnrollmentState(
            session_id=sid,
            state=STATE_ENROLLING,
            consent_granted=True,
            adult_confirmed=True,
            min_segments=min_segments,
            max_segments=max_segments,
            min_consistency=min_consistency,
            quality_policy=quality_policy or SegmentQualityPolicy(),
            started_at_monotonic=time.perf_counter(),
            reenrollment_count=reenroll_count,
        )
        self._sessions[sid] = entry
        return {
            "started": True,
            "status": STATE_ENROLLING,
            "session_id": sid,
            "min_segments": min_segments,
            "max_segments": max_segments,
            "min_consistency": min_consistency,
            "reenrollment_count": reenroll_count,
        }

    def add_segment(
        self,
        session_id: str,
        *,
        samples: Any = None,
        sample_rate: int = 16_000,
        extractor: EmbeddingExtractorProtocol | None = None,
        embedding: Any = None,
        quality_ok: bool = True,
        quality_reason: str | None = None,
    ) -> EnrollmentSegmentResult:
        """Validate quality and speaker consistency, then add a segment to RAM draft state."""
        sid = self._validate_session_id(session_id)
        entry = self._sessions.get(sid)
        if entry is None or entry.state != STATE_ENROLLING or not entry.consent_granted or not entry.adult_confirmed:
            return EnrollmentSegmentResult(
                accepted=False,
                status="enrollment_not_active",
                session_id=sid,
                segment_count=len(entry.segments) if entry else 0,
                reason="Start consenting adult enrollment before adding segments",
            )
        if len(entry.segments) >= entry.max_segments:
            return EnrollmentSegmentResult(
                accepted=False,
                status="max_segments_reached",
                session_id=sid,
                segment_count=len(entry.segments),
                embedding_dim=entry.embedding_dim,
                reason=f"Maximum enrollment segments ({entry.max_segments}) reached",
            )
        if not quality_ok:
            return EnrollmentSegmentResult(
                accepted=False,
                status="poor_quality",
                session_id=sid,
                segment_count=len(entry.segments),
                embedding_dim=entry.embedding_dim,
                reason=quality_reason or "Segment failed explicit quality check",
            )

        t0 = time.perf_counter()
        extraction_ms: float | None = None
        if samples is not None:
            if extractor is None:
                return EnrollmentSegmentResult(
                    accepted=False,
                    status="extractor_missing",
                    session_id=sid,
                    segment_count=len(entry.segments),
                    reason="Audio samples supplied without an embedding extractor",
                )
            ext: ExtractionResult = extractor.extract_embedding(samples, sample_rate)
            extraction_ms = ext.inference_ms
            if ext.status != "ok" or ext.embedding is None:
                return EnrollmentSegmentResult(
                    accepted=False,
                    status=ext.status,
                    session_id=sid,
                    segment_count=len(entry.segments),
                    embedding_dim=entry.embedding_dim,
                    extraction_ms=extraction_ms,
                    reason=ext.reason or f"Extractor rejected segment ({ext.status})",
                )
            if ext.audio_validation is not None:
                v = ext.audio_validation
                qp = entry.quality_policy
                if v.duration_s < qp.min_duration_s:
                    return EnrollmentSegmentResult(
                        accepted=False,
                        status="poor_quality",
                        session_id=sid,
                        segment_count=len(entry.segments),
                        extraction_ms=extraction_ms,
                        reason=f"Enrollment segment duration {v.duration_s:.3f}s < {qp.min_duration_s:.3f}s",
                    )
                if v.active_speech_s < qp.min_active_speech_s:
                    return EnrollmentSegmentResult(
                        accepted=False,
                        status="poor_quality",
                        session_id=sid,
                        segment_count=len(entry.segments),
                        extraction_ms=extraction_ms,
                        reason=f"Active speech {v.active_speech_s:.3f}s < {qp.min_active_speech_s:.3f}s",
                    )
                if v.rms < qp.min_rms:
                    return EnrollmentSegmentResult(
                        accepted=False,
                        status="poor_quality",
                        session_id=sid,
                        segment_count=len(entry.segments),
                        extraction_ms=extraction_ms,
                        reason=f"Segment RMS {v.rms:.5f} < {qp.min_rms:.5f}",
                    )
                if v.clip_ratio > qp.max_clip_ratio:
                    return EnrollmentSegmentResult(
                        accepted=False,
                        status="poor_quality",
                        session_id=sid,
                        segment_count=len(entry.segments),
                        extraction_ms=extraction_ms,
                        reason=f"Clipped ratio {v.clip_ratio:.4f} > {qp.max_clip_ratio:.4f}",
                    )
            candidate_raw = ext.embedding
        elif embedding is not None:
            candidate_raw = embedding
        else:
            return EnrollmentSegmentResult(
                accepted=False,
                status="empty_input",
                session_id=sid,
                segment_count=len(entry.segments),
                reason="Provide either audio samples or a test embedding",
            )

        try:
            normalized = list(
                l2_normalize(candidate_raw, expected_dim=entry.embedding_dim, name="enrollment_segment")
            )
        except ValueError as exc:
            return EnrollmentSegmentResult(
                accepted=False,
                status="invalid_embedding",
                session_id=sid,
                segment_count=len(entry.segments),
                embedding_dim=entry.embedding_dim,
                extraction_ms=extraction_ms,
                reason=str(exc),
            )

        if entry.embedding_dim is None:
            entry.embedding_dim = len(normalized)

        sims = [cosine_similarity(normalized, prev) for prev in entry.segments]
        min_sim = min(sims) if sims else 1.0
        mean_sim = (sum(sims) / len(sims)) if sims else 1.0
        if sims and min_sim < entry.min_consistency:
            return EnrollmentSegmentResult(
                accepted=False,
                status="inconsistent_segment",
                session_id=sid,
                segment_count=len(entry.segments),
                embedding_dim=entry.embedding_dim,
                consistency_min=min_sim,
                consistency_mean=mean_sim,
                extraction_ms=extraction_ms,
                reason=(
                    f"Segment consistency {min_sim:.4f} is below required "
                    f"threshold {entry.min_consistency:.4f}"
                ),
            )

        entry.segments.append(normalized)
        proc_ms = extraction_ms if extraction_ms is not None else (time.perf_counter() - t0) * 1000.0
        entry.processing_ms_accum += proc_ms
        return EnrollmentSegmentResult(
            accepted=True,
            status="accepted",
            session_id=sid,
            segment_count=len(entry.segments),
            embedding_dim=entry.embedding_dim,
            consistency_min=min_sim,
            consistency_mean=mean_sim,
            extraction_ms=extraction_ms,
        )

    def complete_enrollment(self, session_id: str) -> EnrollmentCompletionResult:
        """Aggregate consistent segments into one normalized RAM template and purge raw segments."""
        sid = self._validate_session_id(session_id)
        entry = self._sessions.get(sid)
        if entry is None or entry.state != STATE_ENROLLING:
            return EnrollmentCompletionResult(
                completed=False,
                status="enrollment_not_active",
                session_id=sid,
                segment_count=len(entry.segments) if entry else 0,
                reason="No active enrollment in progress for session",
            )
        count = len(entry.segments)
        if count < entry.min_segments:
            return EnrollmentCompletionResult(
                completed=False,
                status="insufficient_segments",
                session_id=sid,
                segment_count=count,
                embedding_dim=entry.embedding_dim,
                reason=f"Need at least {entry.min_segments} segments, got {count}",
            )

        t0 = time.perf_counter()
        pairwise: list[float] = []
        for i in range(count):
            for j in range(i + 1, count):
                pairwise.append(cosine_similarity(entry.segments[i], entry.segments[j]))
        min_pair = min(pairwise) if pairwise else 1.0
        mean_pair = (sum(pairwise) / len(pairwise)) if pairwise else 1.0
        if pairwise and min_pair < entry.min_consistency:
            return EnrollmentCompletionResult(
                completed=False,
                status="inconsistent_enrollment",
                session_id=sid,
                segment_count=count,
                embedding_dim=entry.embedding_dim,
                min_pairwise_consistency=min_pair,
                mean_pairwise_consistency=mean_pair,
                reason=f"Pairwise consistency {min_pair:.4f} < {entry.min_consistency:.4f}",
            )

        dim = len(entry.segments[0])
        centroid = [sum(seg[d] for seg in entry.segments) / count for d in range(dim)]
        try:
            template_vec = list(l2_normalize(centroid, expected_dim=dim, name="enrollment_centroid"))
        except ValueError as exc:
            return EnrollmentCompletionResult(
                completed=False,
                status="invalid_template",
                session_id=sid,
                segment_count=count,
                embedding_dim=dim,
                reason=str(exc),
            )

        now = time.perf_counter()
        build_ms = (now - t0) * 1000.0
        total_proc_ms = entry.processing_ms_accum + build_ms
        wall_ms = (now - entry.started_at_monotonic) * 1000.0 if entry.started_at_monotonic is not None else total_proc_ms

        # Retain only the single temporary normalized template; wipe segment vectors immediately.
        entry.zeroize_segments()
        entry.template = TemporarySpeakerTemplate(
            session_id=sid,
            vector=template_vec,
            segment_count=count,
            min_pairwise_consistency=min_pair,
            created_at_monotonic=now,
        )
        entry.state = STATE_ENROLLED
        return EnrollmentCompletionResult(
            completed=True,
            status=STATE_ENROLLED,
            session_id=sid,
            segment_count=count,
            embedding_dim=dim,
            min_pairwise_consistency=min_pair,
            mean_pairwise_consistency=mean_pair,
            enrollment_latency_ms=wall_ms,
            processing_latency_ms=total_proc_ms,
        )

    def reset_enrollment(self, session_id: str) -> dict[str, Any]:
        """Reset pending enrollment segments and clear any existing template for a session."""
        sid = self._validate_session_id(session_id)
        entry = self._sessions.get(sid)
        if entry is None:
            return {"session_id": sid, "reset": False, "state": STATE_IDLE}
        entry.zeroize_all()
        entry.state = STATE_IDLE
        return {"session_id": sid, "reset": True, "state": STATE_IDLE}

    def delete_template(self, session_id: str, *, reason: str = "explicit_delete") -> dict[str, Any]:
        """Delete and zeroize any temporary template and draft segments for a session."""
        sid = self._validate_session_id(session_id)
        entry = self._sessions.pop(sid, None)
        if entry is None:
            return {"session_id": sid, "deleted": False, "reason": reason, "state": STATE_DELETED}
        had_template = entry.template is not None and not entry.template.is_deleted
        entry.zeroize_all()
        entry.state = STATE_DELETED
        return {"session_id": sid, "deleted": had_template, "reason": reason, "state": STATE_DELETED}

    def cleanup_session(self, session_id: str, *, reason: str = "session_cleanup") -> dict[str, Any]:
        """Remove all RAM enrollment state for a session."""
        return self.delete_template(session_id, reason=reason)

    def on_disconnect(self, session_id: str) -> dict[str, Any]:
        """Delete temporary voice state immediately when a session disconnects."""
        return self.delete_template(session_id, reason="disconnect")

    def on_stop(self, session_id: str | None = None) -> dict[str, Any]:
        """Delete RAM voice state on experiment/session stop."""
        if session_id is not None:
            return self.delete_template(session_id, reason="stop")
        cleared = []
        for sid in list(self._sessions.keys()):
            cleared.append(self.delete_template(sid, reason="stop"))
        return {"stopped": True, "cleared_sessions": len(cleared)}
