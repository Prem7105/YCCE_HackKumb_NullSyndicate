"""Join Core's finalized provider-attempt ledger to a frozen workload arm.

No caller, provider, or live credentials are needed. A mapping is an operator
assertion, not proof that the Core ledger has been fully exported.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path

from evaluation.token_eval import USAGE_KEYS, aggregate, count, read_workload


def identity(row):
    session, turn = row.get("session_id"), row.get("turn_id")
    if not isinstance(session, str) or not session.strip() or type(turn) is not int or turn < 0:
        raise ValueError("Every mapped runtime turn needs a session_id and nonnegative integer turn_id")
    return session, turn


def join_attempts(workload, sha, run, mapping, ledger):
    """Return score-ready run and separate mixed-model/partial-log diagnostics."""
    if not isinstance(mapping, list) or not isinstance(ledger, list):
        raise ValueError("Mapping and ledger must be JSON arrays")
    result = deepcopy(run)
    rows = {row["id"]: row for row in result["turns"]}
    if len(rows) != len(result["turns"]) or set(rows) != {q["id"] for q in workload}:
        raise ValueError("Run must contain exactly the frozen workload IDs")
    if any(row.get("attempts") is not None for row in rows.values()):
        raise ValueError("Import into an arm with attempts=null; never overwrite a populated log")
    by_runtime, mapped_ids = {}, set()
    for entry in mapping:
        key, wid = identity(entry), entry.get("workload_id")
        if key in by_runtime or wid in mapped_ids or wid not in rows:
            raise ValueError("Mapping must be one-to-one with known workload IDs")
        if type(entry.get("complete")) is not bool:
            raise ValueError("Mapping requires explicit complete=true/false")
        if entry["complete"] and rows[wid]["status"] == "pending":
            raise ValueError("Pending turn cannot claim a finalized ledger")
        by_runtime[key] = entry
        mapped_ids.add(wid)

    grouped = defaultdict(list)
    by_model = defaultdict(lambda: {"attempts": 0, "statuses": Counter(),
                                    "retry_calls": 0, "usage": {
                                        k: {"known_sum": 0, "unknown_observations": 0}
                                        for k in USAGE_KEYS}})
    seen = set()
    mixed_ids = set()
    for record in ledger:
        key = identity(record)
        if key not in by_runtime:
            raise ValueError(f"Unmapped provider attempt for {key!r}; isolate the workload ledger")
        aid = record.get("attempt_id")
        if not isinstance(aid, str) or not aid.strip() or aid in seen:
            raise ValueError("Missing or duplicate attempt ID")
        seen.add(aid)
        provider, model = record.get("provider"), record.get("model")
        if any(not isinstance(v, str) or not v.strip() for v in (provider, model)):
            raise ValueError("Attempt requires provider and model")
        if record.get("status") not in ("ok", "error", "timeout", "cancelled"):
            raise ValueError("Invalid attempt status")
        if type(record.get("retry")) is not bool:
            raise ValueError("Invalid attempt retry flag")
        usage = record.get("usage")
        if usage is not None and not isinstance(usage, dict):
            raise ValueError("Invalid attempt usage")
        usage = {k: count((usage or {}).get(k), k) for k in USAGE_KEYS}
        inp, total = usage["input_tokens"], usage["total_tokens"]
        if inp is not None and any(usage[k] is not None and usage[k] > inp
                                   for k in ("cached_tokens", "repeated_context_tokens")):
            raise ValueError("Input subcategory exceeds input tokens")
        if total is not None and any(usage[k] is not None and usage[k] > total
                                     for k in ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens")):
            raise ValueError("Usage subcategory exceeds provider total")
        normalized = {**record, "usage": usage}
        wid = by_runtime[key]["workload_id"]
        grouped[wid].append(normalized)
        if (provider, model) != (run.get("provider"), run.get("model")):
            mixed_ids.add(wid)
        diag = by_model[provider, model]
        diag["attempts"] += 1
        diag["statuses"][record["status"]] += 1
        diag["retry_calls"] += int(record["retry"])
        for k, value in usage.items():
            if value is None:
                diag["usage"][k]["unknown_observations"] += 1
            else:
                diag["usage"][k]["known_sum"] += value

    incomplete = set(rows) - mapped_ids
    partial = {}
    for entry in mapping:
        wid = entry["workload_id"]
        if entry["complete"]:
            rows[wid]["attempts"] = grouped[wid]
        else:
            incomplete.add(wid)
            partial[wid] = grouped[wid]
    # Validate the unchanged scorer contract. For model changes only, hide
    # those rows during validation, never during the exported diagnostic.
    validation = deepcopy(result)
    for row in validation["turns"]:
        if row["id"] in mixed_ids:
            row["attempts"] = None
    aggregate(validation, workload, sha)
    diagnostics = {
        "same_model": not mixed_ids,
        "complete_attempt_log": not incomplete,
        "same_model_comparison_ready": not mixed_ids and not incomplete,
        "incomplete_workload_ids": sorted(incomplete),
        "model_changed_workload_ids": sorted(mixed_ids),
        "partial_attempts": partial,
        "provider_model_breakdown_observed_only": [
            {"provider": p, "model": m, **d} for (p, m), d in sorted(by_model.items())
        ],
        "note": "Mixed-model runs are separate diagnostics, not same-model savings comparisons. "
                "Partial records are retained but cannot prove zero calls or complete totals. "
                "Completeness is an operator assertion; confirm ledger closure before marking complete.",
    }
    return result, diagnostics


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("workload", "run", "mapping", "ledger", "output", "report"):
        p.add_argument("--" + flag, required=True, type=Path)
    args = p.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))
    if args.output.resolve() == args.report.resolve() or any(
        dest.exists() for dest in (args.output, args.report)
    ):
        p.error("Output and report must be distinct new files")
    w, sha = read_workload(args.workload)
    run, diag = join_attempts(w, sha, read(args.run), read(args.mapping), read(args.ledger))
    for path, value in ((args.output, run), (args.report, diag)):
        with path.open("x", encoding="utf-8") as f:
            json.dump(value, f, indent=2, ensure_ascii=False)
            f.write("\n")
    print(json.dumps({k: v for k, v in diag.items() if k not in
                      ("partial_attempts", "provider_model_breakdown_observed_only")}, indent=2))
    return 0 if diag["same_model_comparison_ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
