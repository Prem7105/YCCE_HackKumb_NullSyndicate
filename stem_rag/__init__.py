"""Synchronous, offline STEM retrieval. M1 owns session and turn lifetimes."""

import os
import re
from urllib.parse import urlsplit

from . import dense, lexical, rank, schema

__all__ = ["retrieve", "warmup"]

_FIELDS = {"v", "query", "language", "domain_hint", "explicit_domain", "recent_concepts", "limit"}
_SOURCE_HOSTS = {"openstax.org", "ocw.mit.edu", "developers.google.com"}


def _valid(request: dict) -> bool:
    if not isinstance(request, dict) or not _FIELDS.issubset(request):
        return False
    query = request["query"]
    recent = request["recent_concepts"]
    return (
        type(request["v"]) is int and request["v"] == 1
        and isinstance(query, str) and 1 <= len(query) <= 1024 and bool(query.strip())
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", query)
        and request["language"] in schema.SUPPORTED_LANGUAGES
        and type(request["limit"]) is int and request["limit"] in (1, 2)
        and isinstance(recent, list) and len(recent) <= 4
        and all(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,160}", name)
                for name in recent)
    )


def _hit(card: dict, language: str) -> dict:
    # Only expose v1 fields. Even a syntactically valid URL must belong to
    # one of the corpus's reviewed publishers before the UI can link to it.
    url = card["source_url"]
    if url:
        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").removesuffix(".")
            if (parsed.scheme != "https" or host not in _SOURCE_HOSTS
                    or parsed.username is not None or parsed.port not in (None, 443)
                    or re.search(r"[\s\\\x00-\x1f\x7f-\x9f]", url)):
                url = None
        except ValueError:
            url = None
    return {
        "card_id": card["card_id"], "domain": card["domain"], "sense": card["sense"],
        "text": card["definition"][language] + " " + card["example"][language],
        "source_id": card["source_id"], "source_label": card["source_label"], "source_url": url,
    }


def _mode() -> str:
    return os.getenv("AAROH_RAG_MODE", "off")


def warmup() -> dict:
    """Called explicitly by M1's background worker. Requests never load E5."""
    try:
        version, entries = lexical.corpus()
    except (OSError, ValueError, KeyError, TypeError):
        return {"method": "none", "corpus_version": "unavailable"}
    mode = _mode()
    method = "lexical" if mode in ("lexical", "hybrid") else "none"
    if mode == "hybrid" and dense.warmup(version, entries):
        method = "hybrid"
    return {"method": method, "corpus_version": version}


def retrieve(request: dict) -> dict:
    """Return one grounded snippet, localized alternatives, or an empty v1 result."""
    result = {
        "v": 1, "status": "unavailable", "domain": None, "sense": None,
        "hits": [], "choices": [], "method": "none", "corpus_version": "unavailable",
    }
    try:
        version, entries = lexical.corpus()
    except (OSError, ValueError, KeyError, TypeError):
        return result
    result["corpus_version"] = version
    mode = _mode()
    if mode not in ("lexical", "hybrid"):
        return result
    result["status"] = "miss"
    if not _valid(request):
        return result
    try:
        explicit = schema.normalize_domain(request["explicit_domain"])
        hint = schema.normalize_domain(request["domain_hint"])
    except ValueError:
        return result

    query = request["query"]
    recent = request["recent_concepts"]
    language = request["language"]
    result["method"] = "lexical"
    language_only, evidence = lexical.analyze(query, entries, explicit)
    if language_only:
        candidates = rank.followup(entries, recent, explicit, hint)
    else:
        candidates = rank.lexical_candidates(evidence, hint, explicit, recent)
        if not candidates and evidence and mode == "hybrid":
            similarities = dense.similarities(query, version)
            if similarities is not None:
                result["method"] = "hybrid"
                candidates = rank.fuse(evidence, similarities, explicit)

    if len(candidates) > 1:
        result["status"] = "clarify"
        result["choices"] = [
            {"domain": c["domain"], "sense": c["sense"], "label": c["sense_label"][language]}
            for c in candidates
        ]
    elif candidates:
        card = candidates[0]
        result.update(status="resolved", domain=card["domain"], sense=card["sense"],
                      hits=[_hit(card, language)])
    return result
