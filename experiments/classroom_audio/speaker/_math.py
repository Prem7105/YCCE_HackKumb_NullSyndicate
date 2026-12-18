"""Dependency-free numeric vector and summary helpers for speaker verification.

All operations run in Python standard library so offline self-tests and
lazy imports never depend on numpy, torch, or speechbrain.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

DEFAULT_EPS = 1e-12


def _extract_raw_sequence(vector: Any, *, name: str) -> list[Any]:
    if vector is None or isinstance(vector, (str, bytes, bytearray, dict)):
        raise ValueError(f"{name} must be a 1D numeric sequence, got {type(vector).__name__}")
    if hasattr(vector, "detach") and callable(vector.detach):
        vector = vector.detach()
    if hasattr(vector, "cpu") and callable(vector.cpu):
        vector = vector.cpu()
    if hasattr(vector, "tolist") and callable(vector.tolist):
        vector = vector.tolist()
    if isinstance(vector, Iterable):
        return list(vector)
    raise ValueError(f"{name} must be iterable, got {type(vector).__name__}")


def to_float_list(vector: Any, *, expected_dim: int | None = None, name: str = "embedding") -> list[float]:
    """Convert a 1D numeric sequence/tensor/ndarray into validated finite floats."""
    raw = _extract_raw_sequence(vector, name=name)
    if not raw:
        raise ValueError(f"{name} must not be empty")
    out: list[float] = []
    for item in raw:
        if isinstance(item, (bool, list, tuple, dict, str, bytes)) or not isinstance(item, (int, float)):
            raise ValueError(f"{name} must be a flat 1D sequence of real numbers")
        val = float(item)
        if not math.isfinite(val):
            raise ValueError(f"{name} contains non-finite value")
        out.append(val)
    if expected_dim is not None and len(out) != expected_dim:
        raise ValueError(f"{name} dimension mismatch: expected {expected_dim}, got {len(out)}")
    return out


def vector_norm(vector: Sequence[float]) -> float:
    """Compute exact L2 norm using compensated summation."""
    return math.sqrt(math.fsum(x * x for x in vector))


def l2_normalize(
    vector: Any,
    *,
    expected_dim: int | None = None,
    eps: float = DEFAULT_EPS,
    name: str = "embedding",
) -> tuple[float, ...]:
    """Validate a 1D vector and return its unit L2-normalized tuple."""
    vals = to_float_list(vector, expected_dim=expected_dim, name=name)
    norm = vector_norm(vals)
    if not math.isfinite(norm) or norm <= eps:
        raise ValueError(f"{name} has zero or near-zero norm")
    return tuple(x / norm for x in vals)


def cosine_similarity(
    vec_a: Any,
    vec_b: Any,
    *,
    expected_dim: int | None = None,
    eps: float = DEFAULT_EPS,
) -> float:
    """Compute cosine similarity dot(A, B) / (norm(A) * norm(B)) with strict validation."""
    a = to_float_list(vec_a, expected_dim=expected_dim, name="embedding_a")
    b = to_float_list(vec_b, expected_dim=len(a), name="embedding_b")
    norm_a = vector_norm(a)
    norm_b = vector_norm(b)
    if not math.isfinite(norm_a) or norm_a <= eps:
        raise ValueError("embedding_a has zero or near-zero norm")
    if not math.isfinite(norm_b) or norm_b <= eps:
        raise ValueError("embedding_b has zero or near-zero norm")
    dot = math.fsum(x * y for x, y in zip(a, b))
    sim = dot / (norm_a * norm_b)
    if not math.isfinite(sim):
        raise ValueError("Computed similarity is non-finite")
    return max(-1.0, min(1.0, sim))


def linear_percentile(values: Sequence[float], pct: float) -> float | None:
    """Compute linear-interpolated percentile matching numpy.percentile(..., method='linear')."""
    if not 0.0 <= pct <= 100.0:
        raise ValueError("Percentile must be in [0, 100]")
    if not values:
        return None
    clean = sorted(float(v) for v in values)
    for v in clean:
        if not math.isfinite(v):
            raise ValueError("Values contain non-finite entry")
    if len(clean) == 1:
        return clean[0]
    pos = (pct / 100.0) * (len(clean) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return clean[lo]
    frac = pos - lo
    return clean[lo] * (1.0 - frac) + clean[hi] * frac
