"""Conservative offline readiness check of supplied release evidence.

This cannot certify a physical microphone measurement or a candidate's identity.
It checks evidence completeness and reported numeric gates, never fabricates results.
"""
import argparse
import json
import math
from pathlib import Path
import re

import bench

CUTOFF_COVERAGE = {(lang, phase) for lang in ("hi", "mr") for phase in ("early", "middle", "late")}
NETWORK_CASES = {"512kbps", "256kbps", "128kbps", "rtt+100ms", "jitter", "outage-3s", "offline"}
MEASUREMENT_SOURCES = {"loopback", "validated_output_timestamp"}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def integer(value):
    return type(value) is int and value >= 0


def valid_sha(value, n):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{n}}}", value) is not None


def summarize_noise(windows, corrections):
    by_mode = {}
    for window in windows:
        mode = window.get("mode")
        if mode not in ("ambient", "playback") or mode in by_mode:
            raise ValueError("One distinct ambient and playback window required")
        duration, triggers = window.get("duration_s"), window.get("false_starts")
        if duration is not None and (not finite(duration) or duration == 0):
            raise ValueError("Invalid noise duration")
        if triggers is not None and not integer(triggers):
            raise ValueError("Invalid false starts")
        complete = duration is not None and duration >= 120 and triggers is not None
        by_mode[mode] = {"duration_s": duration, "false_starts": triggers,
                         "false_starts_per_min": triggers * 60 / duration if triggers is not None and duration else None,
                         "complete": complete}
    attempted, missed = corrections.get("attempted"), corrections.get("missed")
    if attempted is not None and not integer(attempted) or missed is not None and not integer(missed):
        raise ValueError("Invalid correction count")
    if attempted is not None and missed is not None and missed > attempted:
        raise ValueError("Missed corrections exceed attempts")
    complete = set(by_mode) == {"ambient", "playback"} and all(v["complete"] for v in by_mode.values()) and attempted is not None and attempted > 0 and missed is not None
    return {"windows": by_mode, "corrections": {"attempted": attempted, "missed": missed},
            "complete": complete, "note": "No official numeric false-trigger threshold supplied."}


def summarize_network(rows):
    result = {}
    for row in rows:
        name, status = row.get("case"), row.get("status")
        if name not in NETWORK_CASES or name in result or status not in ("pass", "fail", "degraded", "pending"):
            raise ValueError("Invalid or duplicate network case")
        result[name] = status
    return {"cases": result, "missing": sorted(NETWORK_CASES - set(result)),
            "complete": set(result) == NETWORK_CASES and all(v != "pending" for v in result.values()),
            "note": "Additional team stress tests, not official numeric bandwidth gates."}


def assess(data):
    """Return blockers and reported gates. No overall live stage pass claim."""
    blockers = []
    source = data.get("source")
    if source != "live":
        blockers.append("Real live evidence is required; synthetic/unspecified source cannot establish an official result.")
    if not valid_sha(data.get("candidate_sha"), 40):
        blockers.append("Locked 40-character candidate SHA is missing.")
    if not valid_sha(data.get("manifest_sha256"), 64):
        blockers.append("Private recording manifest checksum is missing.")
    if not isinstance(data.get("calibration_reference"), str) or not data["calibration_reference"].strip():
        blockers.append("External output-timing calibration reference is missing.")
    if data.get("ttfa_source") not in MEASUREMENT_SOURCES:
        blockers.append("Official TTFA requires calibrated audible-output timing, not PCM arrival or a buffer estimate.")
    rows = data.get("rows")
    attempts = data.get("interruptions", [])
    if not isinstance(attempts, list):
        raise ValueError("Interruption attempts must be a list")
    if rows is None:
        numeric = None
        blockers.append("20 paired trial rows are missing.")
    else:
        numeric = bench.score(rows, attempts, source=source or "unspecified")
        if numeric["ttfa"]["gate"] != "pass":
            blockers.append("TTFA gate is incomplete or failed.")
        if numeric["interruptions"]["gate"] != "pass":
            blockers.append("Cutoff/stale audio gate is incomplete or failed.")
        if numeric["recall"]["delta_pp"] is None:
            blockers.append("Paired raw term recall is incomplete.")
    coverage = set()
    for attempt in attempts:
        if attempt.get("language") not in ("hi", "mr") or attempt.get("phase") not in ("early", "middle", "late"):
            blockers.append("An interruption attempt lacks language/phase annotations.")
            continue
        coverage.add((attempt["language"], attempt["phase"]))
        if attempt.get("source") not in MEASUREMENT_SOURCES:
            blockers.append("Interruption source is not externally calibrated.")
        if (not finite(attempt.get("silence_duration_ms")) or attempt["silence_duration_ms"] < 50
                or attempt.get("late_bleed") is not False):
            blockers.append("Interruption lacks >=50 ms confirmed silence and no-late-bleed evidence.")
    if coverage != CUTOFF_COVERAGE:
        blockers.append("Both languages need early/middle/late interruption attempts.")
    if data.get("rapid_double_interruption_verified") is not True:
        blockers.append("Rapid double interruption verification is missing.")
    if data.get("live_unseen_mic_verified") is not True:
        blockers.append("Unseen live microphone trial is not verified.")
    if data.get("vocabulary_ack_verified") is not True:
        blockers.append("Live acknowledged vocabulary comparison is missing.")
    noise = summarize_noise(data.get("noise", []), data.get("corrections", {}))
    if not noise["complete"]:
        blockers.append("Ambient/playback false-start windows and short corrections are incomplete.")
    network = summarize_network(data.get("network", []))
    if not network["complete"]:
        blockers.append("Additional team network/fallback tests are incomplete.")
    visual = data.get("visual")
    if not isinstance(visual, dict) or visual.get("source") != "live" or not integer(visual.get("valid_samples")) or not visual["valid_samples"]:
        blockers.append("Live visual synchronization trace summary is missing.")
    elif (not integer(visual.get("stale_paints")) or visual.get("stale_paints") != 0
          or not finite(visual.get("p95_absolute_ms")) or visual.get("missing_expected") != []
          or visual.get("unknown_clock_comparisons") != 0):
        blockers.append("Visual trace has stale/missing/unverified observations.")
    token = data.get("tokens")
    if not isinstance(token, dict) or token.get("source") != "live" or token.get("quality_fully_reviewed") is not True or token.get("quality_non_regression") is not True or token.get("token_saving_percent") is None:
        blockers.append("Comparable live token ablation and quality review are incomplete or regressed.")
    if data.get("clean_clone_verified") is not True:
        blockers.append("Clean-clone reproduction of the selected candidate is pending.")
    return {"candidate_sha": data.get("candidate_sha"), "source": source,
            "numeric_gates": numeric, "interruption_coverage": [list(x) for x in sorted(coverage)],
            "noise": noise, "network": network, "visual": visual, "tokens": token,
            "blockers": list(dict.fromkeys(blockers)),
            "status": "evidence_complete_for_review" if not blockers else "pending_or_failed",
            "note": "Offline evidence review only; physical measurements, permissions and judge pass/fail require external verification."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    args = p.parse_args()
    r = assess(json.loads(args.evidence.read_text(encoding="utf-8-sig")))
    print(json.dumps(r, indent=2, ensure_ascii=False))
    return 0 if not r["blockers"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
