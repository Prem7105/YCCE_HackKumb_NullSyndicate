"""Secondary pre-existing retrieval probes, evaluated without fetching any documents."""
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

from router import classify
import stem_scope
from .classifier import decide


def crosscheck(section="cases"):
    path = Path(__file__).resolve().parents[2] / "tests/stem_rag/eval_150_cases.json"
    rows = json.loads(path.read_text(encoding="utf8"))[section]
    counts, misses = {}, []
    for row in rows:
        req, key = row["request"], row["expected_status"]
        if key not in ("resolved", "clarify"):
            continue  # Retrieval misses and resource errors have no gold domain-gate outcome.
        state = SimpleNamespace(question=req["query"], topic=req.get("domain_hint"),
                                last_question="", recent_concepts=req["recent_concepts"],
                                memory=None, current_code=None, mode="tutor",
                                pending_clarification=None, viva=None, language=req["language"])
        intent = classify(state.question)
        verdict = decide(state, intent)
        totals = counts.setdefault(key, Counter())
        totals["total"] += 1
        totals["base_pass"] += int(stem_scope.allowed(state, intent))
        totals[verdict.decision] += 1
        if key == "resolved" and verdict.decision != "ALLOW" or verdict.decision == "REDIRECT":
            misses.append((row["id"], state.question, verdict.decision))
    return dict(counts=counts, misses=misses)


if __name__ == "__main__":
    print(json.dumps({s: crosscheck(s) for s in ("cases", "unseen_probes")}, ensure_ascii=False))
