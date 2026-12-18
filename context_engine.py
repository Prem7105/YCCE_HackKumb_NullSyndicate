"""Read-only, bounded context assembly for Aaroh ED-02."""
from __future__ import annotations

import unicodedata
from typing import Any

from context_router import CANONICAL_DOMAINS
from topic_memory import MAX_RECENT_EXCHANGES, _clone

VALID_RETRIEVAL_STATUSES = frozenset({"resolved", "clarify", "miss", "unavailable"})
VALID_RETRIEVAL_METHODS = frozenset({"lexical", "hybrid", "none"})
MAX_QUERY_CHARS = 1024
MAX_HIT_TEXT_CHARS = 480
MAX_HITS = 2
MAX_CHOICES = 3

_CANONICAL_SET = frozenset(CANONICAL_DOMAINS)


def _normalize_domain(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = unicodedata.normalize("NFKC", value).strip().casefold()
    if cleaned == "graphs":
        cleaned = "graph"
    if cleaned in _CANONICAL_SET:
        return cleaned
    return cleaned[:48] if cleaned else None


def _sanitize_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    url = value.strip()
    if url.startswith("https://") and len(url) <= 512 and not any(ch.isspace() for ch in url):
        return url
    return None


def _sanitize_str(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = unicodedata.normalize("NFKC", value).strip()
    return cleaned[:max_len] if cleaned else None


def _sanitize_retrieval(retrieval: Any) -> dict[str, Any]:
    empty = {
        "v": 1,
        "status": "unavailable",
        "domain": None,
        "sense": None,
        "hits": [],
        "choices": [],
        "method": "none",
        "corpus_version": None,
    }
    if not isinstance(retrieval, dict):
        return empty

    raw_status = retrieval.get("status")
    status = raw_status if isinstance(raw_status, str) and raw_status in VALID_RETRIEVAL_STATUSES else "unavailable"

    raw_method = retrieval.get("method")
    method = raw_method if isinstance(raw_method, str) and raw_method in VALID_RETRIEVAL_METHODS else "none"

    domain = _normalize_domain(retrieval.get("domain"))
    sense = _sanitize_str(retrieval.get("sense"), 64)
    corpus_version = _sanitize_str(retrieval.get("corpus_version"), 64)

    hits: list[dict[str, Any]] = []
    raw_hits = retrieval.get("hits")
    if isinstance(raw_hits, (list, tuple)):
        for item in raw_hits:
            if not isinstance(item, dict):
                continue
            text = _sanitize_str(item.get("text"), MAX_HIT_TEXT_CHARS)
            if not text:
                continue
            hits.append({
                "card_id": _sanitize_str(item.get("card_id"), 120),
                "domain": _normalize_domain(item.get("domain")) or domain,
                "sense": _sanitize_str(item.get("sense"), 64) or sense,
                "text": text,
                "source_id": _sanitize_str(item.get("source_id"), 120),
                "source_label": _sanitize_str(item.get("source_label"), 120),
                "source_url": _sanitize_url(item.get("source_url")),
            })
            if len(hits) >= MAX_HITS:
                break

    choices: list[dict[str, Any]] = []
    raw_choices = retrieval.get("choices")
    if isinstance(raw_choices, (list, tuple)):
        for item in raw_choices:
            if not isinstance(item, dict):
                continue
            label = _sanitize_str(item.get("label"), 120)
            dom = _normalize_domain(item.get("domain"))
            if not label and not dom:
                continue
            choices.append({
                "domain": dom,
                "sense": _sanitize_str(item.get("sense"), 64),
                "label": label or (dom or ""),
            })
            if len(choices) >= MAX_CHOICES:
                break

    if status == "resolved" and not hits:
        status = "miss"

    return {
        "v": 1,
        "status": status,
        "domain": domain,
        "sense": sense,
        "hits": hits,
        "choices": choices,
        "method": method,
        "corpus_version": corpus_version,
    }


def _public_sources(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    for hit in hits[:MAX_HITS]:
        source_id = hit.get("source_id")
        source_label = hit.get("source_label")
        if source_id or source_label:
            sources.append({
                "source_id": source_id,
                "source_label": source_label,
                "source_url": hit.get("source_url"),
            })
    return sources


def build_context(
    memory: Any,
    decision: dict[str, Any] | None,
    *,
    retrieval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble an immutable, bounded context snapshot without mutating memory."""
    safe_decision = decision if isinstance(decision, dict) else {}
    action = safe_decision.get("action") if isinstance(safe_decision.get("action"), str) else "continue"
    requested_tid = safe_decision.get("thread_id") if isinstance(safe_decision.get("thread_id"), str) else None
    raw_query = safe_decision.get("query")
    query = unicodedata.normalize("NFKC", raw_query).strip()[:MAX_QUERY_CHARS] if isinstance(raw_query, str) else ""

    safe_retrieval = _sanitize_retrieval(retrieval)

    thread = None
    stale = False
    if action not in {"new", "reset"} and memory is not None:
        if requested_tid is not None:
            thread = memory.get(requested_tid)
            if thread is None:
                stale = True
        elif action in {"continue", "language", "acknowledge"}:
            thread = memory.active()

    if thread is not None and action not in {"new", "reset"}:
        thread_id = thread.get("id")
        domain = _normalize_domain(safe_decision.get("explicit_domain")) or _normalize_domain(
            safe_decision.get("domain")
        ) or _normalize_domain(thread.get("domain"))
        summary = _clone(thread.get("summary") if thread.get("summary") is not None else {})
        recent = _clone((thread.get("recent") or [])[-MAX_RECENT_EXCHANGES:])
        variables = _clone(thread.get("variables") or {})
        formula = thread.get("formula")
        math_request = _clone(thread.get("math_request"))
        current_code = _clone(thread.get("current_code"))
        visual_cursor = _clone(thread.get("visual_cursor"))
        code_version = thread.get("code_version", 0)
        code_language = thread.get("code_language")
        last_completed_step = _clone(thread.get("last_completed_step"))
        learning_ref = _clone(thread.get("learning_ref"))
    else:
        thread_id = None
        domain = _normalize_domain(safe_decision.get("explicit_domain")) or _normalize_domain(
            safe_decision.get("domain")
        )
        summary = {}
        recent = []
        variables = {}
        formula = None
        math_request = None
        current_code = None
        visual_cursor = None
        code_version = 0
        code_language = safe_decision.get("code_language")
        last_completed_step = None
        learning_ref = None

    if domain is None and safe_retrieval["status"] == "resolved":
        domain = safe_retrieval["domain"]

    choices = _clone(safe_decision.get("choices") or [])
    if not choices and safe_retrieval["status"] == "clarify":
        choices = _clone(safe_retrieval["choices"])

    context: dict[str, Any] = {
        "thread_id": thread_id,
        "domain": domain,
        "query": query,
        "summary": summary,
        "recent": recent,
        "variables": variables,
        "formula": formula,
        "math_request": math_request,
        "current_code": current_code,
        "visual_cursor": visual_cursor,
        "retrieval": safe_retrieval,
        "action": action,
        "code_version": code_version,
        "code_language": code_language,
        "last_completed_step": last_completed_step,
        "learning_ref": learning_ref,
        "sources": _public_sources(safe_retrieval["hits"]),
        "choices": choices,
        "stale": stale,
    }
    if safe_decision.get("target_language"):
        context["target_language"] = safe_decision["target_language"]
    if safe_decision.get("code_line") is not None:
        context["code_line"] = safe_decision["code_line"]
    if safe_decision.get("variables_update"):
        context["variables_update"] = _clone(safe_decision["variables_update"])
    return context
