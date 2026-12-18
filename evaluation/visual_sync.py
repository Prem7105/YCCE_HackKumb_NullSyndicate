"""Independent offline analysis of normalized, calibrated evidence events."""
import argparse
import json
import math
from pathlib import Path
import numpy as np


def analyze(events):
    active = {}
    starts = {}
    active_clause = {}
    expected = set()
    seen_paints = set()
    valid = set()
    samples = []
    stale = duplicate = early = unknown = 0
    for e in events:
        kind = e["kind"]
        session, turn = e["session"], e["turn"]
        if not isinstance(session, str) or not session or type(turn) is not int or turn < 0:
            raise ValueError("Invalid session/turn")
        if kind == "vad.speech_start":
            if turn >= active.get(session, turn):
                active[session] = turn
                active_clause.pop(session, None)
            continue
        if kind not in ("visual.expected", "playback.start", "playback.cut", "playback.complete", "visual.paint"):
            continue
        clause = e["clause"]
        if type(clause) is not int or clause < 0:
            raise ValueError("Invalid clause")
        key = (session, turn, clause)
        if kind == "visual.expected":
            expected.add(key)
            continue
        if kind == "playback.start":
            if turn >= active.get(session, turn):
                active[session] = turn
                previous = active_clause.get(session)
                if previous is not None and previous != key:
                    starts[previous][1] = False
                starts.setdefault(key, [e, True])
                active_clause[session] = key
            continue
        if kind in ("playback.cut", "playback.complete"):
            if key in starts:
                starts[key][1] = False
            continue
        if key in seen_paints:
            duplicate += 1
        seen_paints.add(key)
        if turn < active.get(session, turn) or (key in starts and not starts[key][1]):
            stale += 1
            continue
        if key not in starts:
            early += 1
            continue
        if key in valid:
            continue
        start = starts[key][0]
        a, b = start.get("time_ms"), e.get("time_ms")
        if (not e.get("clock_id") or e.get("clock_id") != start.get("clock_id")
                or any(type(t) not in (int, float) or not math.isfinite(t) for t in (a, b))):
            unknown += 1
            continue
        valid.add(key)
        samples.append(float(b-a))
    abs_samples = np.abs(samples)
    return {"valid_samples": len(samples), "signed_skew_ms": samples,
            "p50_absolute_ms": float(np.percentile(abs_samples, 50)) if samples else None,
            "p95_absolute_ms": float(np.percentile(abs_samples, 95)) if samples else None,
            "missing_expected": [list(k) for k in sorted(expected-valid)],
            "stale_paints": stale, "duplicate_paints": duplicate,
            "paint_before_start": early, "unknown_clock_comparisons": unknown,
            "note": "Offline analysis only; first animation frame is a paint proxy."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace", type=Path)
    args = p.parse_args()
    print(json.dumps(analyze(json.loads(args.trace.read_text(encoding="utf-8-sig"))), indent=2))


if __name__ == "__main__":
    main()
