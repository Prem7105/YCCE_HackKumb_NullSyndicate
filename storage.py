"""SQLite session persistence and bounded thread-safe LRU/TTL cache for Aaroh.

Privacy & safety defaults:
- Zero raw audio, PCM frames, API keys, tokens, voiceprints, or private viva answer keys.
- Parameterized SQLite queries only, WAL journal mode, foreign-key cascade deletes.
- Pure Python stdlib (no external dependencies).
"""
from __future__ import annotations

import copy
import json
import os
import sqlite3
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).with_name("data") / "aaroh_sessions.db"
MAX_JSON_BYTES = 65_536
MAX_EVENT_BYTES = 8_192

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
    "answer_key",
    "expected",
    "hidden_hint",
})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _sanitize(value: Any, *, depth: int = 0) -> Any:
    """Recursively strip forbidden keys and bound nesting for safe JSON storage."""
    if depth > 6:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:2048]
    if isinstance(value, (list, tuple)):
        return [_sanitize(item, depth=depth + 1) for item in value[:64]]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if key_str.lower() in FORBIDDEN_KEYS:
                continue
            cleaned[key_str[:128]] = _sanitize(item, depth=depth + 1)
        return cleaned
    return str(value)[:512]


def _encode_bounded(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    cleaned = _sanitize(value)
    raw = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode("utf-8")) > limit:
        return json.dumps({"truncated": True, "bytes": len(raw.encode("utf-8"))})
    return raw


def sqlite_enabled() -> bool:
    return os.getenv("AAROH_SQLITE_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}


def configured_db_path() -> Path:
    raw = os.getenv("AAROH_SQLITE_PATH", "").strip()
    return Path(raw) if raw else DEFAULT_DB_PATH


class TTLCache:
    """Thread-safe bounded in-memory LRU cache with monotonic TTL expiry."""

    def __init__(self, max_items: int = 256, default_ttl: float = 300.0):
        if max_items < 1:
            raise ValueError("max_items must be >= 1")
        if default_ttl <= 0:
            raise ValueError("default_ttl must be > 0")
        self.max_items = int(max_items)
        self.default_ttl = float(default_ttl)
        self._lock = threading.RLock()
        self._entries: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def _purge_expired_locked(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._entries.items() if exp <= now]
        for key in expired:
            self._entries.pop(key, None)
            self._evictions += 1

    def get(self, key: str, default: Any = None) -> Any:
        now = time.monotonic()
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                self._misses += 1
                return default
            expires_at, value = item
            if expires_at <= now:
                self._entries.pop(key, None)
                self._evictions += 1
                self._misses += 1
                return default
            self._entries.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(value)

    def set(self, key: str, value: Any, ttl_seconds: float | None = None) -> None:
        ttl = self.default_ttl if ttl_seconds is None else float(ttl_seconds)
        if ttl <= 0:
            self.delete(key)
            return
        expires_at = time.monotonic() + ttl
        stored = copy.deepcopy(value)
        with self._lock:
            self._purge_expired_locked(time.monotonic())
            if key in self._entries:
                self._entries.pop(key, None)
            elif len(self._entries) >= self.max_items:
                self._entries.popitem(last=False)
                self._evictions += 1
            self._entries[key] = (expires_at, stored)

    def delete(self, key: str) -> bool:
        with self._lock:
            return self._entries.pop(key, None) is not None

    def clear(self) -> int:
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            return count

    def stats(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            self._purge_expired_locked(now)
            total = self._hits + self._misses
            hit_rate = round((self._hits / total) * 100.0, 2) if total else 0.0
            return {
                "size": len(self._entries),
                "max_items": self.max_items,
                "default_ttl_seconds": self.default_ttl,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
                "hit_rate_percent": hit_rate,
            }


def rag_cache_key(request: dict[str, Any]) -> str:
    """Stable key for public, deterministic STEM retrieval requests."""
    canonical = {
        "q": " ".join(str(request.get("query", "")).strip().lower().split()),
        "lang": str(request.get("language", "")).strip(),
        "dh": request.get("domain_hint"),
        "ed": request.get("explicit_domain"),
        "rc": list(request.get("recent_concepts") or [])[:4],
        "lim": int(request.get("limit", 2)),
    }
    return "rag:" + json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class SessionStore:
    """Thread-safe SQLite session and event store using WAL mode."""

    def __init__(self, db_path: str | Path | None = None):
        target = Path(db_path) if db_path is not None else configured_db_path()
        self.db_path = target
        self._lock = threading.RLock()
        self._is_memory = str(target) == ":memory:"
        if not self._is_memory:
            target.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(target),
            timeout=5.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            if not self._is_memory:
                self._conn.execute("PRAGMA journal_mode = WAL")
                self._conn.execute("PRAGMA synchronous = NORMAL")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    ended_at TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    language TEXT,
                    turns INTEGER NOT NULL DEFAULT 0,
                    input_bytes INTEGER NOT NULL DEFAULT 0,
                    output_samples INTEGER NOT NULL DEFAULT 0,
                    stale_drops INTEGER NOT NULL DEFAULT 0,
                    active_topic TEXT,
                    snapshot_json TEXT
                );

                CREATE TABLE IF NOT EXISTS session_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    turn INTEGER,
                    payload_json TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_updated_at
                    ON sessions(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_session_events_session_id
                    ON session_events(session_id, id ASC);
                """
            )
            self._conn.commit()

    def start_session(self, session_id: str, *, language: str | None = None) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (id, started_at, updated_at, status, language)
                VALUES (?, ?, ?, 'active', ?)
                ON CONFLICT(id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    status = 'active',
                    language = COALESCE(excluded.language, sessions.language)
                """,
                (session_id, now, now, language),
            )
            self._conn.commit()

    def update_session(
        self,
        session_id: str,
        *,
        status: str | None = None,
        language: str | None = None,
        turns: int | None = None,
        input_bytes: int | None = None,
        output_samples: int | None = None,
        stale_drops: int | None = None,
        active_topic: str | None = None,
        snapshot: dict[str, Any] | None = None,
        ended: bool = False,
    ) -> bool:
        now = _utc_now()
        fields: list[str] = ["updated_at = ?"]
        params: list[Any] = [now]
        if status is not None:
            fields.append("status = ?")
            params.append(str(status)[:32])
        if language is not None:
            fields.append("language = ?")
            params.append(str(language)[:16])
        if turns is not None:
            fields.append("turns = ?")
            params.append(max(0, int(turns)))
        if input_bytes is not None:
            fields.append("input_bytes = ?")
            params.append(max(0, int(input_bytes)))
        if output_samples is not None:
            fields.append("output_samples = ?")
            params.append(max(0, int(output_samples)))
        if stale_drops is not None:
            fields.append("stale_drops = ?")
            params.append(max(0, int(stale_drops)))
        if active_topic is not None:
            fields.append("active_topic = ?")
            params.append(str(active_topic)[:128])
        if snapshot is not None:
            fields.append("snapshot_json = ?")
            params.append(_encode_bounded(snapshot, MAX_JSON_BYTES))
        if ended:
            fields.append("ended_at = ?")
            params.append(now)
        params.append(session_id)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE sessions SET {', '.join(fields)} WHERE id = ?",
                params,
            )
            self._conn.commit()
            return cur.rowcount > 0

    def record_event(
        self,
        session_id: str,
        event_type: str,
        *,
        turn: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> int:
        now = _utc_now()
        encoded = _encode_bounded(payload, MAX_EVENT_BYTES)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO session_events (session_id, created_at, event_type, turn, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, now, str(event_type)[:64], turn, encoded),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    @staticmethod
    def _row_to_session(row: sqlite3.Row, *, include_snapshot: bool = False) -> dict[str, Any]:
        item = {
            "id": row["id"],
            "started_at": row["started_at"],
            "updated_at": row["updated_at"],
            "ended_at": row["ended_at"],
            "status": row["status"],
            "language": row["language"],
            "turns": row["turns"],
            "input_bytes": row["input_bytes"],
            "output_samples": row["output_samples"],
            "stale_drops": row["stale_drops"],
            "active_topic": row["active_topic"],
        }
        if include_snapshot:
            item["snapshot"] = json.loads(row["snapshot_json"]) if row["snapshot_json"] else None
        return item

    def list_sessions(self, *, limit: int = 25, offset: int = 0) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 100))
        safe_offset = max(0, int(offset))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM sessions
                ORDER BY updated_at DESC, id ASC
                LIMIT ? OFFSET ?
                """,
                (safe_limit, safe_offset),
            ).fetchall()
        return [self._row_to_session(r, include_snapshot=False) for r in rows]

    def get_session(self, session_id: str, *, event_limit: int = 100) -> dict[str, Any] | None:
        safe_limit = max(1, min(int(event_limit), 500))
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                return None
            events = self._conn.execute(
                """
                SELECT id, created_at, event_type, turn, payload_json
                FROM session_events
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, safe_limit),
            ).fetchall()
        result = self._row_to_session(row, include_snapshot=True)
        result["events"] = [
            {
                "id": e["id"],
                "created_at": e["created_at"],
                "event_type": e["event_type"],
                "turn": e["turn"],
                "payload": json.loads(e["payload_json"]) if e["payload_json"] else None,
            }
            for e in reversed(events)
        ]
        return result

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def prune_expired(self, *, max_age_days: int = 30) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(max_age_days)))).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z")
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM sessions WHERE status != 'active' AND updated_at < ?",
                (cutoff,),
            )
            self._conn.commit()
            return cur.rowcount

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total_sessions = self._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            active_sessions = self._conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE status = 'active'"
            ).fetchone()[0]
            total_events = self._conn.execute("SELECT COUNT(*) FROM session_events").fetchone()[0]
        size_bytes = 0
        if not self._is_memory and self.db_path.exists():
            size_bytes = self.db_path.stat().st_size
        return {
            "total_sessions": int(total_sessions),
            "active_sessions": int(active_sessions),
            "total_events": int(total_events),
            "db_path": ":memory:" if self._is_memory else str(self.db_path),
            "db_size_bytes": int(size_bytes),
        }

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
