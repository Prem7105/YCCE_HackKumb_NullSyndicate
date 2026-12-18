"""Lazy ECAPA-TDNN speaker embedding extractor adapter for noisy classroom research.

Model source: https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb
Pinned revision verified against Hugging Face API:
0f99f2d0ebe89ac095bcc5903c4dd8f72b367286 (Apache-2.0).

Optional dependencies (torch, torchaudio, speechbrain, numpy) are imported
lazily inside runtime methods so missing ML libraries never affect import
or dependency-free self-tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
import threading
import time
from typing import Any, Protocol

from ._math import l2_normalize, linear_percentile, vector_norm

MODEL_SOURCE = "speechbrain/spkrec-ecapa-voxceleb"
MODEL_REVISION = "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286"
MODEL_LICENSE = "Apache-2.0"
MODEL_URL = "https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb"
NATIVE_SAMPLE_RATE = 16_000


class EmbeddingExtractorProtocol(Protocol):
    """Protocol implemented by real and synthetic test extractors."""

    @property
    def is_ready(self) -> bool: ...

    @property
    def status(self) -> str: ...

    @property
    def unavailable_reason(self) -> str | None: ...

    @property
    def embedding_dim(self) -> int | None: ...

    def extract_embedding(self, samples: Any, sample_rate: int) -> "ExtractionResult": ...


@dataclass(frozen=True)
class ExtractorConfig:
    """Configuration for preprocessing and ECAPA-TDNN inference."""

    source: str = MODEL_SOURCE
    revision: str = MODEL_REVISION
    sample_rate: int = NATIVE_SAMPLE_RATE
    device: str = "auto"
    cache_dir: str | Path | None = None
    min_duration_s: float = 0.5
    max_duration_s: float = 30.0
    min_active_speech_s: float = 0.35
    silence_rms_threshold: float = 1e-4
    active_frame_rms_threshold: float = 0.003
    frame_duration_s: float = 0.025
    clip_threshold: float = 0.999
    max_clip_ratio: float = 0.05
    allow_resample: bool = True
    local_files_only: bool = False


@dataclass(frozen=True)
class AudioValidationResult:
    """Result of validating and normalizing an input audio waveform."""

    valid: bool
    status: str
    reason: str | None
    sample_rate: int
    original_sample_rate: int | None
    num_samples: int
    duration_s: float
    active_speech_s: float
    rms: float
    peak: float
    clip_ratio: float
    channels_collapsed: int = 1


@dataclass(frozen=True)
class ExtractionResult:
    """Result of speaker embedding extraction."""

    status: str
    embedding: tuple[float, ...] | None = None
    embedding_dim: int | None = None
    norm_before_normalization: float | None = None
    audio_validation: AudioValidationResult | None = None
    device: str | None = None
    inference_ms: float | None = None
    cold_start_ms: float | None = None
    model_source: str = MODEL_SOURCE
    model_revision: str = MODEL_REVISION
    reason: str | None = None


def _is_inside_git_repo(path: Path) -> bool:
    resolved = path.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return True
    return False


def resolve_cache_dir(cache_dir: str | Path | None = None) -> Path:
    """Resolve model cache directory and ensure it stays outside any Git checkout."""
    if cache_dir is not None:
        resolved = Path(cache_dir).expanduser().resolve()
    else:
        env_dir = os.environ.get("AAROH_SPEAKER_CACHE_DIR")
        if env_dir:
            resolved = Path(env_dir).expanduser().resolve()
        else:
            resolved = (Path.home() / ".cache" / "aaroh_classroom_audio" / "speechbrain").resolve()
    if _is_inside_git_repo(resolved):
        raise ValueError(f"Model cache directory must stay outside Git repositories: {resolved}")
    return resolved


def _is_int16_dtype(samples: Any) -> bool:
    dtype = getattr(samples, "dtype", None)
    if dtype is None:
        return False
    return str(dtype).lower() in {"int16", "torch.int16", "i2", "<i2", ">i2"}


def _to_mono_float_samples(samples: Any) -> tuple[list[float], int]:
    """Convert 1D/2D waveform sequences/arrays/tensors into mono float samples in [-1, 1]."""
    if samples is None or isinstance(samples, (str, bytes, bytearray, dict)):
        raise ValueError("Audio samples must be a 1D or 2D numeric waveform")
    is_int16 = _is_int16_dtype(samples)
    raw = samples
    if hasattr(raw, "detach") and callable(raw.detach):
        raw = raw.detach()
    if hasattr(raw, "cpu") and callable(raw.cpu):
        raw = raw.cpu()
    if hasattr(raw, "tolist") and callable(raw.tolist):
        raw = raw.tolist()
    if not isinstance(raw, (list, tuple)):
        try:
            raw = list(raw)
        except TypeError as exc:
            raise ValueError("Audio samples must be iterable") from exc

    if not raw:
        return [], 1

    first = raw[0]
    if isinstance(first, (list, tuple)):
        # 2D waveform: accept either (channels, samples) or (samples, channels)
        rows = len(raw)
        if rows == 0:
            return [], 1
        cols = len(first)
        for row in raw:
            if not isinstance(row, (list, tuple)) or len(row) != cols:
                raise ValueError("2D audio waveform must be rectangular")
            if cols and isinstance(row[0], (list, tuple)):
                raise ValueError("Audio waveform cannot exceed 2 dimensions")
        if cols == 0:
            return [], rows
        if rows <= 8 and cols > rows:
            channels = rows
            num_samples = cols
            mono = [0.0] * num_samples
            for ch in range(channels):
                for idx in range(num_samples):
                    val = _coerce_sample(raw[ch][idx], is_int16=is_int16)
                    mono[idx] += val
            inv = 1.0 / channels
            return [v * inv for v in mono], channels
        if cols <= 8 and rows >= cols:
            channels = cols
            num_samples = rows
            mono = [0.0] * num_samples
            inv = 1.0 / channels
            for idx in range(num_samples):
                acc = 0.0
                for ch in range(channels):
                    acc += _coerce_sample(raw[idx][ch], is_int16=is_int16)
                mono[idx] = acc * inv
            return mono, channels
        raise ValueError(f"Ambiguous or unsupported multichannel audio shape ({rows}, {cols})")

    mono = [_coerce_sample(item, is_int16=is_int16) for item in raw]
    return mono, 1


def _coerce_sample(item: Any, *, is_int16: bool) -> float:
    if isinstance(item, bool) or not isinstance(item, (int, float)):
        raise ValueError("Audio sample must be a real number")
    val = float(item)
    if not math.isfinite(val):
        raise ValueError("Audio contains non-finite sample (NaN or Inf)")
    if is_int16:
        return val / 32768.0
    if abs(val) > 1.05:
        raise ValueError(f"Float audio sample out of normalized range [-1, 1]: {val}")
    return val


def _resample_linear(mono: list[float], src_rate: int, dst_rate: int) -> list[float]:
    if src_rate == dst_rate or not mono:
        return mono
    dst_len = max(1, int(round(len(mono) * dst_rate / src_rate)))
    if len(mono) == 1:
        return [mono[0]] * dst_len
    scale = (len(mono) - 1) / max(1, dst_len - 1)
    out: list[float] = []
    for i in range(dst_len):
        pos = i * scale
        lo = int(math.floor(pos))
        hi = min(len(mono) - 1, lo + 1)
        frac = pos - lo
        out.append(mono[lo] * (1.0 - frac) + mono[hi] * frac)
    return out


def preprocess_audio(
    samples: Any,
    sample_rate: int,
    config: ExtractorConfig | None = None,
) -> tuple[list[float], AudioValidationResult]:
    """Validate, convert to mono, resample to model rate, and check speech quality."""
    cfg = config or ExtractorConfig()
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or sample_rate < 8000 or sample_rate > 192000:
        return [], AudioValidationResult(
            valid=False,
            status="invalid_sample_rate",
            reason=f"Unsupported or invalid sample_rate: {sample_rate!r}",
            sample_rate=cfg.sample_rate,
            original_sample_rate=sample_rate if isinstance(sample_rate, int) else None,
            num_samples=0,
            duration_s=0.0,
            active_speech_s=0.0,
            rms=0.0,
            peak=0.0,
            clip_ratio=0.0,
        )

    try:
        mono, channels = _to_mono_float_samples(samples)
    except ValueError as exc:
        return [], AudioValidationResult(
            valid=False,
            status="invalid_sample",
            reason=str(exc),
            sample_rate=cfg.sample_rate,
            original_sample_rate=sample_rate,
            num_samples=0,
            duration_s=0.0,
            active_speech_s=0.0,
            rms=0.0,
            peak=0.0,
            clip_ratio=0.0,
        )

    if not mono:
        return [], AudioValidationResult(
            valid=False,
            status="empty_input",
            reason="Audio waveform is empty",
            sample_rate=cfg.sample_rate,
            original_sample_rate=sample_rate,
            num_samples=0,
            duration_s=0.0,
            active_speech_s=0.0,
            rms=0.0,
            peak=0.0,
            clip_ratio=0.0,
            channels_collapsed=channels,
        )

    if sample_rate != cfg.sample_rate:
        if not cfg.allow_resample:
            return [], AudioValidationResult(
                valid=False,
                status="invalid_sample_rate",
                reason=f"Expected {cfg.sample_rate} Hz audio, got {sample_rate} Hz",
                sample_rate=cfg.sample_rate,
                original_sample_rate=sample_rate,
                num_samples=len(mono),
                duration_s=len(mono) / sample_rate,
                active_speech_s=0.0,
                rms=0.0,
                peak=0.0,
                clip_ratio=0.0,
                channels_collapsed=channels,
            )
        mono = _resample_waveform(mono, sample_rate, cfg.sample_rate)

    num_samples = len(mono)
    duration_s = num_samples / cfg.sample_rate
    rms = math.sqrt(math.fsum(x * x for x in mono) / num_samples)
    peak = max(abs(x) for x in mono)
    clipped = sum(1 for x in mono if abs(x) >= cfg.clip_threshold)
    clip_ratio = clipped / num_samples

    frame_len = max(1, int(round(cfg.sample_rate * cfg.frame_duration_s)))
    active_thresh = max(cfg.active_frame_rms_threshold, cfg.silence_rms_threshold)
    active_samples = 0
    for start in range(0, num_samples, frame_len):
        chunk = mono[start : start + frame_len]
        frame_rms = math.sqrt(math.fsum(x * x for x in chunk) / len(chunk))
        if frame_rms >= active_thresh:
            active_samples += len(chunk)
    active_speech_s = active_samples / cfg.sample_rate

    def _reject(status: str, reason: str) -> tuple[list[float], AudioValidationResult]:
        return [], AudioValidationResult(
            valid=False,
            status=status,
            reason=reason,
            sample_rate=cfg.sample_rate,
            original_sample_rate=sample_rate,
            num_samples=num_samples,
            duration_s=duration_s,
            active_speech_s=active_speech_s,
            rms=rms,
            peak=peak,
            clip_ratio=clip_ratio,
            channels_collapsed=channels,
        )

    if duration_s < cfg.min_duration_s:
        return _reject(
            "insufficient_speech",
            f"Audio duration {duration_s:.3f}s is below minimum {cfg.min_duration_s:.3f}s",
        )
    if duration_s > cfg.max_duration_s:
        return _reject(
            "excessive_duration",
            f"Audio duration {duration_s:.3f}s exceeds maximum {cfg.max_duration_s:.3f}s",
        )
    if rms < cfg.silence_rms_threshold or peak < cfg.silence_rms_threshold:
        return _reject(
            "silence",
            f"Audio RMS {rms:.6f} is below silence floor {cfg.silence_rms_threshold:.6f}",
        )
    if active_speech_s < cfg.min_active_speech_s:
        return _reject(
            "insufficient_speech",
            f"Active speech duration {active_speech_s:.3f}s is below minimum {cfg.min_active_speech_s:.3f}s",
        )
    if clip_ratio > cfg.max_clip_ratio:
        return _reject(
            "excessive_clipping",
            f"Clipped sample ratio {clip_ratio:.4f} exceeds maximum {cfg.max_clip_ratio:.4f}",
        )

    return mono, AudioValidationResult(
        valid=True,
        status="ok",
        reason=None,
        sample_rate=cfg.sample_rate,
        original_sample_rate=sample_rate,
        num_samples=num_samples,
        duration_s=duration_s,
        active_speech_s=active_speech_s,
        rms=rms,
        peak=peak,
        clip_ratio=clip_ratio,
        channels_collapsed=channels,
    )


def _resample_waveform(mono: list[float], src_rate: int, dst_rate: int) -> list[float]:
    """Resample deterministically with torchaudio when available, else linear fallback."""
    if src_rate == dst_rate:
        return mono
    try:
        import torch
        import torchaudio

        tensor = torch.tensor(mono, dtype=torch.float32).unsqueeze(0)
        resampled = torchaudio.functional.resample(tensor, src_rate, dst_rate)
        return [float(x) for x in resampled.squeeze(0).tolist()]
    except Exception:
        return _resample_linear(mono, src_rate, dst_rate)


class ECAPAEmbeddingExtractor:
    """Lazy-loaded adapter around speechbrain/spkrec-ecapa-voxceleb."""

    def __init__(self, config: ExtractorConfig | None = None) -> None:
        self.config = config or ExtractorConfig()
        self._lock = threading.Lock()
        self._classifier: Any = None
        self._torch: Any = None
        self._device: str | None = None
        self._device_name: str | None = None
        self._status: str = "unloaded"
        self._unavailable_reason: str | None = None
        self._embedding_dim: int | None = None
        self._cold_start_ms: float | None = None
        self._warm_latencies_ms: list[float] = []
        self._load_calls: int = 0

    @property
    def is_ready(self) -> bool:
        return self._status == "ready" and self._classifier is not None

    @property
    def status(self) -> str:
        return self._status

    @property
    def unavailable_reason(self) -> str | None:
        return self._unavailable_reason

    @property
    def embedding_dim(self) -> int | None:
        return self._embedding_dim

    @property
    def device(self) -> str | None:
        return self._device

    @property
    def device_name(self) -> str | None:
        return self._device_name

    @property
    def cold_start_ms(self) -> float | None:
        return self._cold_start_ms

    @property
    def warm_latencies_ms(self) -> tuple[float, ...]:
        return tuple(self._warm_latencies_ms)

    @property
    def load_calls(self) -> int:
        return self._load_calls

    def runtime_summary(self) -> dict[str, Any]:
        """Return non-sensitive extractor status and latency diagnostics."""
        return {
            "status": self._status,
            "ready": self.is_ready,
            "model_source": self.config.source,
            "model_revision": self.config.revision,
            "model_license": MODEL_LICENSE,
            "sample_rate": self.config.sample_rate,
            "device": self._device,
            "device_name": self._device_name,
            "embedding_dim": self._embedding_dim,
            "cold_start_ms": self._cold_start_ms,
            "warm_count": len(self._warm_latencies_ms),
            "warm_p50_ms": linear_percentile(self._warm_latencies_ms, 50.0),
            "warm_p95_ms": linear_percentile(self._warm_latencies_ms, 95.0),
            "load_calls": self._load_calls,
            "unavailable_reason": self._unavailable_reason,
        }

    def ensure_loaded(self) -> bool:
        """Load the pretrained ECAPA-TDNN model once and verify its embedding dimension."""
        if self._status == "ready" and self._classifier is not None:
            return True
        if self._status == "unavailable":
            return False

        with self._lock:
            if self._status == "ready" and self._classifier is not None:
                return True
            if self._status == "unavailable":
                return False

            try:
                cache_dir = resolve_cache_dir(self.config.cache_dir)
                cache_dir.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                self._mark_unavailable(f"Invalid external cache directory: {exc}")
                return False

            try:
                import torch
                from speechbrain.inference.speaker import EncoderClassifier
                from speechbrain.utils.fetching import FetchConfig, LocalStrategy
            except Exception as exc:
                self._mark_unavailable(f"Required ML packages unavailable ({type(exc).__name__}: {exc})")
                return False

            try:
                device, device_name = self._resolve_device(torch)
            except Exception as exc:
                self._mark_unavailable(str(exc))
                return False

            try:
                start = time.perf_counter()
                hf_cache = cache_dir / "hf_hub"
                hf_cache.mkdir(parents=True, exist_ok=True)
                fetch_cfg = FetchConfig(
                    revision=self.config.revision or None,
                    allow_network=not self.config.local_files_only,
                    huggingface_cache_dir=str(hf_cache),
                )
                classifier = EncoderClassifier.from_hparams(
                    source=self.config.source,
                    savedir=str(cache_dir / "savedir"),
                    local_strategy=LocalStrategy.COPY,
                    fetch_config=fetch_cfg,
                    run_opts={"device": device},
                )

                classifier.eval()
                # Probe actual embedding dimension with a deterministic dummy 1s signal.
                probe = torch.zeros((1, self.config.sample_rate), dtype=torch.float32, device=device)
                probe[:, ::100] = 0.05
                with torch.inference_mode():
                    out = classifier.encode_batch(probe)
                if device.startswith("cuda") and torch.cuda.is_available():
                    torch.cuda.synchronize()
                elapsed_ms = (time.perf_counter() - start) * 1000.0

                vec = out.squeeze().detach().cpu().tolist()
                if not isinstance(vec, list) or not vec:
                    raise ValueError(f"Unexpected ECAPA probe output shape: {tuple(out.shape)}")
                for val in vec:
                    if not math.isfinite(float(val)):
                        raise ValueError("ECAPA warmup probe produced non-finite embedding value")

                self._torch = torch
                self._classifier = classifier
                self._device = device
                self._device_name = device_name
                self._embedding_dim = len(vec)
                self._cold_start_ms = elapsed_ms
                self._load_calls += 1
                self._status = "ready"
                self._unavailable_reason = None
                return True
            except Exception as exc:
                self._mark_unavailable(f"Failed to load {self.config.source}: {type(exc).__name__}: {exc}")
                return False

    def _resolve_device(self, torch_mod: Any) -> tuple[str, str]:
        req = self.config.device.lower().strip()
        if req == "auto":
            if torch_mod.cuda.is_available():
                return "cuda:0", torch_mod.cuda.get_device_name(0)
            return "cpu", "cpu"
        if req in ("cuda", "cuda:0"):
            if not torch_mod.cuda.is_available():
                raise RuntimeError("CUDA requested but torch.cuda.is_available() is False")
            return "cuda:0", torch_mod.cuda.get_device_name(0)
        if req == "cpu":
            return "cpu", "cpu"
        raise ValueError(f"Unsupported device option: {self.config.device!r}")

    def _mark_unavailable(self, reason: str) -> None:
        self._classifier = None
        self._status = "unavailable"
        self._unavailable_reason = reason

    def extract_embedding(self, samples: Any, sample_rate: int) -> ExtractionResult:
        """Validate audio, run ECAPA-TDNN inference if ready, and return normalized embedding."""
        mono, validation = preprocess_audio(samples, sample_rate, self.config)
        if not validation.valid:
            return ExtractionResult(
                status=validation.status,
                audio_validation=validation,
                device=self._device,
                model_source=self.config.source,
                model_revision=self.config.revision,
                reason=validation.reason,
            )

        if not self.ensure_loaded():
            return ExtractionResult(
                status="model_unavailable",
                audio_validation=validation,
                device=self._device,
                model_source=self.config.source,
                model_revision=self.config.revision,
                reason=self._unavailable_reason or "Speaker model is unavailable",
            )

        torch = self._torch
        assert torch is not None and self._classifier is not None
        try:
            tensor = torch.tensor(mono, dtype=torch.float32, device=self._device).unsqueeze(0)
            if self._device and self._device.startswith("cuda") and torch.cuda.is_available():
                torch.cuda.synchronize()
            start = time.perf_counter()
            with torch.inference_mode():
                raw_out = self._classifier.encode_batch(tensor)
            if self._device and self._device.startswith("cuda") and torch.cuda.is_available():
                torch.cuda.synchronize()
            inference_ms = (time.perf_counter() - start) * 1000.0

            squeezed = raw_out.squeeze().detach().cpu().tolist()
            raw_vec = [float(v) for v in squeezed] if isinstance(squeezed, list) else [float(squeezed)]
            norm_before = vector_norm(raw_vec)
            normalized = l2_normalize(raw_vec, expected_dim=self._embedding_dim, name="ecapa_embedding")
            self._warm_latencies_ms.append(inference_ms)
            return ExtractionResult(
                status="ok",
                embedding=normalized,
                embedding_dim=len(normalized),
                norm_before_normalization=norm_before,
                audio_validation=validation,
                device=self._device,
                inference_ms=inference_ms,
                cold_start_ms=self._cold_start_ms,
                model_source=self.config.source,
                model_revision=self.config.revision,
            )
        except Exception as exc:
            return ExtractionResult(
                status="invalid_embedding",
                audio_validation=validation,
                device=self._device,
                model_source=self.config.source,
                model_revision=self.config.revision,
                reason=f"Embedding extraction failed: {type(exc).__name__}: {exc}",
            )
