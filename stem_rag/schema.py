"""Shared schema, normalization, loading, and validation for stem_rag cards.

This module defines the offline-only card corpus contract shared between the
curated card corpus (Member 3 corpus/validation) and the retrieval engine
(``stem_rag``). Importing or calling functions in this module never performs
network calls, never loads embedding models, and never imports app/provider code.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CANONICAL_DOMAINS: tuple[str, ...] = (
    "circuits",
    "graph",
    "calculus",
    "signals",
    "complexity",
    "algebra",
    "probability",
    "ml",
)
DOMAIN_ALIASES: dict[str, str] = {
    "graphs": "graph",
}
SUPPORTED_LANGUAGES: tuple[str, ...] = ("en-IN", "hi-IN", "mr-IN")
REQUIRED_ALIAS_GROUPS: tuple[str, ...] = ("en-IN", "hi-IN", "mr-IN", "romanized")
VALID_REVIEW_STATUSES: tuple[str, ...] = ("reviewed", "unreviewed", "draft", "rejected")

MAX_HIT_TEXT_CHARS = 480
MAX_DEFINITION_CHARS = 320
MAX_EXAMPLE_CHARS = 240
MAX_SENSE_LABEL_CHARS = 80
MAX_SOURCE_LABEL_CHARS = 80
MAX_EXCLUSION_CHARS = 80
MAX_ALIAS_CHARS = 96
MAX_SYMBOL_CHARS = 48
MAX_UNIT_CHARS = 32
MAX_CITATION_CHARS = 240

CARDS_DIR: Path = Path(__file__).resolve().parent / "cards"

_CARD_ID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.v[1-9]\d*$")
_SNAKE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
_ALLOWED_FORMAT_CHARS = frozenset({"\u200c", "\u200d"})
_MARKDOWN_OR_MARKUP_RE = re.compile(
    r"(?:```|\*\*|__|</?(?:script|iframe|style|html|body)\b|\\(?:frac|begin|end|textbf|mathrm)\b)",
    re.IGNORECASE,
)
_PLACEHOLDER_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "example.com", "example.org", "example.net"})
_PLACEHOLDER_TEXT = frozenset({"tbd", "todo", "fixme", "n/a", "none", "unknown", "placeholder"})

REQUIRED_CARD_FIELDS: tuple[str, ...] = (
    "card_id",
    "domain",
    "concept",
    "sense",
    "sense_label",
    "aliases",
    "symbols",
    "definition",
    "example",
    "exclusions",
    "units",
    "source_id",
    "source_label",
    "citation",
    "source_url",
    "revision",
    "review_status",
    "eligible",
)


def normalize_domain(domain: str | None) -> str | None:
    """Normalize a domain query/hint string to one of CANONICAL_DOMAINS.

    Accepts ``None`` (returns ``None``) and maps ``"graphs"`` to ``"graph"``.
    Raises ``ValueError`` for unsupported or malformed domain strings.
    """
    if domain is None:
        return None
    if not isinstance(domain, str):
        raise ValueError(f"Domain must be a string or None, got {type(domain).__name__}")
    cleaned = unicodedata.normalize("NFKC", domain).strip().casefold()
    if not cleaned:
        raise ValueError("Domain must not be empty")
    canonical = DOMAIN_ALIASES.get(cleaned, cleaned)
    if canonical not in CANONICAL_DOMAINS:
        raise ValueError(f"Unsupported domain: {domain!r}")
    return canonical


def _has_bad_control_or_format(text: str) -> str | None:
    """Return a diagnostic message if text contains disallowed control/format chars."""
    for idx, ch in enumerate(text):
        cat = unicodedata.category(ch)
        if cat in {"Cc", "Cs", "Co", "Cn", "Zl", "Zp"}:
            return f"disallowed Unicode {cat} character U+{ord(ch):04X} at index {idx}"
        if cat == "Cf" and ch not in _ALLOWED_FORMAT_CHARS:
            return f"disallowed Unicode format character U+{ord(ch):04X} at index {idx}"
    return None


def _check_clean_text(
    value: Any,
    field_name: str,
    *,
    max_len: int,
    allow_markup: bool = False,
) -> tuple[str | None, list[str]]:
    """Validate a required non-empty plain-text string without control chars."""
    errors: list[str] = []
    if not isinstance(value, str):
        return None, [f"{field_name}: expected str, got {type(value).__name__}"]
    bad = _has_bad_control_or_format(value)
    if bad:
        errors.append(f"{field_name}: {bad}")
    stripped = value.strip()
    if not stripped:
        errors.append(f"{field_name}: must be a non-empty string")
        return None, errors
    if value != stripped:
        errors.append(f"{field_name}: must not have leading or trailing whitespace")
    if len(stripped) > max_len:
        errors.append(f"{field_name}: length {len(stripped)} exceeds max {max_len}")
    if stripped.casefold() in _PLACEHOLDER_TEXT:
        errors.append(f"{field_name}: placeholder value {stripped!r} is not allowed")
    if not allow_markup and _MARKDOWN_OR_MARKUP_RE.search(stripped):
        errors.append(f"{field_name}: contains disallowed markdown, HTML, or raw LaTeX markup")
    return stripped, errors


def _validate_https_url(url: Any, field_name: str) -> list[str]:
    """Validate that source_url is None or a clean HTTPS URL without touching network."""
    if url is None:
        return []
    if not isinstance(url, str):
        return [f"{field_name}: expected HTTPS URL string or None, got {type(url).__name__}"]
    bad = _has_bad_control_or_format(url)
    if bad:
        return [f"{field_name}: {bad}"]
    if not url or url != url.strip() or any(ch.isspace() for ch in url):
        return [f"{field_name}: URL must not be empty or contain whitespace"]
    if not url.isascii():
        return [f"{field_name}: URL must be ASCII"]
    parts = urlsplit(url)
    if parts.scheme != "https":
        return [f"{field_name}: URL must use lowercase 'https://' scheme, got {parts.scheme!r}"]
    if not parts.netloc or not parts.hostname:
        return [f"{field_name}: URL must include a valid hostname"]
    if "@" in parts.netloc:
        return [f"{field_name}: URL must not contain embedded credentials"]
    host = parts.hostname.lower()
    if "." not in host or host in _PLACEHOLDER_HOSTS or host.endswith(".local"):
        return [f"{field_name}: URL hostname {host!r} is invalid or placeholder"]
    return []


def _strict_json_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate JSON object keys deterministically during load."""
    obj: dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key {key!r}")
        obj[key] = val
    return obj


def _read_card_file(path: Path) -> list[Any]:
    """Read one JSON card file and return raw card entries."""
    raw_text = path.read_text(encoding="utf-8")
    if raw_text.startswith("\ufeff"):
        raise ValueError(f"{path.name}: UTF-8 BOM is not allowed")
    data = json.loads(raw_text, object_pairs_hook=_strict_json_pairs_hook)
    if isinstance(data, dict) and isinstance(data.get("cards"), list) and set(data) <= {"cards", "notes"}:
        return list(data["cards"])
    if isinstance(data, list):
        return list(data)
    raise ValueError(f"{path.name}: expected a JSON list of cards or {{'cards': [...]}}")


def _is_eligible_reviewed(card: Any) -> bool:
    return (
        isinstance(card, dict)
        and card.get("review_status") == "reviewed"
        and card.get("eligible") is True
    )


def load_cards(
    *,
    include_ineligible: bool = False,
    cards_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Load concept cards from ``stem_rag/cards/*.json``.

    By default returns deep copies of eligible reviewed cards only
    (``review_status == "reviewed"`` and ``eligible is True``), sorted
    deterministically by ``card_id``. Pass ``include_ineligible=True`` to include
    unreviewed or ineligible drafts (for validation and reporting).
    """
    directory = Path(cards_dir) if cards_dir is not None else CARDS_DIR
    if not directory.is_dir():
        raise FileNotFoundError(f"Cards directory does not exist: {directory}")
    files = sorted(directory.glob("*.json"), key=lambda p: p.name)
    if not files:
        raise ValueError(f"No JSON card files found in {directory}")

    loaded: list[dict[str, Any]] = []
    for path in files:
        if path.is_symlink():
            raise ValueError(f"Symlink card file is not allowed: {path.name}")
        entries = _read_card_file(path)
        for entry in entries:
            if not isinstance(entry, dict):
                if include_ineligible:
                    raise ValueError(f"{path.name}: every card entry must be a JSON object")
                continue
            if include_ineligible or _is_eligible_reviewed(entry):
                loaded.append(copy.deepcopy(entry))

    if include_ineligible:
        loaded.sort(key=lambda item: (str(item.get("card_id", "")), str(item.get("domain", ""))))
    else:
        loaded.sort(key=lambda item: str(item["card_id"]))
    return loaded


def corpus_version(
    cards: list[dict[str, Any]] | None = None,
    *,
    cards_dir: Path | str | None = None,
) -> str:
    """Return a deterministic content-addressed version identifier for eligible cards."""
    eligible_cards = (
        [copy.deepcopy(card) for card in cards if _is_eligible_reviewed(card)]
        if cards is not None
        else load_cards(include_ineligible=False, cards_dir=cards_dir)
    )
    eligible_cards.sort(key=lambda item: str(item.get("card_id", "")))
    canonical = json.dumps(eligible_cards, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"stem-v1-{digest}"


def validate_card(
    card: Any,
    *,
    seen_ids: set[str] | None = None,
    seen_domain_senses: set[tuple[str, str]] | None = None,
    location: str = "<card>",
) -> list[str]:
    """Validate a single concept card dictionary and return diagnostic errors."""
    errors: list[str] = []
    if not isinstance(card, dict):
        return [f"{location}: card must be a JSON object, got {type(card).__name__}"]

    missing = [field for field in REQUIRED_CARD_FIELDS if field not in card]
    if missing:
        errors.append(f"{location}: missing required field(s): {', '.join(missing)}")

    extra = sorted(set(card) - set(REQUIRED_CARD_FIELDS))
    if extra:
        errors.append(f"{location}: unexpected field(s): {', '.join(extra)}")

    card_id = card.get("card_id")
    prefix = f"{location}[{card_id}]" if isinstance(card_id, str) and card_id else location
    if not isinstance(card_id, str) or not _CARD_ID_RE.fullmatch(card_id):
        errors.append(
            f"{prefix}: card_id must be ASCII '<domain>.<sense>.v<n>' (got {card_id!r})"
        )
    elif seen_ids is not None:
        if card_id in seen_ids:
            errors.append(f"{prefix}: duplicate card_id {card_id!r}")
        else:
            seen_ids.add(card_id)

    domain = card.get("domain")
    if not isinstance(domain, str) or domain not in CANONICAL_DOMAINS:
        if isinstance(domain, str) and domain.strip().casefold() == "graphs":
            errors.append(f"{prefix}: domain 'graphs' must be stored as canonical 'graph'")
        else:
            errors.append(
                f"{prefix}: invalid domain {domain!r}; expected one of {', '.join(CANONICAL_DOMAINS)}"
            )
    elif isinstance(card_id, str) and _CARD_ID_RE.fullmatch(card_id):
        id_domain = card_id.split(".", 1)[0]
        if id_domain != domain:
            errors.append(
                f"{prefix}: card_id domain prefix {id_domain!r} does not match domain {domain!r}"
            )

    concept = card.get("concept")
    if not isinstance(concept, str) or not _SNAKE_ID_RE.fullmatch(concept):
        errors.append(f"{prefix}: concept must be ASCII snake_case, got {concept!r}")

    sense = card.get("sense")
    if not isinstance(sense, str) or not _SNAKE_ID_RE.fullmatch(sense):
        errors.append(f"{prefix}: sense must be ASCII snake_case, got {sense!r}")

    if (
        isinstance(domain, str)
        and domain in CANONICAL_DOMAINS
        and isinstance(sense, str)
        and _SNAKE_ID_RE.fullmatch(sense)
        and seen_domain_senses is not None
    ):
        pair = (domain, sense)
        if pair in seen_domain_senses:
            errors.append(f"{prefix}: duplicate (domain, sense) pair {pair!r}")
        else:
            seen_domain_senses.add(pair)

    review_status = card.get("review_status")
    if not isinstance(review_status, str) or review_status not in VALID_REVIEW_STATUSES:
        errors.append(
            f"{prefix}: invalid review_status {review_status!r}; "
            f"expected one of {', '.join(VALID_REVIEW_STATUSES)}"
        )

    eligible = card.get("eligible")
    if type(eligible) is not bool:
        errors.append(f"{prefix}: eligible must be a boolean, got {type(eligible).__name__}")
    elif eligible is True and review_status != "reviewed":
        errors.append(
            f"{prefix}: unreviewed card (review_status={review_status!r}) cannot be marked eligible=True"
        )

    revision = card.get("revision")
    if type(revision) is not int or revision < 1:
        errors.append(f"{prefix}: revision must be an integer >= 1, got {revision!r}")

    # Validate sense_label (short localized choices for clarify responses)
    sense_label = card.get("sense_label")
    if not isinstance(sense_label, dict):
        errors.append(f"{prefix}: sense_label must be an object with {', '.join(SUPPORTED_LANGUAGES)}")
    else:
        for lang in SUPPORTED_LANGUAGES:
            if lang not in sense_label:
                errors.append(f"{prefix}: sense_label missing language {lang!r}")
                continue
            label_text, label_errs = _check_clean_text(
                sense_label[lang], f"{prefix}.sense_label[{lang}]", max_len=MAX_SENSE_LABEL_CHARS
            )
            errors.extend(label_errs)
            if label_text and lang in {"hi-IN", "mr-IN"} and not _DEVANAGARI_RE.search(label_text):
                errors.append(f"{prefix}.sense_label[{lang}]: expected Devanagari translation")
        extra_labels = sorted(set(sense_label) - set(SUPPORTED_LANGUAGES))
        if extra_labels:
            errors.append(f"{prefix}.sense_label: unexpected language key(s) {', '.join(extra_labels)}")

    # Validate aliases across English, Hindi, Marathi, and Romanized forms
    aliases = card.get("aliases")
    if not isinstance(aliases, dict):
        errors.append(f"{prefix}: aliases must be an object with {', '.join(REQUIRED_ALIAS_GROUPS)}")
    else:
        for group in REQUIRED_ALIAS_GROUPS:
            if group not in aliases:
                errors.append(f"{prefix}: aliases missing required group {group!r}")
                continue
            entries = aliases[group]
            if not isinstance(entries, list) or not entries:
                errors.append(f"{prefix}.aliases[{group}]: must be a non-empty list of strings")
                continue
            seen_group: set[str] = set()
            for idx, item in enumerate(entries):
                text, item_errs = _check_clean_text(
                    item, f"{prefix}.aliases[{group}][{idx}]", max_len=MAX_ALIAS_CHARS
                )
                errors.extend(item_errs)
                if text is None:
                    continue
                folded = unicodedata.normalize("NFKC", text).casefold()
                if folded in seen_group:
                    errors.append(f"{prefix}.aliases[{group}]: duplicate alias {text!r}")
                seen_group.add(folded)
                if group in {"hi-IN", "mr-IN"} and not _DEVANAGARI_RE.search(text):
                    errors.append(
                        f"{prefix}.aliases[{group}][{idx}]: expected Devanagari script in {text!r}"
                    )
                if group in {"en-IN", "romanized"} and not _ASCII_LETTER_RE.search(text):
                    errors.append(
                        f"{prefix}.aliases[{group}][{idx}]: expected Latin/ASCII letters in {text!r}"
                    )
        extra_groups = sorted(set(aliases) - set(REQUIRED_ALIAS_GROUPS))
        if extra_groups:
            errors.append(f"{prefix}.aliases: unexpected group(s) {', '.join(extra_groups)}")

    # Validate symbols and units (preserve exact case)
    for list_field, max_len in (("symbols", MAX_SYMBOL_CHARS), ("units", MAX_UNIT_CHARS)):
        values = card.get(list_field)
        if not isinstance(values, list):
            errors.append(f"{prefix}.{list_field}: must be a list of strings")
        else:
            seen_items: set[str] = set()
            for idx, item in enumerate(values):
                text, item_errs = _check_clean_text(
                    item, f"{prefix}.{list_field}[{idx}]", max_len=max_len, allow_markup=True
                )
                errors.extend(item_errs)
                if text is not None:
                    if text in seen_items:
                        errors.append(f"{prefix}.{list_field}: duplicate entry {text!r}")
                    seen_items.add(text)

    # Validate definition and example across all supported languages
    definition = card.get("definition")
    example = card.get("example")
    if not isinstance(definition, dict):
        errors.append(f"{prefix}: definition must be an object with {', '.join(SUPPORTED_LANGUAGES)}")
    if not isinstance(example, dict):
        errors.append(f"{prefix}: example must be an object with {', '.join(SUPPORTED_LANGUAGES)}")

    if isinstance(definition, dict) and isinstance(example, dict):
        for lang in SUPPORTED_LANGUAGES:
            def_text = None
            ex_text = None
            if lang not in definition:
                errors.append(f"{prefix}: definition missing language {lang!r}")
            else:
                def_text, def_errs = _check_clean_text(
                    definition[lang], f"{prefix}.definition[{lang}]", max_len=MAX_DEFINITION_CHARS
                )
                errors.extend(def_errs)
                if def_text and lang in {"hi-IN", "mr-IN"} and not _DEVANAGARI_RE.search(def_text):
                    errors.append(f"{prefix}.definition[{lang}]: expected Devanagari text")

            if lang not in example:
                errors.append(f"{prefix}: example missing language {lang!r}")
            else:
                ex_text, ex_errs = _check_clean_text(
                    example[lang], f"{prefix}.example[{lang}]", max_len=MAX_EXAMPLE_CHARS
                )
                errors.extend(ex_errs)
                if ex_text and lang in {"hi-IN", "mr-IN"} and not _DEVANAGARI_RE.search(ex_text):
                    errors.append(f"{prefix}.example[{lang}]: expected Devanagari text")

            if def_text and ex_text and len(def_text) + 1 + len(ex_text) > MAX_HIT_TEXT_CHARS:
                errors.append(
                    f"{prefix}[{lang}]: combined definition + example length "
                    f"({len(def_text) + 1 + len(ex_text)}) exceeds {MAX_HIT_TEXT_CHARS} chars"
                )

        for field_name, obj in (("definition", definition), ("example", example)):
            extra_langs = sorted(set(obj) - set(SUPPORTED_LANGUAGES))
            if extra_langs:
                errors.append(f"{prefix}.{field_name}: unexpected language key(s) {', '.join(extra_langs)}")

    # Validate exclusions (required non-empty on reviewed/eligible cards)
    exclusions = card.get("exclusions")
    requires_strict_sources = review_status == "reviewed" or eligible is True
    if not isinstance(exclusions, list):
        errors.append(f"{prefix}.exclusions: must be a list of strings")
    else:
        if requires_strict_sources and not exclusions:
            errors.append(f"{prefix}.exclusions: reviewed/eligible card must include negative-evidence exclusions")
        seen_excl: set[str] = set()
        for idx, item in enumerate(exclusions):
            text, item_errs = _check_clean_text(
                item, f"{prefix}.exclusions[{idx}]", max_len=MAX_EXCLUSION_CHARS
            )
            errors.extend(item_errs)
            if text is not None:
                folded = unicodedata.normalize("NFKC", text).casefold()
                if folded in seen_excl:
                    errors.append(f"{prefix}.exclusions: duplicate exclusion {text!r}")
                seen_excl.add(folded)

    # Validate source metadata
    source_id = card.get("source_id")
    source_label = card.get("source_label")
    citation = card.get("citation")

    if requires_strict_sources:
        if not isinstance(source_id, str) or not _SOURCE_ID_RE.fullmatch(source_id):
            errors.append(f"{prefix}.source_id: must be ASCII slug (3-64 chars), got {source_id!r}")
        _, label_errs = _check_clean_text(
            source_label, f"{prefix}.source_label", max_len=MAX_SOURCE_LABEL_CHARS
        )
        errors.extend(label_errs)
        _, cit_errs = _check_clean_text(
            citation, f"{prefix}.citation", max_len=MAX_CITATION_CHARS
        )
        errors.extend(cit_errs)
    else:
        if source_id is not None and (not isinstance(source_id, str) or not _SOURCE_ID_RE.fullmatch(source_id)):
            errors.append(f"{prefix}.source_id: must be None or ASCII slug, got {source_id!r}")
        if source_label is not None:
            _, label_errs = _check_clean_text(
                source_label, f"{prefix}.source_label", max_len=MAX_SOURCE_LABEL_CHARS
            )
            errors.extend(label_errs)
        if citation is not None:
            _, cit_errs = _check_clean_text(
                citation, f"{prefix}.citation", max_len=MAX_CITATION_CHARS
            )
            errors.extend(cit_errs)

    errors.extend(_validate_https_url(card.get("source_url"), f"{prefix}.source_url"))
    return errors


def validate_cards(
    cards: list[Any],
    *,
    min_per_domain: int = 0,
    location: str = "<corpus>",
) -> list[str]:
    """Validate a sequence of card objects and return all diagnostic errors."""
    errors: list[str] = []
    if not isinstance(cards, list):
        return [f"{location}: corpus must be a list of cards, got {type(cards).__name__}"]

    seen_ids: set[str] = set()
    seen_domain_senses: set[tuple[str, str]] = set()
    reviewed_counts = {domain: 0 for domain in CANONICAL_DOMAINS}

    for idx, card in enumerate(cards):
        item_loc = f"{location}[{idx}]"
        card_errors = validate_card(
            card,
            seen_ids=seen_ids,
            seen_domain_senses=seen_domain_senses,
            location=item_loc,
        )
        errors.extend(card_errors)
        if _is_eligible_reviewed(card):
            domain = card.get("domain")
            if domain in reviewed_counts:
                reviewed_counts[domain] += 1

    if min_per_domain > 0:
        for domain in CANONICAL_DOMAINS:
            count = reviewed_counts[domain]
            if count < min_per_domain:
                errors.append(
                    f"{location}: domain {domain!r} has {count} eligible reviewed card(s), "
                    f"expected at least {min_per_domain}"
                )

    return errors


def validate_corpus(
    cards_dir: Path | str | None = None,
    *,
    min_per_domain: int | None = None,
) -> list[str]:
    """Validate all JSON card files in ``cards_dir`` deterministically and offline.

    When called with ``cards_dir=None`` (the default repository corpus), enforces
    at least 3 eligible reviewed cards per canonical domain in addition to all
    per-card schema, duplicate-ID, translation, control-character, URL, and
    review-status checks.
    """
    directory = Path(cards_dir) if cards_dir is not None else CARDS_DIR
    required_min = 3 if (cards_dir is None and min_per_domain is None) else (min_per_domain or 0)

    if not directory.is_dir():
        return [f"Cards directory does not exist: {directory}"]

    files = sorted(directory.glob("*.json"), key=lambda p: p.name)
    if not files:
        return [f"No JSON card files found in {directory}"]

    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_domain_senses: set[tuple[str, str]] = set()
    reviewed_counts = {domain: 0 for domain in CANONICAL_DOMAINS}

    for path in files:
        if path.is_symlink():
            errors.append(f"{path.name}: symlink card file is not allowed")
            continue
        try:
            entries = _read_card_file(path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            errors.append(f"{path.name}: failed to parse JSON cards ({exc})")
            continue

        for idx, card in enumerate(entries):
            card_errors = validate_card(
                card,
                seen_ids=seen_ids,
                seen_domain_senses=seen_domain_senses,
                location=f"{path.name}[{idx}]",
            )
            errors.extend(card_errors)
            if _is_eligible_reviewed(card):
                domain = card.get("domain")
                if domain in reviewed_counts:
                    reviewed_counts[domain] += 1

    if required_min > 0:
        for domain in CANONICAL_DOMAINS:
            count = reviewed_counts[domain]
            if count < required_min:
                errors.append(
                    f"corpus: domain {domain!r} has {count} eligible reviewed card(s), "
                    f"expected at least {required_min}"
                )

    return errors
