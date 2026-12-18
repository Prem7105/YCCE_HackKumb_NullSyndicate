"""Offline, same-model token ablation scorer for Aaroh's separate 30-turn workload."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

CATEGORIES = {"local": 10, "conceptual": 10, "viva": 5, "notes": 5}
MATCH_FIELDS = ("model", "provider", "hardware_id", "settings_hash", "rubric_id", "source")
USAGE_KEYS = ("total_tokens", "input_tokens", "output_tokens", "cached_tokens",
              "reasoning_tokens", "repeated_context_tokens")


def count(value, label):
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a nonnegative integer or null")
    return value


def read_workload(path):
    blob = Path(path).read_bytes()
    data = json.loads(blob)
    ids = [r["id"] for r in data]
    if (len(data) != 30 or len(set(ids)) != 30
            or Counter(r["category"] for r in data) != CATEGORIES
            or len({r["session"] for r in data}) != 3):
        raise ValueError("Expected 30 unique turns, three sessions and 10/10/5/5 category split")
    if any(not isinstance(r["prompt"], str) or not r["prompt"].strip() for r in data):
        raise ValueError("Every workload turn requires a prompt")
    return data, hashlib.sha256(blob).hexdigest()


def template(workload, sha, arm):
    return {"arm": arm, "workload_sha256": sha,
            **{key: None for key in MATCH_FIELDS}, "actual_billing": None,
            "estimated_list_cost": None,
            "turns": [{"id": q["id"], "status": "pending", "route": None,
                       "quality": "unreviewed", "attempts": None,
                       "elapsed_ms": None} for q in workload]}


def aggregate(run, workload, sha):
    if run.get("workload_sha256") != sha:
        raise ValueError("Workload SHA mismatch")
    rows = run["turns"]
    if len(rows) != 30 or {r["id"] for r in rows} != {r["id"] for r in workload}:
        raise ValueError("Missing, duplicate or unexpected workload turn IDs")
    for key in MATCH_FIELDS:
        if not isinstance(run.get(key), str) or not run[key].strip():
            raise ValueError(f"Missing run metadata {key}")
    if run["source"] not in ("synthetic", "live"):
        raise ValueError("Source must be synthetic or live")
    usage = {k: 0 for k in USAGE_KEYS}
    unknown = {k: 0 for k in USAGE_KEYS}
    ids = set()
    statuses, quality, routes = Counter(), Counter(), Counter()
    bypass = zero_call_turns = unknown_bypass = calls = cancelled = retries = 0
    for row in rows:
        status = row["status"]
        grade = row["quality"]
        if status not in ("ok", "pending", "timeout", "error"):
            raise ValueError("Unexpected turn status")
        if grade not in ("correct", "partial", "incorrect", "unreviewed"):
            raise ValueError("Unexpected quality grade")
        if status != "ok" and grade == "correct":
            raise ValueError("Incomplete turn cannot be graded correct")
        statuses[status] += 1
        quality[grade] += 1
        routes[row.get("route") or "unknown"] += 1
        elapsed = row.get("elapsed_ms")
        if elapsed is not None and (type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0):
            raise ValueError("Invalid elapsed_ms")
        attempts = row.get("attempts")
        if attempts is None:
            unknown_bypass += 1
            for key in USAGE_KEYS:
                unknown[key] += 1
            continue
        if not isinstance(attempts, list):
            raise ValueError("attempts must be a complete list or null")
        if status == "pending":
            raise ValueError("Pending turn cannot claim a complete request log")
        if not attempts:
            zero_call_turns += 1
            if status == "ok":
                bypass += 1
        calls += len(attempts)
        for attempt in attempts:
            aid = attempt.get("attempt_id")
            if not isinstance(aid, str) or not aid or aid in ids:
                raise ValueError("Attempt IDs must be unique within a run")
            ids.add(aid)
            if attempt.get("status") not in ("ok", "error", "timeout", "cancelled"):
                raise ValueError("Invalid attempt status")
            if attempt.get("model") != run["model"] or attempt.get("provider") != run["provider"]:
                raise ValueError("Provider/model changed mid-run; compare separately")
            cancelled += int(attempt["status"] == "cancelled")
            if type(attempt.get("retry")) is not bool:
                raise ValueError("retry must be explicitly true or false")
            retries += int(attempt["retry"])
            u = attempt.get("usage")
            if u is None:
                u = {}
            if not isinstance(u, dict):
                raise ValueError("Invalid usage record")
            for key in USAGE_KEYS:
                val = count(u.get(key), key)
                if val is None:
                    unknown[key] += 1
                else:
                    usage[key] += val
            input_count = u.get("input_tokens")
            total_count = u.get("total_tokens")
            for key in ("cached_tokens", "repeated_context_tokens"):
                if input_count is not None and u.get(key) is not None and u[key] > input_count:
                    raise ValueError(f"{key} exceeds input_tokens")
            if total_count is not None and any(u.get(k) is not None and u[k] > total_count for k in ("input_tokens","output_tokens","reasoning_tokens","cached_tokens")):
                raise ValueError("Usage subcategory exceeds provider total")
    return {"turns": len(rows), "statuses": dict(statuses), "quality": dict(quality),
            "routes": dict(routes), "calls_logged": calls, "cancelled_calls": cancelled,
            "retry_calls": retries, "confirmed_completed_bypasses": bypass,
            "zero_call_turns": zero_call_turns, "unknown_call_logs": unknown_bypass,
            "bypass_percent": 100 * zero_call_turns / 30 if unknown_bypass == 0 else None,
            "completed_bypass_percent": 100 * bypass / 30 if unknown_bypass == 0 else None,
            "usage": {k: {"known_sum": usage[k], "unknown_observations": unknown[k],
                           "complete_total": usage[k] if unknown[k] == 0 else None} for k in USAGE_KEYS},
            "actual_billing": cost(run.get("actual_billing")),
            "estimated_list_cost": cost(run.get("estimated_list_cost"))}


def cost(x):
    if x is None:
        return None
    if not isinstance(x, dict) or not isinstance(x.get("currency"), str) or not x["currency"]:
        raise ValueError("Cost requires currency and amount")
    amount = x.get("amount")
    if type(amount) not in (int, float) or not math.isfinite(amount) or amount < 0:
        raise ValueError("Invalid cost amount")
    return {"currency": x["currency"], "amount": amount}


def reduction(b, o):
    return None if b is None or o is None or b == 0 else 100 * (b-o) / b


def compare(workload, sha, baseline, optimized):
    if baseline.get("arm") != "baseline" or optimized.get("arm") != "optimized":
        raise ValueError("Expected baseline then optimized arm")
    if any(baseline.get(k) != optimized.get(k) for k in MATCH_FIELDS):
        raise ValueError("Run metadata differ; compare identical provider/model/hardware/settings/rubric/source")
    b, o = aggregate(baseline, workload, sha), aggregate(optimized, workload, sha)
    def usage_reduction(key):
        return reduction(b["usage"][key]["complete_total"], o["usage"][key]["complete_total"])
    def cost_reduction(key):
        x, y = b[key], o[key]
        return reduction(x["amount"], y["amount"]) if x and y and x["currency"] == y["currency"] else None
    # The two arms must be reviewed independently; savings alone is insufficient.
    fully_reviewed = not any(x["quality"].get("unreviewed",0) or x["statuses"].get("pending",0)
                            for x in (b,o))
    correct_delta = o["quality"].get("correct",0) - b["quality"].get("correct",0)
    # Report every per-turn grade regression, not just aggregate correct count.
    rank = {"incorrect":0,"partial":1,"correct":2}
    bgrades = {r["id"]:r["quality"] for r in baseline["turns"]}
    regressions = [r["id"] for r in optimized["turns"] if r["quality"] in rank
                   and bgrades[r["id"]] in rank and rank[r["quality"]] < rank[bgrades[r["id"]]]]
    bstatus = {r["id"]:r["status"] for r in baseline["turns"]}
    completion_regressions = [r["id"] for r in optimized["turns"]
                              if bstatus[r["id"]] == "ok" and r["status"] != "ok"]
    return {"source": baseline["source"], "workload_sha256": sha,
            "baseline": b, "optimized": o, "token_saving_percent": usage_reduction("total_tokens"),
            "input_token_reduction_percent": usage_reduction("input_tokens"),
            "repeated_context_reduction_percent": usage_reduction("repeated_context_tokens"),
            "actual_billing_reduction_percent": cost_reduction("actual_billing"),
            "estimated_list_cost_reduction_percent": cost_reduction("estimated_list_cost"),
            "optimized_bypass_percent": o["bypass_percent"],
            "correct_turn_delta": correct_delta, "quality_fully_reviewed": fully_reviewed,
            "quality_regression_ids": regressions, "completion_regression_ids": completion_regressions,
            "quality_non_regression": (not regressions and not completion_regressions) if fully_reviewed else None,
            "note": "Offline scorer; provider total used directly, cached/reasoning not added. Missing totals are unknown."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    t = sub.add_parser("template")
    t.add_argument("--workload", type=Path, required=True)
    t.add_argument("--arm", choices=("baseline","optimized"), required=True)
    c = sub.add_parser("compare")
    c.add_argument("--workload", required=True, type=Path)
    c.add_argument("--baseline", required=True, type=Path)
    c.add_argument("--optimized", required=True, type=Path)
    args = p.parse_args()
    w, sha = read_workload(args.workload)
    if args.command == "template":
        result = template(w, sha, args.arm)
    else:
        result = compare(w, sha, json.loads(args.baseline.read_text(encoding="utf-8-sig")),
                         json.loads(args.optimized.read_text(encoding="utf-8-sig")))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
