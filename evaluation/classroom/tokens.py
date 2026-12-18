"""Audit a paired 30-turn ablation using existing Core export/scorer contracts."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re


def is_sha(v,n=64):
    return isinstance(v,str) and re.fullmatch(rf"[0-9a-f]{{{n}}}",v) is not None


def nonempty(v):
    return isinstance(v,str) and bool(v.strip())


def validate_plan(workload, arm, evidence, candidate):
    """Check explicit mapped workload sessions and runtime order.

    Evidence is private: snapshots and the mapping are operator attestations,
    not proof of capture completeness. Incomplete mappings are retained.
    """
    if not isinstance(evidence,dict) or evidence.get("candidate_sha")!=candidate:
        raise ValueError("candidate mismatch")
    if arm.get("arm")!=evidence.get("arm") or arm.get("source")!=evidence.get("source"):
        raise ValueError("arm/source mismatch")
    common=evidence.get("common_settings_sha256")
    if not is_sha(common) or arm.get("settings_hash")!=common or not nonempty(evidence.get("cache_policy")):
        raise ValueError("missing common settings hash or cache policy")
    if not is_sha(evidence.get("input_manifest_sha256")) or not nonempty(evidence.get("run_id")):
        raise ValueError("missing input manifest or run identity")
    if type(evidence.get("capture_complete_reviewed")) is not bool or type(evidence.get("quality_reviewed_independently")) is not bool:
        raise ValueError("missing capture/quality attestation")
    mapping=evidence.get("mapping");snapshots=evidence.get("snapshots")
    if not isinstance(mapping,list) or not isinstance(snapshots,list):
        raise ValueError("mapping and snapshots required")
    qid={q["id"]:q for q in workload}; positions={q["id"]:i for i,q in enumerate(workload)}
    runtime_by_logical=defaultdict(set); logical_by_runtime=defaultdict(set)
    orders=defaultdict(list)
    seen=set()
    for e in mapping:
        if not isinstance(e,dict) or not isinstance(e.get("workload_id"),str) or e["workload_id"] not in qid or e["workload_id"] in seen:
            raise ValueError("invalid workload mapping")
        seen.add(e["workload_id"])
        if not nonempty(e.get("session_id")) or type(e.get("turn_id")) is not int or e["turn_id"]<0:
            raise ValueError("invalid runtime identity")
        logical=qid[e["workload_id"]]["session"];runtime=e["session_id"]
        runtime_by_logical[logical].add(runtime);logical_by_runtime[runtime].add(logical)
        orders[runtime].append((positions[e["workload_id"]],e["turn_id"]))
    if any(len(s)!=1 for s in runtime_by_logical.values()) or any(len(s)!=1 for s in logical_by_runtime.values()):
        raise ValueError("workload sessions merged or split")
    for entries in orders.values():
        ordered=[t for _,t in sorted(entries)]
        if any(b<=a for a,b in zip(ordered,ordered[1:])):
            raise ValueError("runtime turn order differs from frozen workload")
    # Reject unrelated snapshots and rows, not just unrelated attempts.
    mapped={(e["session_id"],e["turn_id"]) for e in mapping}
    seen_snap=set()
    for snapshot in snapshots:
        if not isinstance(snapshot,dict) or snapshot.get("session") not in logical_by_runtime or snapshot["session"] in seen_snap:
            raise ValueError("foreign or duplicate snapshot")
        seen_snap.add(snapshot["session"])
        if type(snapshot.get("revision")) is not int or snapshot["revision"]<0:
            raise ValueError("missing final snapshot revision")
        rows=snapshot.get("token_ledger")
        if not isinstance(rows,list):
            raise ValueError("missing ledger")
        for row in rows:
            key=(row.get("session_id"),row.get("turn_id"))
            if key not in mapped:
                raise ValueError("unmapped Core ledger row")
    return set(logical_by_runtime)


def summarize_import(arm, diag, ledger):
    # Keep only aggregate diagnostics; never include attempt or session IDs.
    by_status=Counter(r["status"] for r in ledger)
    partial=diag["partial_attempts"]
    return {"source":arm["source"],"same_model":diag["same_model"],
            "complete_attempt_log":diag["complete_attempt_log"],
            "incomplete_workload_ids":diag["incomplete_workload_ids"],
            "model_changed_workload_ids":diag["model_changed_workload_ids"],
            "partial_attempt_count":sum(map(len,partial.values())),
            "observed_attempt_statuses":dict(by_status),
            "observed_retry_calls":sum(r["retry"] for r in ledger),
            "provider_model_breakdown_observed_only":diag["provider_model_breakdown_observed_only"]}


def evaluate(workload, workload_hash, baseline, optimized, baseline_evidence, optimized_evidence,
             *, importer=None, scorer=None):
    if importer is None or scorer is None:
        from evaluation import attempt_import, token_eval
        importer=importer or attempt_import;scorer=scorer or token_eval
    candidate=baseline_evidence.get("candidate_sha")
    if not is_sha(candidate,40) or optimized_evidence.get("candidate_sha")!=candidate:
        raise ValueError("same exact candidate SHA required")
    if baseline.get("arm")!="baseline" or optimized.get("arm")!="optimized":
        raise ValueError("baseline and optimized required")
    b_sessions=validate_plan(workload,baseline,baseline_evidence,candidate)
    o_sessions=validate_plan(workload,optimized,optimized_evidence,candidate)
    if b_sessions & o_sessions or baseline_evidence["run_id"]==optimized_evidence["run_id"]:
        raise ValueError("experimental arms reuse runtime sessions/run ID")
    arms=[];diags=[];private=[]
    for run,ev in ((baseline,baseline_evidence),(optimized,optimized_evidence)):
        flat=importer.core_snapshot_ledger(run,ev["mapping"],ev["snapshots"])
        joined,diag=importer.join_attempts(workload,workload_hash,run,ev["mapping"],flat)
        arms.append(joined);diags.append(diag)
        private.append(summarize_import(run,diag,flat))
    blockers=[]
    for k in scorer.MATCH_FIELDS:
        if baseline.get(k)!=optimized.get(k):blockers.append("unmatched_"+k)
    for k in ("common_settings_sha256","cache_policy","input_manifest_sha256"):
        if baseline_evidence.get(k)!=optimized_evidence.get(k):blockers.append("unmatched_"+k)
    if not all(x["same_model"] for x in diags):blockers.append("model_changing_fallback")
    if not all(x["complete_attempt_log"] for x in diags):blockers.append("incomplete_attempt_log")
    if not all(e["capture_complete_reviewed"] for e in (baseline_evidence,optimized_evidence)):
        blockers.append("capture_completeness_not_reviewed")
    comparison=None
    if not blockers:
        comparison=scorer.compare(workload,workload_hash,*arms)
        if comparison["token_saving_percent"] is None:blockers.append("unknown_or_zero_provider_total")
        if not comparison["quality_fully_reviewed"] or not all(e["quality_reviewed_independently"] for e in (baseline_evidence,optimized_evidence)):
            blockers.append("quality_not_independently_reviewed")
        elif comparison["quality_non_regression"] is not True:blockers.append("quality_or_completion_regression")
        # Even if both arms fail the same turns, they are not a successful full workload.
        if any(a["statuses"].get("ok",0)!=len(workload) for a in (comparison["baseline"],comparison["optimized"])):
            blockers.append("incomplete_workload_completion")
    eligible=not blockers and comparison is not None
    live=baseline.get("source")=="live" and optimized.get("source")=="live"
    result={"candidate_sha":candidate,"workload_sha256":workload_hash,"source":baseline.get("source"),
            "arms":{"baseline":private[0],"optimized":private[1]},
            "comparison":comparison,"comparison_blockers":blockers,
            "verified_live_saving_percent":comparison["token_saving_percent"] if eligible and live else None,
            "team_savings_goal":("pass" if comparison["token_saving_percent"]>=50 else "fail") if eligible and live else "unverified",
            "note":"Existing scorer uses provider total directly; cached/reasoning counts are not added. Synthetic comparisons are diagnostics. Extra TTS/STT requests and costs require separate accounting."}
    return result


def main():
    from evaluation.token_eval import read_workload
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("workload","baseline","optimized","baseline-evidence","optimized-evidence","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))
    workload,h=read_workload(a.workload)
    r=evaluate(workload,h,read(a.baseline),read(a.optimized),read(a.baseline_evidence),read(a.optimized_evidence))
    with a.output.open("x",encoding="utf-8") as f:json.dump(r,f,indent=2,allow_nan=False);f.write("\n")
    return 0 if r["verified_live_saving_percent"] is not None else 2


if __name__=="__main__":raise SystemExit(main())
