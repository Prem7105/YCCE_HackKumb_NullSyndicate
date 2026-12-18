"""Session-scoped, bounded LRU topic memory for Aaroh ED-02."""
from __future__ import annotations

import json
import unicodedata
from collections import OrderedDict
from typing import Any

DEFAULT_MAX_THREADS = 6
DEFAULT_MAX_BYTES = 65_536
MAX_RECENT_EXCHANGES = 2
MAX_LABEL_CHARS = 80
MAX_QUESTION_CHARS = 1024
MAX_FORMULA_CHARS = 512
MAX_SUMMARY_CHARS = 1024
MAX_CODE_LINES = 24
MAX_CODE_LINE_CHARS = 180
MAX_VARIABLES = 16
MAX_INTERRUPTED = 4
MAX_CONCEPTS = 8

FORBIDDEN_KEYS = frozenset({
    "api_key",
    "apikey",
    "authorization",
    "bearer",
    "credential",
    "credentials",
    "ecapa",
    "embedding",
    "embeddings",
    "mic_data",
    "mic_frames",
    "microphone",
    "password",
    "pcm",
    "raw_audio",
    "raw_mic",
    "secret",
    "speaker_embedding",
    "speaker_vector",
    "token",
    "voice_vector",
    "voiceprint",
})

PRIVATE_LEARNING_KEYS = frozenset({
    "answer_key",
    "expected",
    "hidden_hint",
    "hint",
    "private",
    "rubric",
    "speech_question",
    "transfer_misconception",
})

PUBLIC_LEARNING_KEYS = frozenset({
    "clause",
    "hint_available",
    "id",
    "kind",
    "mode",
    "prompt",
    "question_id",
    "status",
    "topic",
    "turn",
    "used_hint",
})

UPDATABLE_FIELDS = frozenset({
    "code_language",
    "code_version",
    "concepts",
    "current_code",
    "domain",
    "formula",
    "in_flight",
    "interrupted",
    "label",
    "last_completed_step",
    "last_language",
    "last_question",
    "learning_ref",
    "math_request",
    "pending_clarification",
    "protected",
    "recent",
    "sense",
    "summary",
    "variables",
    "visual_cursor",
})


class TopicMemoryError(ValueError):
    """Base error for invalid topic memory operations."""


class CapacityExhaustedError(TopicMemoryError):
    """Raised when topic memory is full and no thread may be safely evicted."""


def _clean_text(value: Any, max_len: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TopicMemoryError("Expected string value.")
    normalized = unicodedata.normalize("NFKC", value).strip()
    if len(normalized) > max_len:
        normalized = normalized[:max_len]
    return normalized


def _check_safe_value(value: Any, *, field_name: str = "", depth: int = 0) -> Any:
    if depth > 12:
        raise TopicMemoryError("Nested structure exceeds maximum depth.")
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise TopicMemoryError("Binary audio or raw byte payloads are forbidden in topic memory.")
    if value is None or isinstance(value, (bool, int, float)):
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise TopicMemoryError("Non-finite float is not allowed.")
        return value
    if isinstance(value, str):
        return unicodedata.normalize("NFKC", value)
    if isinstance(value, (list, tuple)):
        return [_check_safe_value(item, field_name=field_name, depth=depth + 1) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TopicMemoryError("Dictionary keys must be strings.")
            folded = key.strip().casefold()
            if folded in FORBIDDEN_KEYS:
                raise TopicMemoryError(f"Forbidden key in topic memory: {key}")
            if field_name == "learning_ref" and folded in PRIVATE_LEARNING_KEYS:
                continue
            cleaned[key] = _check_safe_value(item, field_name=field_name, depth=depth + 1)
        return cleaned
    # Support frozen cursor-like objects (e.g. visual_state.SearchCursor) safely.
    if hasattr(value, "values") and hasattr(value, "target") and hasattr(value, "index"):
        return {
            "values": _check_safe_value(list(getattr(value, "values")), depth=depth + 1),
            "target": _check_safe_value(getattr(value, "target"), depth=depth + 1),
            "index": int(getattr(value, "index")),
        }
    raise TopicMemoryError(f"Unsupported value type in topic memory: {type(value).__name__}")


def _clone(value: Any) -> Any:
    """Fast recursive clone for bounded JSON-like structures."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, list):
        return [_clone(item) for item in value]
    if isinstance(value, dict):
        return {key: _clone(item) for key, item in value.items()}
    return value


def _sanitize_code(value: Any) -> dict | None:
    if value is None:
        return None
    safe = _check_safe_value(value, field_name="current_code")
    if not isinstance(safe, dict):
        raise TopicMemoryError("current_code must be a dictionary or None.")
    lines = safe.get("lines")
    if lines is not None:
        if not isinstance(lines, list):
            raise TopicMemoryError("current_code['lines'] must be a list.")
        safe["lines"] = [
            str(line)[:MAX_CODE_LINE_CHARS]
            for line in lines[:MAX_CODE_LINES]
        ]
    if "title" in safe and isinstance(safe["title"], str):
        safe["title"] = safe["title"][:180]
    if "language" in safe and isinstance(safe["language"], str):
        safe["language"] = safe["language"][:32].strip().casefold()
    if "line" in safe and safe["line"] is not None:
        if type(safe["line"]) is not int or safe["line"] < 1:
            raise TopicMemoryError("current_code['line'] must be a positive integer.")
        if isinstance(safe.get("lines"), list) and safe["lines"]:
            safe["line"] = min(safe["line"], len(safe["lines"]))
    return safe


def _sanitize_recent(value: Any) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise TopicMemoryError("recent must be a list of exchanges.")
    items = []
    for entry in list(value)[-MAX_RECENT_EXCHANGES:]:
        safe = _check_safe_value(entry, field_name="recent")
        if isinstance(safe, dict):
            bounded: dict[str, Any] = {}
            for key, item in safe.items():
                if isinstance(item, str):
                    bounded[key] = item[:MAX_QUESTION_CHARS]
                else:
                    bounded[key] = item
            items.append(bounded)
        elif isinstance(safe, str):
            items.append({"text": safe[:MAX_QUESTION_CHARS]})
        else:
            raise TopicMemoryError("Each recent exchange must be a dict or string.")
    return items


def _sanitize_summary(value: Any) -> dict | str:
    if value is None:
        return {}
    safe = _check_safe_value(value, field_name="summary")
    if isinstance(safe, str):
        return safe[:MAX_SUMMARY_CHARS]
    if isinstance(safe, dict):
        encoded = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) <= MAX_SUMMARY_CHARS:
            return safe
        bounded: dict[str, Any] = {}
        for key, item in safe.items():
            if isinstance(item, str):
                bounded[key] = item[:256]
            elif isinstance(item, list):
                bounded[key] = [
                    x[:128] if isinstance(x, str) else x
                    for x in item[:6]
                ]
            else:
                bounded[key] = item
            if len(json.dumps(bounded, ensure_ascii=False, separators=(",", ":"))) > MAX_SUMMARY_CHARS:
                bounded.pop(key, None)
                break
        return bounded
    raise TopicMemoryError("summary must be a dictionary, string, or None.")


def _sanitize_variables(value: Any) -> dict:
    if value is None:
        return {}
    safe = _check_safe_value(value, field_name="variables")
    if not isinstance(safe, dict):
        raise TopicMemoryError("variables must be a dictionary.")
    keys = list(safe.keys())[-MAX_VARIABLES:]
    return {key[:32]: safe[key] for key in keys}


def _sanitize_learning_ref(value: Any) -> Any:
    if value is None:
        return None
    safe = _check_safe_value(value, field_name="learning_ref")
    if isinstance(safe, str):
        return safe[:128]
    if isinstance(safe, dict):
        return {
            key: item
            for key, item in safe.items()
            if key.strip().casefold() in PUBLIC_LEARNING_KEYS
            or key.strip().casefold() not in PRIVATE_LEARNING_KEYS
        }
    raise TopicMemoryError("learning_ref must be a dict, string, or None.")


def _sanitize_interrupted(value: Any) -> list[dict]:
    if value is None:
        return []
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise TopicMemoryError("interrupted must be a list of interrupted records.")
    items = []
    for entry in list(value)[-MAX_INTERRUPTED:]:
        safe = _check_safe_value(entry, field_name="interrupted")
        if not isinstance(safe, dict):
            raise TopicMemoryError("Interrupted entries must be dictionaries.")
        if isinstance(safe.get("text"), str):
            safe["text"] = safe["text"][:MAX_QUESTION_CHARS]
        items.append(safe)
    return items


def _sanitize_concepts(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise TopicMemoryError("concepts must be a list of strings.")
    seen: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise TopicMemoryError("Concept entries must be strings.")
        clean = unicodedata.normalize("NFKC", item).strip()[:64]
        if clean and clean not in seen:
            seen.append(clean)
    return seen[-MAX_CONCEPTS:]


def _estimate_bytes(thread: dict[str, Any]) -> int:
    return len(json.dumps(thread, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class TopicMemory:
    """Bounded, deterministic, session-scoped topic memory with protected LRU eviction."""

    def __init__(self, max_threads: int = DEFAULT_MAX_THREADS, *, max_bytes: int = DEFAULT_MAX_BYTES):
        if type(max_threads) is not int or max_threads < 1:
            raise ValueError("max_threads must be a positive integer.")
        if type(max_bytes) is not int or max_bytes < 1024:
            raise ValueError("max_bytes must be an integer >= 1024.")
        self.max_threads = max_threads
        self.max_bytes = max_bytes
        self._threads: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._orders: dict[str, int] = {}
        self._active_id: str | None = None
        self._revision: int = 1
        self._seq: int = 0
        self._order_seq: int = 0

    def _next_id(self) -> str:
        self._seq += 1
        return f"t{self._seq}"

    def _is_protected(self, thread_id: str, thread: dict[str, Any]) -> bool:
        if thread_id == self._active_id:
            return True
        if thread.get("in_flight"):
            return True
        if thread.get("protected"):
            return True
        if thread.get("pending_clarification") is not None:
            return True
        learning_ref = thread.get("learning_ref")
        if isinstance(learning_ref, dict) and learning_ref.get("status") in {"pending", "active", "in_flight"}:
            return True
        return False

    def _find_evictable(self, *, exclude_id: str | None = None) -> str | None:
        for tid, thread in self._threads.items():
            if tid == exclude_id:
                continue
            if not self._is_protected(tid, thread):
                return tid
        return None

    def _total_bytes(self) -> int:
        return sum(_estimate_bytes(thread) for thread in self._threads.values())

    def _evict_if_needed(self, incoming_bytes: int = 0, *, exclude_id: str | None = None) -> None:
        while len(self._threads) >= self.max_threads and exclude_id is None:
            victim = self._find_evictable()
            if victim is None:
                raise CapacityExhaustedError(
                    "Topic memory is full and all threads are active, pending, or in-flight."
                )
            del self._threads[victim]
            self._orders.pop(victim, None)
        while self._total_bytes() + incoming_bytes > self.max_bytes:
            victim = self._find_evictable(exclude_id=exclude_id)
            if victim is None:
                if len(self._threads) == 0 and incoming_bytes <= self.max_bytes:
                    break
                raise CapacityExhaustedError(
                    "Topic memory byte budget exhausted without an evictable thread."
                )
            del self._threads[victim]
            self._orders.pop(victim, None)

    def has_capacity(self) -> bool:
        if len(self._threads) < self.max_threads:
            return True
        return self._find_evictable() is not None

    def active(self) -> dict[str, Any] | None:
        if self._active_id is None:
            return None
        return self.get(self._active_id)

    def get(self, thread_id: str | None) -> dict[str, Any] | None:
        if not isinstance(thread_id, str) or thread_id not in self._threads:
            return None
        return _clone(self._threads[thread_id])

    def previous(self) -> dict[str, Any] | None:
        """Return a safe copy of the most recently used non-active thread."""
        for tid in reversed(self._threads):
            if tid != self._active_id:
                return _clone(self._threads[tid])
        return None

    def threads_by_recency(self) -> list[dict[str, Any]]:
        """Return safe copies of all threads ordered from MRU to LRU."""
        return [_clone(self._threads[tid]) for tid in reversed(self._threads)]

    def create(self, domain: str | None = None, label: str | None = None) -> dict[str, Any]:
        clean_domain = _clean_text(domain, 48)
        if clean_domain is not None:
            clean_domain = clean_domain.casefold() or None
        clean_label = _clean_text(label, MAX_LABEL_CHARS)
        if not clean_label:
            clean_label = clean_domain.capitalize() if clean_domain else f"Topic {self._seq + 1}"
            clean_label = clean_label[:MAX_LABEL_CHARS]

        tid = f"t{self._seq + 1}"
        thread: dict[str, Any] = {
            "id": tid,
            "domain": clean_domain,
            "label": clean_label,
            "revision": 1,
            "last_question": None,
            "recent": [],
            "summary": {},
            "variables": {},
            "formula": None,
            "math_request": None,
            "current_code": None,
            "code_version": 0,
            "visual_cursor": None,
            "last_completed_step": None,
            "learning_ref": None,
            "code_language": None,
            "sense": None,
            "concepts": [],
            "pending_clarification": None,
            "interrupted": [],
            "in_flight": False,
            "protected": False,
            "last_language": None,
        }
        incoming_bytes = _estimate_bytes(thread)
        self._evict_if_needed(incoming_bytes)

        self._seq += 1
        self._order_seq += 1
        thread["id"] = f"t{self._seq}"
        self._threads[thread["id"]] = thread
        self._orders[thread["id"]] = self._order_seq
        self._active_id = thread["id"]
        self._revision += 1
        return _clone(thread)

    def select(self, thread_id: str) -> dict[str, Any]:
        if not isinstance(thread_id, str) or thread_id not in self._threads:
            raise ValueError(f"Unknown thread_id: {thread_id!r}")
        self._active_id = thread_id
        self._threads.move_to_end(thread_id)
        self._revision += 1
        return _clone(self._threads[thread_id])

    def update(self, thread_id: str, **fields: Any) -> dict[str, Any]:
        if not isinstance(thread_id, str) or thread_id not in self._threads:
            raise ValueError(f"Unknown thread_id: {thread_id!r}")
        current = self._threads[thread_id]
        expected_revision = fields.pop("expected_revision", None)
        if expected_revision is not None and current["revision"] != expected_revision:
            raise ValueError(
                f"Stale thread revision {expected_revision} (current is {current['revision']})."
            )

        for key in fields:
            if key.strip().casefold() in FORBIDDEN_KEYS:
                raise TopicMemoryError(f"Forbidden field in topic memory: {key}")
            if key not in UPDATABLE_FIELDS:
                raise TopicMemoryError(f"Unsupported topic thread field: {key}")

        updated = _clone(current)

        if "domain" in fields:
            dom = _clean_text(fields["domain"], 48)
            updated["domain"] = dom.casefold() if dom else None
        if "label" in fields:
            lbl = _clean_text(fields["label"], MAX_LABEL_CHARS)
            if lbl:
                updated["label"] = lbl
        if "last_question" in fields:
            updated["last_question"] = _clean_text(fields["last_question"], MAX_QUESTION_CHARS)
        if "recent" in fields:
            updated["recent"] = _sanitize_recent(fields["recent"])
        if "summary" in fields:
            updated["summary"] = _sanitize_summary(fields["summary"])
        if "variables" in fields:
            updated["variables"] = _sanitize_variables(fields["variables"])
        if "formula" in fields:
            updated["formula"] = _clean_text(fields["formula"], MAX_FORMULA_CHARS)
        if "math_request" in fields:
            mr = _check_safe_value(fields["math_request"], field_name="math_request")
            if mr is not None and not isinstance(mr, dict):
                raise TopicMemoryError("math_request must be a dict or None.")
            updated["math_request"] = mr
        if "current_code" in fields:
            code = _sanitize_code(fields["current_code"])
            code_changed = code != current["current_code"]
            updated["current_code"] = code
            if code is not None:
                if "code_version" not in fields and code_changed:
                    updated["code_version"] = current["code_version"] + 1
                if "code_language" not in fields and isinstance(code.get("language"), str):
                    updated["code_language"] = code["language"]
        if "code_version" in fields:
            cv = fields["code_version"]
            if type(cv) is not int or cv < 0:
                raise TopicMemoryError("code_version must be a non-negative integer.")
            updated["code_version"] = cv
        if "code_language" in fields:
            cl = _clean_text(fields["code_language"], 32)
            updated["code_language"] = cl.casefold() if cl else None
        if "visual_cursor" in fields:
            updated["visual_cursor"] = _check_safe_value(fields["visual_cursor"], field_name="visual_cursor")
        if "last_completed_step" in fields:
            updated["last_completed_step"] = _check_safe_value(
                fields["last_completed_step"], field_name="last_completed_step"
            )
        if "learning_ref" in fields:
            updated["learning_ref"] = _sanitize_learning_ref(fields["learning_ref"])
        if "sense" in fields:
            sense = _clean_text(fields["sense"], 64)
            updated["sense"] = sense.casefold() if sense else None
        if "concepts" in fields:
            updated["concepts"] = _sanitize_concepts(fields["concepts"])
        if "pending_clarification" in fields:
            pc = _check_safe_value(fields["pending_clarification"], field_name="pending_clarification")
            if pc is not None and not isinstance(pc, dict):
                raise TopicMemoryError("pending_clarification must be a dict or None.")
            updated["pending_clarification"] = pc
        if "interrupted" in fields:
            updated["interrupted"] = _sanitize_interrupted(fields["interrupted"])
        if "in_flight" in fields:
            updated["in_flight"] = bool(fields["in_flight"])
        if "protected" in fields:
            updated["protected"] = bool(fields["protected"])
        if "last_language" in fields:
            ll = _clean_text(fields["last_language"], 16)
            updated["last_language"] = ll

        updated["revision"] = current["revision"] + 1

        # Enforce global byte budget after update without evicting this thread.
        delta = _estimate_bytes(updated) - _estimate_bytes(current)
        if delta > 0:
            self._evict_if_needed(delta, exclude_id=thread_id)
            if self._total_bytes() + delta > self.max_bytes:
                raise CapacityExhaustedError("Thread update exceeds session memory byte budget.")

        self._threads[thread_id] = updated
        self._threads.move_to_end(thread_id)
        self._revision += 1
        return _clone(updated)

    def public_snapshot(self) -> dict[str, Any]:
        ordered_ids = sorted(self._threads.keys(), key=lambda tid: self._orders[tid])
        threads = [
            {
                "id": self._threads[tid]["id"],
                "label": self._threads[tid]["label"],
                "domain": self._threads[tid]["domain"],
            }
            for tid in ordered_ids
        ]
        return {
            "revision": self._revision,
            "active_id": self._active_id,
            "threads": threads,
        }

    def reset(self) -> None:
        self._threads.clear()
        self._orders.clear()
        self._active_id = None
        self._revision += 1
