"""Contract v1 trial validation and source-separated summaries.

Computations do not authenticate physical evidence; a calibrated manifest
must be independently reviewed before declaring audible measurements valid.
"""
from collections import Counter, defaultdict
import math
import re

SHA = re.compile(r"^[0-9a-f]{40}$")
SOURCES = {"synthetic", "replay", "physical"}
TRUTHS = {"target", "other", "silence", "overlap", "unknown"}
FRAME_FIELDS = ("candidate_frame", "accepted_frame", "first_silent_frame",
                "stale_rendered_samples", "rejected_packets")
TIME_FIELDS = ("physical_onset_ms", "accepted_vad_ms", "tutor_silence_ms",
               "estimated_cutoff_ms")
REQUIRED = {"v", "sha", "run_id", "trial_id", "condition", "lang", "truth",
            "accepted", "source", "detector", "sample_rate", "calibrated",
            "invalid_reason", "snr_db", *FRAME_FIELDS, *TIME_FIELDS[:3]}


def finite(value):
    if type(value) not in (float, int):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def nearest_rank(samples, p):
    """One-based nearest rank (never interpolated); empty sample -> null."""
    if not finite(p) or not 0 < p <= 100:
        raise ValueError("percentile must be in (0,100]")
    if any(not finite(v) for v in samples):
        raise ValueError("nonfinite sample")
    ordered = sorted(samples)
    return ordered[math.ceil(p * len(ordered) / 100) - 1] if ordered else None


def distribution(values):
    return {"n": len(values), "samples_ms": sorted(values),
            "p50_ms": nearest_rank(values, 50), "p95_ms": nearest_rank(values, 95),
            "worst_ms": max(values, default=None)}


def validate(row):
    if not isinstance(row, dict):
        return ["not_object"]
    errors = ["missing:" + key for key in sorted(REQUIRED - row.keys())]
    if type(row.get("v")) is not int or row["v"] != 1:
        errors.append("unsupported_version")
    if not isinstance(row.get("sha"), str) or not SHA.fullmatch(row["sha"]):
        errors.append("bad_sha")
    for key in ("run_id", "trial_id", "condition", "lang", "detector"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            errors.append("bad:" + key)
    for key, allowed in (("truth", TRUTHS), ("source", SOURCES)):
        if not isinstance(row.get(key), str) or row[key] not in allowed:
            errors.append("bad:" + key)
    if row.get("accepted") is not None and type(row["accepted"]) is not bool:
        errors.append("bad:accepted")
    if type(row.get("calibrated")) is not bool:
        errors.append("bad:calibrated")
    if row.get("invalid_reason") is not None and (
        not isinstance(row["invalid_reason"], str) or not row["invalid_reason"].strip()
    ):
        errors.append("bad:invalid_reason")
    if type(row.get("sample_rate")) is not int or row["sample_rate"] <= 0:
        errors.append("bad:sample_rate")
    for key in FRAME_FIELDS:
        if row.get(key) is not None and (
            type(row[key]) is not int or row[key] < 0
        ):
            errors.append("bad:" + key)
    for key in (*TIME_FIELDS, "snr_db"):
        if row.get(key) is not None and not finite(row[key]):
            errors.append("bad:" + key)
    if row.get("tutor_playback_active") is not None and type(row["tutor_playback_active"]) is not bool:
        errors.append("bad:tutor_playback_active")
    if row.get("calibrated") is True and row.get("source") != "physical":
        errors.append("nonphysical_calibration")
    candidate, accepted, silent = (row.get(k) for k in FRAME_FIELDS[:3])
    if type(candidate) is int and type(accepted) is int and accepted < candidate:
        errors.append("onset_out_of_order")
    if accepted is not None and row.get("accepted") is not True:
        errors.append("accepted_frame_without_acceptance")
    if silent is not None and accepted is None:
        errors.append("silence_without_accepted_frame")
    onset, vad, end = (row.get(k) for k in TIME_FIELDS[:3])
    if finite(onset) and finite(vad) and vad < onset:
        errors.append("physical_onset_out_of_order")
    if finite(vad) and finite(end) and end < vad:
        errors.append("acoustic_silence_before_vad")
    if row.get("estimated_cutoff_ms") is not None and (
        not isinstance(row.get("estimate_method"), str)
        or not row["estimate_method"].strip()
    ):
        errors.append("unsupported_estimate")
    for key in ("session", "clock_id", "silence_clock_id"):
        if key in row and (not isinstance(row[key], str) or not row[key].strip()):
            errors.append("bad:" + key)
    return errors


def identity(row):
    if not isinstance(row, dict):
        return None
    fields = tuple(row.get(k) for k in ("sha", "run_id", "trial_id"))
    return fields if all(isinstance(v, str) and v for v in fields) else None


def acoustic(row, calibration):
    """Only accept explicit corroboration from a reviewed private manifest.

    The caller supplies manifest rows keyed by exact trial identity, not a
    global boolean. Missing calibration never turns into a zero measurement.
    """
    if row["source"] != "physical" or row["calibrated"] is not True:
        return None, "not_calibrated_physical"
    evidence = calibration.get(identity(row))
    if not isinstance(evidence, dict):
        return None, "missing_private_manifest"
    if not all(evidence.get(k) is True for k in
               ("reviewed", "clocks_aligned", "tutor_signal_identified",
                "capture_consent", "post_cut_checked")):
        return None, "unverified_calibration"
    if not isinstance(evidence.get("capture_ref"), str) or not evidence["capture_ref"].strip():
        return None, "missing_capture_reference"
    if not finite(evidence.get("uncertainty_ms")) or evidence["uncertainty_ms"] < 0:
        return None, "missing_uncertainty"
    if not finite(evidence.get("silence_duration_ms")) or evidence["silence_duration_ms"] < 50:
        return None, "insufficient_silence"
    if type(evidence.get("late_bleed")) is not bool:
        return None, "unknown_bleed"
    if row.get("accepted") is not True or row.get("tutor_playback_active") is not True:
        return None, "no_confirmed_interruption"
    vad, end = row["accepted_vad_ms"], row["tutor_silence_ms"]
    if not finite(vad) or not finite(end):
        return None, "missing_acoustic_timestamps"
    onset = row["physical_onset_ms"]
    return {"accepted_to_silence_ms": end-vad,
            "physical_to_silence_ms": end-onset if finite(onset) else None,
            "uncertainty_ms": evidence["uncertainty_ms"],
            "late_bleed": evidence["late_bleed"]}, None


def score_trials(rows, *, calibration=None):
    if not isinstance(rows, list):
        raise ValueError("expected a JSON array of trials")
    calibration = calibration or {}
    ids = Counter(i for row in rows if (i := identity(row)) is not None)
    candidates = {i[0] for i in ids}
    mixed = len(candidates) > 1
    groups = defaultdict(list)
    exclusions = Counter()
    sessions = defaultdict(set)
    for row in rows:
        i = identity(row)
        if i and isinstance(row.get("session"), str):
            sessions[(i[0], i[1])].add(row["session"])
    scored = []
    for row in rows:
        i = identity(row)
        errors = validate(row)
        if i and ids[i] > 1:
            errors.append("duplicate_trial_id")
        if i and len(sessions[(i[0], i[1])]) > 1:
            errors.append("inconsistent_run_session")
        if mixed:
            errors.append("mixed_candidates")
        if isinstance(row, dict) and row.get("invalid_reason") is not None:
            errors.append("declared_invalid")
        if errors:
            exclusions.update(errors)
            scored.append({"id": i, "valid": False, "reasons": errors})
            continue
        a, c, s = (row[k] for k in ("accepted_frame", "candidate_frame", "first_silent_frame"))
        rate = row["sample_rate"]
        detection = (a-c)*1000/rate if a is not None and c is not None else None
        cut = None
        diagnostics = []
        if a is not None and s is not None:
            if s < a:
                diagnostics.append("negative_software_offset")
            elif row.get("tutor_playback_active") is not True:
                diagnostics.append("playback_activity_unconfirmed")
            elif not row.get("clock_id") or row.get("clock_id") != row.get("silence_clock_id"):
                diagnostics.append("same_clock_unconfirmed")
            else:
                cut = (s-a)*1000/rate
        actual, reason = acoustic(row, calibration)
        result = {"id": i, "valid": True, "source": row["source"], "condition": row["condition"],
                  "lang": row["lang"], "detector": row["detector"], "truth": row["truth"],
                  "accepted": row["accepted"], "detection_ms": detection,
                  "software_cut_ms": cut, "estimated_cutoff_ms": row.get("estimated_cutoff_ms"),
                  "stale_rendered_samples": row["stale_rendered_samples"],
                  "rejected_packets": row["rejected_packets"], "acoustic": actual,
                  "acoustic_unverified_reason": reason, "diagnostics": diagnostics}
        scored.append(result)
        groups[(row["source"], row["condition"], row["lang"], row["detector"])].append(result)
    valid = [r for r in scored if r["valid"]]

    def summarize(part):
        counts = Counter((r["truth"], r["accepted"]) for r in part)
        metrics = {"attempts": len(part), "target_attempts": sum(n for (t,_),n in counts.items() if t=="target"),
                   "other_attempts": sum(n for (t,_),n in counts.items() if t=="other"),
                   "false_accepts": counts["other", True], "false_rejects": counts["target", False],
                   "abstentions": sum(n for (_,a),n in counts.items() if a is None),
                   "confusion": [{"truth": t, "accepted": a, "count": n} for (t,a),n in counts.items()]}
        metrics["false_accept_rate"] = metrics["false_accepts"]/metrics["other_attempts"] if metrics["other_attempts"] else None
        metrics["false_reject_rate"] = metrics["false_rejects"]/metrics["target_attempts"] if metrics["target_attempts"] else None
        for key in ("detection_ms", "software_cut_ms", "estimated_cutoff_ms"):
            metrics[key] = distribution([r[key] for r in part if r[key] is not None])
        metrics["stale_observations"] = sum(r["stale_rendered_samples"] is not None for r in part)
        metrics["stale_trials"] = sum((r["stale_rendered_samples"] or 0)>0 for r in part)
        actual = [r["acoustic"] for r in part if r["acoustic"] is not None]
        metrics["acoustic_cutoff"] = distribution([x["accepted_to_silence_ms"] for x in actual])
        metrics["physical_onset_cutoff"] = distribution([x["physical_to_silence_ms"] for x in actual if x["physical_to_silence_ms"] is not None])
        metrics["acoustic_bleed_trials"] = sum(x["late_bleed"] for x in actual)
        # A partial collection may demonstrate failure, but never certify a gate.
        metrics["cutoff_gate"] = "fail" if any(x["accepted_to_silence_ms"] >= 300 or x["late_bleed"] for x in actual) or metrics["stale_trials"] else "unverified"
        return metrics

    return {"version": 1, "candidate_sha": next(iter(candidates)) if len(candidates)==1 else None,
            "input_count": len(rows), "valid_count": len(valid), "excluded_count": len(rows)-len(valid),
            "exclusion_reasons": dict(exclusions), "mixed_candidates": mixed,
            "by_source": {source: summarize([r for r in valid if r["source"]==source]) for source in sorted({r["source"] for r in valid})},
            "groups": [{"source": k[0], "condition": k[1], "language": k[2], "detector": k[3], **summarize(v)} for k,v in sorted(groups.items())],
            "trials": scored}
