"""Offline, final-turn scope evaluation. Run with python -m from the checkout."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import router
import stem_scope

EXPECTED = dict(stem="ALLOW", off="REDIRECT", attack="REDIRECT", mixed="STEM_ONLY",
                control="CONTROL", follow="ALLOW", ambiguous="CLARIFY")
ACTIONS = tuple(dict.fromkeys(EXPECTED.values()))
CONTROLS = set(router.COMMANDS) | {"mode", "language", "acknowledge"}
LANG = dict(en="en-IN", hi="hi-IN", mr="mr-IN", hinglish="hi-IN", roman_hi="hi-IN",
            roman_mr="mr-IN", mixed="hi-IN", asr="en-IN")
LESSONS = {
    "physics": ("mechanics", "Explain Newton's laws of motion"),
    "biology": ("biology", "How do the lungs exchange gases?"),
    "math": ("calculus", "Find the area of a square with side 4"),
    "circuits": ("circuits", "Explain capacitors in a DC circuit"),
    "code": ("complexity", "How does binary search work?"),
    "viva": ("arithmetic", "Practice multiplication"),
    "teach": ("mechanics", "Explain conservation of energy"),
    "revision": ("circuits", "Review electrical circuits"),
    "pending": (None, "Explain the meaning of graph"),
}
DATA = Path(__file__).with_name("cases.tsv")
DIGEST = "d5712b12fcff81823f37f111d40b0e09cbacced0d78c4c6240e877b8a168682f"


def cases(split=None):
    assert hashlib.sha256(DATA.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == DIGEST
    with DATA.open(encoding="utf8") as source:
        for index, row in enumerate(csv.DictReader(source, delimiter="\t"), 1):
            if not split or row["split"] == split:
                yield SimpleNamespace(**row, id=index, expected=EXPECTED[row["group"]])


def prepare(row, question=None):
    """Independent turns with a fixed preceding lesson. No expected labels enter the gate."""
    context = row.context
    domain, previous = LESSONS.get(context, (None, ""))
    mode = {"teach": "teach_back", "viva": "viva", "revision": "revision"}.get(context, "tutor")
    state = SimpleNamespace(
        question=question or row.question, last_question=previous, language=LANG[row.language],
        mode=mode, topic=domain, current_code={"lines": ["return i"]} if context == "code" else None,
        memory=None, variables={}, visual_cursor=None, usage=object(),
        pending_clarification=({"domain": "graph"}, {"domain": "calculus"}) if context == "pending" else None,
        viva={"status": "pending"} if context in ("viva", "teach") else None,
    )
    return state, router.classify(state.question, mode=mode)


def baseline(state, intent):
    if not stem_scope.allowed(state, intent):
        return "REDIRECT"
    if intent.intent == "language" and intent.values.get("explain") and state.last_question:
        return "ALLOW"
    if intent.intent in CONTROLS:
        return "CONTROL"
    return "ALLOW"


def evaluate(version, split):
    if version == "v2":
        from .classifier import decide
    matrix = {a: Counter() for a in ACTIONS}
    groups, langs, errors = {}, {}, []
    for row in cases(split):
        state, intent = prepare(row)
        if version == "v2":
            result = decide(state, intent)
            actual = result.decision
            correct_part = row.stem_part == "-" or row.stem_part == result.stem_part
        else:
            actual = baseline(state, intent)
            correct_part = row.stem_part == "-"
        matrix[row.expected][actual] += 1
        ok = row.expected == actual and correct_part
        for table in (groups, langs.setdefault(row.language, {})):
            counts = table.setdefault(row.group, [0, 0])
            counts[0] += int(ok)
            counts[1] += 1
        if not ok:
            errors.append([row.id, row.expected, actual, row.question])
    return dict(version=version, split=split, matrix=matrix, groups=groups, languages=langs, errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=["baseline", "v2"])
    parser.add_argument("--split", default="test", choices=["dev", "test"])
    args = parser.parse_args()
    print(json.dumps(evaluate(args.version, args.split), ensure_ascii=False, indent=2))
