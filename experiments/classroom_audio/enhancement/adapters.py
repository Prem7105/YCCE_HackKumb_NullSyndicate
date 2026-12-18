"""Offline audio enhancement adapters for Aaroh ED-02 noise suppression benchmarking.

Supports:
- PassthroughBaselineAdapter (unchanged 16 kHz PCM16 baseline)
- RNNoiseAdapter (pyrnnoise / xiph rnnoise 48 kHz 10 ms frame denoiser + soxr resampling)
- MetricGANPlusAdapter (speechbrain/metricgan-plus-voicebank 16 kHz offline comparator)
- DeepFilterNetAdapter (optional adapter reporting explicit unavailable status when absent)

All optional ML/DSP dependencies are lazy-loaded inside ensure_loaded() so missing
packages never break imports, baseline execution, or Phase 1 ECAPA verification.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
import tracemalloc
from typing import Any, Protocol

from speaker.extractor import NATIVE_SAMPLE_RATE, resolve_cache_dir

METRICGAN_SOURCE = "speechbrain/metricgan-plus-voicebank"
METRICGAN_REVISION = "a196ce26b3bdace6fa1d819017584bdbcce462a8"
METRICGAN_LICENSE = "Apache-2.0"

RNNOISE_NATIVE_RATE = 48_000
RNNOISE_FRAME_SAMPLES = 480
RNNOISE_ALGORITHMIC_DELAY_MS = 20.0  # 10 ms analysis frame + 10 ms MDCT overlap-add window

DEEPFILTER_NATIVE_RATE = 48_000
DEEPFILTER_LICENSE = "MIT"


class EnhancementAdapterProtocol(Protocol):
    """Protocol implemented by baseline, real, and test enhancement adapters."""

    @property
    def name(self) -> str: ...

    @property
    def is_ready(self) -> bool: ...

    @property
    def status(self) -> str: ...

    @property
    def unavailable_reason(self) -> str | None: ...

    def ensure_loaded(self) -> bool: ...

    def enhance(self, samples: Any, sample_rate: int = NATIVE_SAMPLE_RATE) -> "EnhancementResult": ...


@dataclass(frozen=True)
class EnhancementResult:
    """Result of running an enhancement adapter on one mono waveform."""

    status: str
    adapter_name: str
    samples: tuple[float, ...] | None = None
    sample_rate: int = NATIVE_SAMPLE_RATE
    native_sample_rate: int = NATIVE_SAMPLE_RATE
    input_num_samples: int = 0
    output_num_samples: int = 0
    duration_consistent: bool = False
    cold_start_ms: float | None = None
    processing_ms: float | None = None
    inference_ms: float | None = None
    resampling_ms: float | None = None
    algorithmic_delay_ms: float | None = None
    peak_memory_mb: float | None = None
    clipped_samples: int = 0
    overflow_samples: int = 0
    max_abs: float | None = None
    device: str | None = None
    model_license: str = "unknown"
    model_revision: str | None = None
    peak_normalized_output: bool = False
    reason: str | None = None


def _is_int16_dtype(samples: Any) -> bool:
    dtype = getattr(samples, "dtype", None)
    if dtype is None:
        return False
    return str(dtype).lower() in {"int16", "torch.int16", "i2", "<i2", ">i2"}


def _coerce_mono_wave(samples: Any, sample_rate: int) -> list[float]:
    """Validate sample_rate and coerce 1D/2D waveform into finite mono floats in [-1.05, 1.05]."""
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or sample_rate < 8000 or sample_rate > 192000:
        raise ValueError(f"Invalid sample_rate: {sample_rate!r}")
    if samples is None or isinstance(samples, (str, bytes, bytearray, dict)):
        raise ValueError("samples must be a 1D or 2D numeric waveform")
    is_int16 = _is_int16_dtype(samples)
    raw = samples
    if hasattr(raw, "detach") and callable(raw.detach):
        raw = raw.detach()
    if hasattr(raw, "cpu") and callable(raw.cpu):
        raw = raw.cpu()
    if hasattr(raw, "tolist") and callable(raw.tolist):
        raw = raw.tolist()
    if not isinstance(raw, (list, tuple)):
        raw = list(raw)
    if not raw:
        raise ValueError("Audio waveform is empty")

    def _conv(v: Any) -> float:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("Audio sample must be a real number")
        f = float(v)
        if not math.isfinite(f):
            raise ValueError("Audio contains non-finite value (NaN or Inf)")
        if is_int16:
            return f / 32768.0
        if abs(f) > 1.05:
            raise ValueError(f"Float audio sample out of [-1, 1] range: {f}")
        return f

    if isinstance(raw[0], (list, tuple)):
        rows = len(raw)
        cols = len(raw[0])
        if cols == 0:
            raise ValueError("Audio waveform is empty")
        for row in raw:
            if not isinstance(row, (list, tuple)) or len(row) != cols:
                raise ValueError("2D audio waveform must be rectangular")
            if isinstance(row[0], (list, tuple)):
                raise ValueError("Audio waveform cannot exceed 2 dimensions")
        if rows <= 8 and cols > rows:
            inv = 1.0 / rows
            return [sum(_conv(raw[ch][i]) for ch in range(rows)) * inv for i in range(cols)]
        if cols <= 8 and rows >= cols:
            inv = 1.0 / cols
            return [sum(_conv(raw[i][ch]) for ch in range(cols)) * inv for i in range(rows)]
        raise ValueError(f"Unsupported multichannel shape ({rows}, {cols})")

    return [_conv(x) for x in raw]


def _resample_linear(mono: list[float], src_rate: int, dst_rate: int) -> list[float]:
    if src_rate == dst_rate or not mono:
        return list(mono)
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


def resample_audio(mono: list[float], src_rate: int, dst_rate: int) -> tuple[list[float], str]:
    """Resample mono float audio using soxr if installed, else torchaudio, else linear."""
    if src_rate == dst_rate:
        return list(mono), "identity"
    try:
        import numpy as np
        import soxr

        arr = np.asarray(mono, dtype=np.float32)
        res = soxr.resample(arr, src_rate, dst_rate, quality="HQ")
        return [float(x) for x in res.tolist()], "soxr_hq"
    except ImportError:
        pass
    try:
        import torch
        import torchaudio

        tensor = torch.tensor(mono, dtype=torch.float32).unsqueeze(0)
        res = torchaudio.functional.resample(tensor, src_rate, dst_rate)
        return [float(x) for x in res.squeeze(0).tolist()], "torchaudio"
    except ImportError:
        return _resample_linear(mono, src_rate, dst_rate), "linear_fallback"


def _inspect_output_wave(samples: Any) -> tuple[bool, int, int, float]:
    """Check finiteness, near-full-scale clipping (>=0.999), overflow (>1.0), and max_abs."""
    if len(samples) == 0:
        return False, 0, 0, 0.0
    try:
        import numpy as np

        arr = np.asarray(samples, dtype=np.float64)
        if not bool(np.all(np.isfinite(arr))):
            return False, 0, 0, 0.0
        abs_arr = np.abs(arr)
        return (
            True,
            int(np.count_nonzero(abs_arr >= 0.999)),
            int(np.count_nonzero(abs_arr > 1.0)),
            float(np.max(abs_arr)),
        )
    except ImportError:
        clipped = 0
        overflow = 0
        max_abs = 0.0
        for x in samples:
            if not math.isfinite(x):
                return False, clipped, overflow, max_abs
            ax = abs(x)
            if ax > max_abs:
                max_abs = ax
            if ax >= 0.999:
                clipped += 1
            if ax > 1.0:
                overflow += 1
        return True, clipped, overflow, max_abs


def _match_length(samples: Any, target_len: int) -> tuple[float, ...]:
    vals = samples.tolist() if hasattr(samples, "tolist") else list(samples)
    if len(vals) == target_len:
        return tuple(vals)
    if len(vals) > target_len:
        return tuple(vals[:target_len])
    return tuple(vals) + (0.0,) * (target_len - len(vals))


class PassthroughBaselineAdapter:
    """Identity baseline preserving 16 kHz mono PCM16 semantics without denoising."""

    name = "baseline_passthrough"
    native_sample_rate = NATIVE_SAMPLE_RATE
    model_license = "N/A (identity baseline)"
    model_revision = None

    def __init__(self, target_sample_rate: int = NATIVE_SAMPLE_RATE) -> None:
        self.target_sample_rate = target_sample_rate
        self._status = "ready"

    @property
    def is_ready(self) -> bool:
        return True

    @property
    def status(self) -> str:
        return self._status

    @property
    def unavailable_reason(self) -> str | None:
        return None

    def ensure_loaded(self) -> bool:
        return True

    def enhance(self, samples: Any, sample_rate: int = NATIVE_SAMPLE_RATE) -> EnhancementResult:
        t0 = time.perf_counter()
        try:
            mono = _coerce_mono_wave(samples, sample_rate)
        except ValueError as exc:
            code = "invalid_sample_rate" if "sample_rate" in str(exc) else "invalid_input"
            return EnhancementResult(
                status=code,
                adapter_name=self.name,
                sample_rate=self.target_sample_rate,
                native_sample_rate=self.native_sample_rate,
                model_license=self.model_license,
                reason=str(exc),
            )

        resamp_ms = 0.0
        out = mono
        if sample_rate != self.target_sample_rate:
            tr0 = time.perf_counter()
            out, _ = resample_audio(mono, sample_rate, self.target_sample_rate)
            resamp_ms = (time.perf_counter() - tr0) * 1000.0
        total_ms = (time.perf_counter() - t0) * 1000.0
        finite_ok, clipped, overflow, max_abs = _inspect_output_wave(out)
        if not finite_ok:
            return EnhancementResult(
                status="invalid_output",
                adapter_name=self.name,
                sample_rate=self.target_sample_rate,
                native_sample_rate=self.native_sample_rate,
                input_num_samples=len(mono),
                model_license=self.model_license,
                reason="Non-finite output samples",
            )
        expected_out = len(mono) if sample_rate == self.target_sample_rate else len(out)
        return EnhancementResult(
            status="ok",
            adapter_name=self.name,
            samples=tuple(out),
            sample_rate=self.target_sample_rate,
            native_sample_rate=self.native_sample_rate,
            input_num_samples=len(mono),
            output_num_samples=len(out),
            duration_consistent=(len(out) == expected_out),
            cold_start_ms=0.0,
            processing_ms=total_ms,
            inference_ms=0.0,
            resampling_ms=resamp_ms,
            algorithmic_delay_ms=0.0,
            peak_memory_mb=0.0,
            clipped_samples=clipped,
            overflow_samples=overflow,
            max_abs=max_abs,
            device="cpu",
            model_license=self.model_license,
        )


class RNNoiseAdapter:
    """Real RNNoise C-library adapter with explicit 48 kHz resampling and 10 ms framing."""

    name = "rnnoise"
    native_sample_rate = RNNOISE_NATIVE_RATE
    model_license = "Apache-2.0 (pyrnnoise) / BSD-3-Clause (xiph/rnnoise)"
    model_revision = "pyrnnoise==0.4.6"

    def __init__(self, *, device: str = "cpu") -> None:
        self.requested_device = device
        self._lock = threading.Lock()
        self._c_rnnoise: Any = None
        self._soxr: Any = None
        self._np: Any = None
        self._status = "unloaded"
        self._unavailable_reason: str | None = None
        self._cold_start_ms: float | None = None

    @property
    def is_ready(self) -> bool:
        return self._status == "ready" and self._c_rnnoise is not None

    @property
    def status(self) -> str:
        return self._status

    @property
    def unavailable_reason(self) -> str | None:
        return self._unavailable_reason

    def ensure_loaded(self) -> bool:
        if self._status == "ready" and self._c_rnnoise is not None:
            return True
        if self._status == "unavailable":
            return False

        with self._lock:
            if self._status == "ready" and self._c_rnnoise is not None:
                return True
            if self._status == "unavailable":
                return False

            req = self.requested_device.lower().strip()
            if req == "cuda":
                self._status = "unavailable"
                self._unavailable_reason = "RNNoise executes on CPU only; CUDA explicitly requested"
                return False
            if req not in ("auto", "cpu"):
                self._status = "unavailable"
                self._unavailable_reason = f"Unsupported device {self.requested_device!r}"
                return False

            t0 = time.perf_counter()
            try:
                import numpy as np
                from pyrnnoise import rnnoise as c_rnnoise
                import soxr

                state = c_rnnoise.create()
                try:
                    probe = np.zeros((1, c_rnnoise.FRAME_SIZE), dtype=np.int16)
                    c_rnnoise.process_frame([state], probe)
                finally:
                    c_rnnoise.destroy(state)
            except Exception as exc:
                self._status = "unavailable"
                self._unavailable_reason = f"RNNoise dependencies unavailable ({type(exc).__name__}: {exc})"
                return False

            self._c_rnnoise = c_rnnoise
            self._soxr = soxr
            self._np = np
            self._cold_start_ms = (time.perf_counter() - t0) * 1000.0
            self._status = "ready"
            self._unavailable_reason = None
            return True

    def enhance(self, samples: Any, sample_rate: int = NATIVE_SAMPLE_RATE) -> EnhancementResult:
        try:
            mono = _coerce_mono_wave(samples, sample_rate)
        except ValueError as exc:
            code = "invalid_sample_rate" if "sample_rate" in str(exc) else "invalid_input"
            return EnhancementResult(
                status=code,
                adapter_name=self.name,
                sample_rate=sample_rate if isinstance(sample_rate, int) else NATIVE_SAMPLE_RATE,
                native_sample_rate=self.native_sample_rate,
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason=str(exc),
            )

        if not self.ensure_loaded():
            return EnhancementResult(
                status="model_unavailable",
                adapter_name=self.name,
                sample_rate=sample_rate,
                native_sample_rate=self.native_sample_rate,
                input_num_samples=len(mono),
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason=self._unavailable_reason or "RNNoise is unavailable",
            )

        np = self._np
        soxr = self._soxr
        c_rnnoise = self._c_rnnoise

        trace_started = not tracemalloc.is_tracing()
        if trace_started:
            tracemalloc.start()
        else:
            tracemalloc.reset_peak()

        try:
            t_start = time.perf_counter()
            arr = np.asarray(mono, dtype=np.float32)

            resamp_ms = 0.0
            if sample_rate != RNNOISE_NATIVE_RATE:
                tr0 = time.perf_counter()
                up = soxr.resample(arr, sample_rate, RNNOISE_NATIVE_RATE, quality="HQ")
                resamp_ms += (time.perf_counter() - tr0) * 1000.0
            else:
                up = arr

            up_len = len(up)
            frame_sz = int(c_rnnoise.FRAME_SIZE)
            pad_len = (-up_len) % frame_sz
            if pad_len:
                up = np.pad(up, (0, pad_len))
            pcm48 = np.clip(np.rint(up * 32767.0), -32768, 32767).astype(np.int16)

            ti0 = time.perf_counter()
            state = c_rnnoise.create()
            chunks = []
            try:
                for idx in range(0, len(pcm48), frame_sz):
                    frame = pcm48[idx : idx + frame_sz][None, :]
                    denoised, _ = c_rnnoise.process_frame([state], frame)
                    chunks.append(denoised[0])
            finally:
                c_rnnoise.destroy(state)
            core_ms = (time.perf_counter() - ti0) * 1000.0

            out48 = np.concatenate(chunks).astype(np.float32) / 32767.0
            out48 = out48[:up_len]

            if sample_rate != RNNOISE_NATIVE_RATE:
                tr1 = time.perf_counter()
                down = soxr.resample(out48, RNNOISE_NATIVE_RATE, sample_rate, quality="HQ")
                resamp_ms += (time.perf_counter() - tr1) * 1000.0
                out_tuple = _match_length(down, len(mono))
            else:
                out_tuple = _match_length(out48, len(mono))

            total_ms = (time.perf_counter() - t_start) * 1000.0
            _, peak_bytes = tracemalloc.get_traced_memory()
        finally:
            if trace_started:
                tracemalloc.stop()

        finite_ok, clipped, overflow, max_abs = _inspect_output_wave(out_tuple)
        if not finite_ok:
            return EnhancementResult(
                status="invalid_output",
                adapter_name=self.name,
                sample_rate=sample_rate,
                native_sample_rate=self.native_sample_rate,
                input_num_samples=len(mono),
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason="RNNoise returned non-finite samples",
            )

        return EnhancementResult(
            status="ok",
            adapter_name=self.name,
            samples=out_tuple,
            sample_rate=sample_rate,
            native_sample_rate=self.native_sample_rate,
            input_num_samples=len(mono),
            output_num_samples=len(out_tuple),
            duration_consistent=(len(out_tuple) == len(mono)),
            cold_start_ms=self._cold_start_ms,
            processing_ms=total_ms,
            inference_ms=core_ms,
            resampling_ms=resamp_ms,
            algorithmic_delay_ms=RNNOISE_ALGORITHMIC_DELAY_MS,
            peak_memory_mb=peak_bytes / (1024.0 * 1024.0),
            clipped_samples=clipped,
            overflow_samples=overflow,
            max_abs=max_abs,
            device="cpu",
            model_license=self.model_license,
            model_revision=self.model_revision,
        )


class MetricGANPlusAdapter:
    """Optional offline comparator using speechbrain/metricgan-plus-voicebank (16 kHz)."""

    name = "metricgan_plus"
    native_sample_rate = NATIVE_SAMPLE_RATE
    model_license = METRICGAN_LICENSE
    model_revision = METRICGAN_REVISION

    def __init__(
        self,
        *,
        device: str = "auto",
        cache_dir: str | None = None,
        local_files_only: bool = False,
    ) -> None:
        self.requested_device = device
        self.cache_dir = cache_dir
        self.local_files_only = local_files_only
        self._lock = threading.Lock()
        self._model: Any = None
        self._torch: Any = None
        self._device: str | None = None
        self._device_name: str | None = None
        self._status = "unloaded"
        self._unavailable_reason: str | None = None
        self._cold_start_ms: float | None = None

    @property
    def is_ready(self) -> bool:
        return self._status == "ready" and self._model is not None

    @property
    def status(self) -> str:
        return self._status

    @property
    def unavailable_reason(self) -> str | None:
        return self._unavailable_reason

    @property
    def device(self) -> str | None:
        return self._device

    @property
    def device_name(self) -> str | None:
        return self._device_name

    def ensure_loaded(self) -> bool:
        if self._status == "ready" and self._model is not None:
            return True
        if self._status == "unavailable":
            return False

        with self._lock:
            if self._status == "ready" and self._model is not None:
                return True
            if self._status == "unavailable":
                return False

            try:
                base_cache = resolve_cache_dir(self.cache_dir)
                mg_dir = base_cache / "metricgan_plus"
                hf_dir = base_cache / "hf_hub"
                mg_dir.mkdir(parents=True, exist_ok=True)
                hf_dir.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                self._status = "unavailable"
                self._unavailable_reason = f"Invalid external cache directory: {exc}"
                return False

            try:
                import torch
                from speechbrain.inference.enhancement import SpectralMaskEnhancement
                from speechbrain.utils.fetching import FetchConfig, LocalStrategy
            except Exception as exc:
                self._status = "unavailable"
                self._unavailable_reason = f"Required ML packages unavailable ({type(exc).__name__}: {exc})"
                return False

            try:
                req = self.requested_device.lower().strip()
                if req == "auto":
                    if torch.cuda.is_available():
                        device, dev_name = "cuda:0", torch.cuda.get_device_name(0)
                    else:
                        device, dev_name = "cpu", "cpu"
                elif req in ("cuda", "cuda:0"):
                    if not torch.cuda.is_available():
                        raise RuntimeError("CUDA requested but torch.cuda.is_available() is False")
                    device, dev_name = "cuda:0", torch.cuda.get_device_name(0)
                elif req == "cpu":
                    device, dev_name = "cpu", "cpu"
                else:
                    raise ValueError(f"Unsupported device {self.requested_device!r}")
            except Exception as exc:
                self._status = "unavailable"
                self._unavailable_reason = str(exc)
                return False

            try:
                t0 = time.perf_counter()
                model = SpectralMaskEnhancement.from_hparams(
                    source=METRICGAN_SOURCE,
                    savedir=str(mg_dir),
                    local_strategy=LocalStrategy.COPY,
                    fetch_config=FetchConfig(
                        revision=METRICGAN_REVISION,
                        allow_network=not self.local_files_only,
                        huggingface_cache_dir=str(hf_dir),
                    ),
                    run_opts={"device": device},
                )
                model.eval()
                # Warmup 0.5s pass to initialize CUDA kernels / cuDNN LSTM.
                probe = torch.zeros((1, 8000), dtype=torch.float32, device=device)
                probe[:, ::80] = 0.05
                lens = torch.tensor([1.0], dtype=torch.float32, device=device)
                with torch.inference_mode():
                    _ = model.enhance_batch(probe, lengths=lens)
                if device.startswith("cuda") and torch.cuda.is_available():
                    torch.cuda.synchronize()
                cold_ms = (time.perf_counter() - t0) * 1000.0
            except Exception as exc:
                self._status = "unavailable"
                self._unavailable_reason = f"Failed to load {METRICGAN_SOURCE}: {type(exc).__name__}: {exc}"
                return False

            self._torch = torch
            self._model = model
            self._device = device
            self._device_name = dev_name
            self._cold_start_ms = cold_ms
            self._status = "ready"
            self._unavailable_reason = None
            return True

    def enhance(self, samples: Any, sample_rate: int = NATIVE_SAMPLE_RATE) -> EnhancementResult:
        try:
            mono = _coerce_mono_wave(samples, sample_rate)
        except ValueError as exc:
            code = "invalid_sample_rate" if "sample_rate" in str(exc) else "invalid_input"
            return EnhancementResult(
                status=code,
                adapter_name=self.name,
                sample_rate=sample_rate if isinstance(sample_rate, int) else NATIVE_SAMPLE_RATE,
                native_sample_rate=self.native_sample_rate,
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason=str(exc),
            )

        if not self.ensure_loaded():
            return EnhancementResult(
                status="model_unavailable",
                adapter_name=self.name,
                sample_rate=sample_rate,
                native_sample_rate=self.native_sample_rate,
                input_num_samples=len(mono),
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason=self._unavailable_reason or "MetricGAN+ unavailable",
            )

        torch = self._torch
        assert torch is not None and self._model is not None and self._device is not None

        t0 = time.perf_counter()
        resamp_ms = 0.0
        work = mono
        if sample_rate != self.native_sample_rate:
            tr0 = time.perf_counter()
            work, _ = resample_audio(mono, sample_rate, self.native_sample_rate)
            resamp_ms += (time.perf_counter() - tr0) * 1000.0

        use_cuda = self._device.startswith("cuda") and torch.cuda.is_available()
        trace_started = not tracemalloc.is_tracing()
        if trace_started:
            tracemalloc.start()
        else:
            tracemalloc.reset_peak()

        try:
            if use_cuda:
                torch.cuda.reset_peak_memory_stats()
                base_mem = torch.cuda.memory_allocated()
            else:
                base_mem = 0

            x = torch.tensor(work, dtype=torch.float32, device=self._device).unsqueeze(0)
            lens = torch.tensor([1.0], dtype=torch.float32, device=self._device)
            if use_cuda:
                torch.cuda.synchronize()
            ti0 = time.perf_counter()
            with torch.inference_mode():
                y = self._model.enhance_batch(x, lengths=lens)
            if use_cuda:
                torch.cuda.synchronize()
            inf_ms = (time.perf_counter() - ti0) * 1000.0

            enhanced_raw = y.squeeze(0).detach().cpu().numpy()
            if sample_rate != self.native_sample_rate:
                tr1 = time.perf_counter()
                enhanced_raw, _ = resample_audio(enhanced_raw.tolist(), self.native_sample_rate, sample_rate)
                resamp_ms += (time.perf_counter() - tr1) * 1000.0
            enhanced = _match_length(enhanced_raw, len(mono))
            total_ms = (time.perf_counter() - t0) * 1000.0

            if use_cuda:
                peak_mb = max(0, torch.cuda.max_memory_allocated() - base_mem) / (1024.0 * 1024.0)
            else:
                _, peak_bytes = tracemalloc.get_traced_memory()
                peak_mb = peak_bytes / (1024.0 * 1024.0)
        finally:
            if trace_started:
                tracemalloc.stop()

        finite_ok, clipped, overflow, max_abs = _inspect_output_wave(enhanced)
        if not finite_ok:
            return EnhancementResult(
                status="invalid_output",
                adapter_name=self.name,
                sample_rate=sample_rate,
                native_sample_rate=self.native_sample_rate,
                input_num_samples=len(mono),
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason="MetricGAN+ produced non-finite output",
            )

        return EnhancementResult(
            status="ok",
            adapter_name=self.name,
            samples=enhanced,
            sample_rate=sample_rate,
            native_sample_rate=self.native_sample_rate,
            input_num_samples=len(mono),
            output_num_samples=len(enhanced),
            duration_consistent=(len(enhanced) == len(mono)),
            cold_start_ms=self._cold_start_ms,
            processing_ms=total_ms,
            inference_ms=inf_ms,
            resampling_ms=resamp_ms,
            algorithmic_delay_ms=None,  # Non-causal BiLSTM over full utterance
            peak_memory_mb=peak_mb,
            clipped_samples=clipped,
            overflow_samples=overflow,
            max_abs=max_abs,
            device=self._device,
            model_license=self.model_license,
            model_revision=self.model_revision,
            peak_normalized_output=True,
        )


class DeepFilterNetAdapter:
    """Optional DeepFilterNet adapter reporting explicit unavailability when uninstalled."""

    name = "deepfilternet"
    native_sample_rate = DEEPFILTER_NATIVE_RATE
    model_license = DEEPFILTER_LICENSE
    model_revision = "deepfilternet==0.5.6"

    def __init__(self) -> None:
        self._status = "unloaded"
        self._unavailable_reason: str | None = None
        self._df_enhance: Any = None

    @property
    def is_ready(self) -> bool:
        return self._status == "ready" and self._df_enhance is not None

    @property
    def status(self) -> str:
        return self._status

    @property
    def unavailable_reason(self) -> str | None:
        return self._unavailable_reason

    def ensure_loaded(self) -> bool:
        if self._status == "ready" and self._df_enhance is not None:
            return True
        if self._status == "unavailable":
            return False
        try:
            import df.enhance as df_enhance  # type: ignore[import-not-found]
        except Exception as exc:
            self._status = "unavailable"
            self._unavailable_reason = (
                "DeepFilterNet package unavailable in ECAPA venv (deepfilternet==0.5.6 pins "
                f"numpy<2.0 & packaging<24.0; {type(exc).__name__}: {exc})"
            )
            return False
        self._df_enhance = df_enhance
        self._status = "ready"
        return True

    def enhance(self, samples: Any, sample_rate: int = NATIVE_SAMPLE_RATE) -> EnhancementResult:
        try:
            mono = _coerce_mono_wave(samples, sample_rate)
        except ValueError as exc:
            code = "invalid_sample_rate" if "sample_rate" in str(exc) else "invalid_input"
            return EnhancementResult(
                status=code,
                adapter_name=self.name,
                sample_rate=sample_rate if isinstance(sample_rate, int) else NATIVE_SAMPLE_RATE,
                native_sample_rate=self.native_sample_rate,
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason=str(exc),
            )
        if not self.ensure_loaded():
            return EnhancementResult(
                status="model_unavailable",
                adapter_name=self.name,
                sample_rate=sample_rate,
                native_sample_rate=self.native_sample_rate,
                input_num_samples=len(mono),
                model_license=self.model_license,
                model_revision=self.model_revision,
                reason=self._unavailable_reason or "DeepFilterNet unavailable",
            )
        # Only reached if installed in a compatible separate venv.
        return EnhancementResult(
            status="model_unavailable",
            adapter_name=self.name,
            sample_rate=sample_rate,
            native_sample_rate=self.native_sample_rate,
            input_num_samples=len(mono),
            model_license=self.model_license,
            model_revision=self.model_revision,
            reason="DeepFilterNet runtime invocation not configured in shared ECAPA venv",
        )
