"""Resolve independently supported senses, or return localized alternatives."""

from .lexical import Entry, Evidence


def followup(entries: tuple[Entry, ...], recent: list[str], explicit: str | None,
             hint: str | None) -> list[dict]:
    """Use the caller's latest supplied subject only for language-only requests."""
    for identifier in reversed(recent):
        matches = [entry.card for entry in entries if identifier in (
            entry.card["sense"], entry.card["card_id"], entry.card["concept"],
        )]
        if matches:
            if explicit:
                matches = [c for c in matches if c["domain"] == explicit]
            elif len(matches) > 1 and hint:
                matches = [c for c in matches if c["domain"] == hint] or matches
            return matches[:3]
    return []


def score(item: Evidence) -> int:
    # Each independent clue buys one evidence tier (shared -> named -> phrase).
    # An exclusion cancels two tiers. A previous domain cannot cross a tier.
    return item.strength + 2 * (item.context + item.unit) - 4 * item.excluded


def lexical_candidates(evidence: list[Evidence], hint: str | None, explicit: str | None,
                       recent: list[str]) -> list[dict]:
    ranked = []
    for item in evidence:
        card = item.card
        if not item.strength or (explicit and card["domain"] != explicit):
            continue
        points = score(item)
        if explicit and not item.context:
            points += 2
        if points <= 0:
            continue
        preferred = not explicit and (card["domain"] == hint or card["sense"] in recent
                                      or card["card_id"] in recent)
        ranked.append((points, preferred, item.bm25, item.overlap, card))

    if not ranked:
        # Lightweight BM25 fallback for paraphrased queries with no exact/fuzzy alias hit.
        # Require strong multi-term field support and a clear margin over runner-up so
        # unknown queries, homonyms, and weak partial matches abstain safely.
        bm25_pool = [
            item for item in evidence
            if not item.excluded and item.bm25_hits >= 2
            and (not explicit or item.card["domain"] == explicit)
        ]
        if not bm25_pool:
            return []
        bm25_pool.sort(key=lambda e: (-e.bm25, -e.bm25_hits, -int(e.context), e.card["card_id"]))
        top = bm25_pool[0]
        second = bm25_pool[1].bm25 if len(bm25_pool) > 1 else 0.0
        margin = top.bm25 - second if second > 0.0 else top.bm25
        # Tier 1: strong 3+ term field match with clear margin.
        if top.bm25 >= 8.5 and top.bm25_hits >= 3 and margin >= 2.5:
            return [top.card]
        # Tier 2: high-specificity 2-term match (e.g. two rare terms with >4.5 lead).
        if top.bm25 >= 9.0 and top.bm25_hits >= 2 and margin >= 4.5:
            return [top.card]
        return []

    ranked.sort(key=lambda row: (-row[0], -row[1], -row[2], -row[3], row[4]["card_id"]))
    best = ranked[0][0]
    # 3 = one named alias, or one shared word plus independent evidence.
    # Context from a previous turn can order choices, never break a close tie.
    close_rows = [row for row in ranked if best - row[0] < 2]
    if len(close_rows) == 1 and best < 3:
        return []
    # Within the same domain on a non-comparison query, a card with substantially
    # stronger BM25/definition coverage wins the tie over an embedded noun match.
    if len(close_rows) >= 2:
        top_row = close_rows[0]
        domains = {row[4]["domain"] for row in close_rows}
        concepts = {row[4]["concept"] for row in close_rows}
        is_vs = any(item.is_comparison for item in evidence if item.card["card_id"] == top_row[4]["card_id"])
        if (not is_vs and len(domains) == 1 and len(concepts) > 1
                and top_row[2] >= 6.0 and top_row[3] >= 2
                and top_row[2] - close_rows[1][2] >= 2.5
                and top_row[3] - close_rows[1][3] >= 1):
            return [top_row[4]]
    return [row[4] for row in close_rows[:3]]


def _reciprocal_ranks(scores: dict) -> dict[str, float]:
    """Tied scores share a rank. Items absent from a list contribute zero."""
    previous = None
    ranks = {}
    for position, (card_id, score) in enumerate(
        sorted(scores.items(), key=lambda pair: (-pair[1], pair[0])), start=1
    ):
        if score != previous:
            rank = position
            previous = score
        ranks[card_id] = 1 / (60 + rank)
    return ranks


def fuse(evidence: list[Evidence], similarities: dict[str, float],
         explicit: str | None) -> list[dict]:
    """Fuse ranks on the same eligible cards, allowing dense-only paraphrases."""
    candidates = {
        e.card["card_id"]: e for e in evidence
        if not e.excluded and e.card["card_id"] in similarities
        and (not explicit or e.card["domain"] == explicit)
    }
    if not candidates:
        return []
    semantic = {key: similarities[key] for key in candidates}
    terms = {key: item.overlap for key, item in candidates.items() if item.overlap}
    dense_ranks = _reciprocal_ranks(semantic)
    lexical_ranks = _reciprocal_ranks(terms)
    fused = {key: value + lexical_ranks.get(key, 0) for key, value in dense_ranks.items()}
    best = max(sorted(fused), key=fused.get)
    other_fused = max((value for key, value in fused.items() if key != best), default=0)
    other_semantic = max((value for key, value in semantic.items() if key != best), default=-1)
    # Provisional confidence guards for the opt-in model. Without independent
    # lexical support, require a distinct lead in cosine similarity as well.
    if fused[best] <= other_fused or semantic[best] < 0.8:
        return []
    corroborated = terms.get(best, 0) >= 2 and lexical_ranks.get(best) == max(lexical_ranks.values())
    if not corroborated and semantic[best] - other_semantic < 0.03:
        return []
    return [candidates[best].card]
