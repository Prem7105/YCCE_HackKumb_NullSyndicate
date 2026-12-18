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
        ranked.append((points, preferred, card))

    if not ranked:
        return []
    ranked.sort(key=lambda row: (-row[0], -row[1], row[2]["card_id"]))
    best = ranked[0][0]
    # 3 = one named alias, or one shared word plus independent evidence.
    # Context from a previous turn can order choices, never break a close tie.
    close = [card for points, _, card in ranked if best - points < 2]
    if len(close) == 1 and best < 3:
        return []
    return close[:3]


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
