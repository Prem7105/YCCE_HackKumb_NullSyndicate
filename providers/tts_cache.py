"""Selective, bounded, versioned TTS audio cache for approved reusable responses."""
from collections import OrderedDict
import hashlib


class SelectiveTTSCache:
    """LRU cache keyed by exact text, language, voice, format, and content version."""

    def __init__(self, max_entries: int = 64, max_entry_bytes: int = 512_000, max_total_bytes: int = 8_000_000):
        self.max_entries = max_entries
        self.max_entry_bytes = max_entry_bytes
        self.max_total_bytes = max_total_bytes
        self._entries: OrderedDict[str, tuple[list[str], int]] = OrderedDict()
        self._total_bytes = 0
        self.hits = 0
        self.misses = 0

    @staticmethod
    def make_key(
        text: str,
        *,
        language: str,
        provider: str,
        model: str,
        speaker: str,
        pace: float,
        sample_rate: int = 16000,
        audio_format: str = "linear16",
        content_version: str = "1.0",
    ) -> str:
        norm = " ".join(text.strip().split())
        raw = f"{norm}|{language}|{provider}|{model}|{speaker}|{pace:.2f}|{sample_rate}|{audio_format}|{content_version}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> list[str] | None:
        item = self._entries.get(key)
        if item is None:
            self.misses += 1
            return None
        self._entries.move_to_end(key)
        self.hits += 1
        return list(item[0])

    def put(self, key: str, chunks: list[str]) -> None:
        if not chunks:
            return
        size = sum(len(c) for c in chunks)
        if size <= 0 or size > self.max_entry_bytes or size > self.max_total_bytes:
            return
        if key in self._entries:
            _, old_size = self._entries.pop(key)
            self._total_bytes -= old_size
        self._entries[key] = (list(chunks), size)
        self._total_bytes += size
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries or self._total_bytes > self.max_total_bytes:
            _, (_, evicted_size) = self._entries.popitem(last=False)
            self._total_bytes -= evicted_size

    def clear(self) -> None:
        self._entries.clear()
        self._total_bytes = 0

