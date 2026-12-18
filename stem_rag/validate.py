"""Offline deterministic validation CLI for the stem_rag card corpus.

Usage:
    python -m stem_rag.validate
    python -m stem_rag.validate --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from stem_rag.schema import (
    CANONICAL_DOMAINS,
    REQUIRED_ALIAS_GROUPS,
    corpus_version,
    load_cards,
    validate_corpus,
)

__all__ = ["load_cards", "validate_corpus", "summarize_corpus", "main"]


def summarize_corpus(*, cards_dir: Path | str | None = None) -> dict[str, Any]:
    """Build a deterministic summary of reviewed/unreviewed cards and validation errors."""
    errors = validate_corpus(cards_dir=cards_dir)
    reviewed: list[dict[str, Any]] = []
    all_cards: list[dict[str, Any]] = []
    try:
        all_cards = load_cards(include_ineligible=True, cards_dir=cards_dir)
        reviewed = load_cards(include_ineligible=False, cards_dir=cards_dir)
    except (OSError, ValueError) as exc:
        if not errors:
            errors = [str(exc)]

    domain_counts = {domain: 0 for domain in CANONICAL_DOMAINS}
    alias_counts = {group: 0 for group in REQUIRED_ALIAS_GROUPS}
    concepts_by_name: dict[str, list[str]] = defaultdict(list)

    for card in reviewed:
        domain = card.get("domain")
        if domain in domain_counts:
            domain_counts[domain] += 1
        aliases = card.get("aliases")
        if isinstance(aliases, dict):
            for group in REQUIRED_ALIAS_GROUPS:
                entries = aliases.get(group)
                if isinstance(entries, list):
                    alias_counts[group] += len(entries)
        concept = card.get("concept")
        card_id = card.get("card_id")
        if isinstance(concept, str) and isinstance(card_id, str):
            concepts_by_name[concept].append(card_id)

    unreviewed_cards = [
        card for card in all_cards
        if not (card.get("review_status") == "reviewed" and card.get("eligible") is True)
    ]
    contrasts = {
        concept: sorted(ids)
        for concept, ids in sorted(concepts_by_name.items())
        if len(ids) > 1
    }

    version = corpus_version(reviewed) if not errors and reviewed else None
    return {
        "valid": not errors,
        "corpus_version": version,
        "reviewed_count": len(reviewed),
        "unreviewed_count": len(unreviewed_cards),
        "total_count": len(all_cards),
        "domains": domain_counts,
        "alias_counts": alias_counts,
        "contrasts": contrasts,
        "unreviewed_cards": [
            {
                "card_id": card.get("card_id"),
                "domain": card.get("domain"),
                "review_status": card.get("review_status"),
                "eligible": card.get("eligible"),
            }
            for card in unreviewed_cards
        ],
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    """Run offline validation and print a summary or error diagnostics."""
    parser = argparse.ArgumentParser(description="Validate stem_rag concept cards offline.")
    parser.add_argument(
        "--cards-dir",
        type=Path,
        default=None,
        help="Optional directory containing card JSON files (defaults to stem_rag/cards).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit validation summary as deterministic JSON.",
    )
    args = parser.parse_args(argv)

    summary = summarize_corpus(cards_dir=args.cards_dir)

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    elif summary["valid"]:
        print(f"Validation passed: {summary['corpus_version']}")
        print(
            f"Cards: {summary['reviewed_count']} reviewed (eligible), "
            f"{summary['unreviewed_count']} unreviewed/ineligible, "
            f"{summary['total_count']} total"
        )
        domain_line = ", ".join(f"{domain}={count}" for domain, count in summary["domains"].items())
        print(f"Domains: {domain_line}")
        alias_line = ", ".join(f"{group}={count}" for group, count in summary["alias_counts"].items())
        print(f"Aliases: {alias_line}")
        contrast_line = ", ".join(
            f"{concept}({len(ids)})" for concept, ids in summary["contrasts"].items()
        )
        print(f"Contrasts: {contrast_line}")
        if summary["unreviewed_cards"]:
            gaps = ", ".join(
                f"{item['card_id']}[{item['review_status']}]"
                for item in summary["unreviewed_cards"]
            )
            print(f"Unreviewed gaps (excluded from retrieval): {gaps}")
    else:
        print(f"Validation failed with {len(summary['errors'])} error(s):", file=sys.stderr)
        for err in summary["errors"]:
            print(f" - {err}", file=sys.stderr)

    return 0 if summary["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
