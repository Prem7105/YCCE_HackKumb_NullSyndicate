"""Tests for SQLite session persistence, TTL/LRU cache, and local admin endpoints."""
from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as aaroh_app
from storage import SessionStore, TTLCache, rag_cache_key


class TTLCacheTests(unittest.TestCase):
    def test_hit_miss_lru_and_deepcopy_isolation(self):
        cache = TTLCache(max_items=2, default_ttl=60.0)
        self.assertIsNone(cache.get("missing"))
        cache.set("a", {"nested": [1, 2]})
        got = cache.get("a")
        got["nested"].append(99)
        self.assertEqual(cache.get("a")["nested"], [1, 2])

        cache.set("b", "two")
        cache.get("a")  # refresh LRU order; 'b' is now oldest
        cache.set("c", "three")
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), {"nested": [1, 2]})
        self.assertEqual(cache.get("c"), "three")

        stats = cache.stats()
        self.assertEqual(stats["size"], 2)
        self.assertEqual(stats["evictions"], 1)
        self.assertGreater(stats["hit_rate_percent"], 0)

    def test_ttl_expiry_and_clear(self):
        cache = TTLCache(max_items=4, default_ttl=0.05)
        cache.set("short", "val")
        self.assertEqual(cache.get("short"), "val")
        time.sleep(0.08)
        self.assertIsNone(cache.get("short"))
        cache.set("x", 1)
        self.assertEqual(cache.clear(), 1)
        self.assertEqual(cache.stats()["size"], 0)

    def test_rag_cache_key_normalizes_whitespace_and_case(self):
        k1 = rag_cache_key({"query": "  Ohm's   Law ", "language": "en-IN", "domain_hint": "circuits", "limit": 2})
        k2 = rag_cache_key({"query": "ohm's law", "language": "en-IN", "domain_hint": "circuits", "limit": 2})
        self.assertEqual(k1, k2)


class SessionStoreTests(unittest.TestCase):
    def test_lifecycle_sanitization_and_cascade_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "sessions.db"
            store = SessionStore(db_path)
            try:
                store.start_session("s1", language="hi-IN")
                store.record_event(
                    "s1",
                    "session.start",
                    turn=0,
                    payload={
                        "language": "hi-IN",
                        "api_key": "SECRET",
                        "pcm": "RAW_AUDIO",
                        "answer_key": "HIDDEN",
                    },
                )
                store.update_session(
                    "s1",
                    status="closed",
                    turns=3,
                    input_bytes=4800,
                    output_samples=32000,
                    stale_drops=1,
                    active_topic="Ohm's law",
                    snapshot={"threads": [{"id": "t1", "domain": "circuits"}], "token": "NOPE"},
                    ended=True,
                )
                detail = store.get_session("s1")
                self.assertIsNotNone(detail)
                self.assertEqual(detail["turns"], 3)
                self.assertEqual(detail["status"], "closed")
                self.assertEqual(detail["active_topic"], "Ohm's law")
                self.assertNotIn("token", detail["snapshot"])
                event_payload = detail["events"][0]["payload"]
                self.assertEqual(event_payload, {"language": "hi-IN"})
                self.assertEqual(store.stats()["total_sessions"], 1)
                self.assertEqual(store.stats()["total_events"], 1)
                self.assertTrue(db_path.exists())

                self.assertTrue(store.delete_session("s1"))
                self.assertIsNone(store.get_session("s1"))
                self.assertEqual(store.stats()["total_events"], 0)
            finally:
                store.close()

    def test_concurrent_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "concurrent.db")
            try:
                store.start_session("shared", language="en-IN")
                errors = []

                def writer(idx):
                    try:
                        for j in range(10):
                            store.record_event("shared", "turn.done", turn=idx * 10 + j, payload={"ok": True})
                    except Exception as exc:
                        errors.append(exc)

                threads = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                self.assertEqual(errors, [])
                self.assertEqual(store.stats()["total_events"], 40)
            finally:
                store.close()


class StorageRouteTests(unittest.TestCase):
    def test_sessions_and_cache_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "api.db"
            with patch.dict(os.environ, {"AAROH_SQLITE_ENABLED": "1", "AAROH_SQLITE_PATH": str(db_path)}):
                with TestClient(aaroh_app.app) as client:
                    store = aaroh_app.app.state.session_store
                    cache = aaroh_app.app.state.cache
                    store.start_session("demo-1", language="mr-IN")
                    store.record_event("demo-1", "session.start", turn=0, payload={"language": "mr-IN"})
                    cache.set("k1", {"ok": True})
                    cache.get("k1")

                    res = client.get("/api/sessions")
                    self.assertEqual(res.status_code, 200)
                    body = res.json()
                    self.assertEqual(body["stats"]["total_sessions"], 1)
                    self.assertEqual(body["sessions"][0]["id"], "demo-1")

                    detail = client.get("/api/sessions/demo-1")
                    self.assertEqual(detail.status_code, 200)
                    self.assertEqual(len(detail.json()["events"]), 1)

                    self.assertEqual(client.get("/api/sessions/missing").status_code, 404)

                    stats = client.get("/api/cache/stats")
                    self.assertEqual(stats.status_code, 200)
                    self.assertEqual(stats.json()["hits"], 1)

                    cleared = client.post("/api/cache/clear")
                    self.assertEqual(cleared.status_code, 200)
                    self.assertEqual(cleared.json()["cleared"], 1)

                    # Foreign browser origin blocked
                    self.assertEqual(
                        client.get("/api/sessions", headers={"Origin": "https://evil.example"}).status_code,
                        403,
                    )
                    self.assertEqual(
                        client.post("/api/cache/clear", headers={"Origin": "https://evil.example"}).status_code,
                        403,
                    )

                    deleted = client.delete("/api/sessions/demo-1")
                    self.assertEqual(deleted.status_code, 200)
                    self.assertEqual(client.delete("/api/sessions/demo-1").status_code, 404)

    def test_disabled_sqlite_returns_503(self):
        with patch.dict(os.environ, {"AAROH_SQLITE_ENABLED": "0"}):
            with TestClient(aaroh_app.app) as client:
                self.assertEqual(client.get("/api/sessions").status_code, 503)
                self.assertEqual(client.get("/api/cache/stats").status_code, 200)


if __name__ == "__main__":
    unittest.main()
