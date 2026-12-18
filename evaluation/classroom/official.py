"""Strict provenance wrapper around unchanged official bench scorer.

Private actual rows, calibration analyses and manifests are supplied externally.
The wrapper cannot authenticate physical recordings or provider logs.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import numpy as np
from .scorer import distribution, finite, nearest_rank

IDS={f"{i:02}" for i in range(1,21)}
COVERAGE={(lang,phase) for lang in ("hi","mr") for phase in ("early","middle","late")}
STATUSES=("ok","pending","timeout","error","interrupted")


def sha(v,n):
    return isinstance(v,str) and re.fullmatch(rf"[0-9a-f]{{{n}}}",v) is not None


def known_count(v):
    return type(v) is int and v>=0


def validate_manifest(m, suite, candidate):
    if not isinstance(m,dict) or m.get("candidate_sha")!=candidate or m.get("seed")!=42 or m.get("snr_db")!=10 or m.get("sample_rate_hz")!=16000 or m.get("channels")!=1 or m.get("format")!="PCM16":
        raise ValueError("official manifest identity/config mismatch")
    rows=m.get("clips")
    if not isinstance(rows,list) or len(rows)!=20 or any(not isinstance(c,dict) for c in rows) or {c.get("id") for c in rows}!=IDS:
        raise ValueError("official manifest needs all 20 unique IDs")
    if not isinstance(m.get("noise"),dict) or not isinstance(m["noise"].get("consent_scope"),str) or not m["noise"]["consent_scope"].strip():
        raise ValueError("missing noise rights/consent")
    by_id={q["id"]:q for q in suite}
    for c in rows:
        if c.get("lang")!=by_id[c["id"]]["lang"] or c.get("split")!="evaluation" or not sha(c.get("mixed_sha256"),64) or not sha(c.get("clean_sha256"),64):
            raise ValueError("manifest clip invalid")
        if not all(isinstance(c.get(k),str) and c[k].strip() for k in ("speaker_id","consent_scope")):
            raise ValueError("missing participant consent/split")
        if c.get("condition_order") not in (["off","on"],["on","off"]):
            raise ValueError("missing paired condition order")
        if not finite(c.get("pre_quantization_snr_db")) or abs(c["pre_quantization_snr_db"]-10)>.001:
            raise ValueError("official SNR invalid")
        if c.get("mixed_clipped_samples")!=0 or not finite(c.get("duration_s")) or c["duration_s"]<=0:
            raise ValueError("clip clipping or duration invalid")
    return {c["id"]:c for c in rows}


def timing(e, attempt, mode, candidate):
    if not isinstance(e,dict):return None,"missing_acoustic_analysis"
    for label in ("attempt_id","session","turn"):
        if e.get(label)!=attempt.get(label):return None,"acoustic_identity_mismatch"
    if e.get("candidate_sha")!=candidate or e.get("mode")!=mode:
        return None,"acoustic_identity_mismatch"
    if e.get("source")!="physical" or e.get("verified") is not True or e.get("measurement_source") not in ("loopback","validated_output_timestamp"):
        return None,"unverified_physical_capture"
    if not sha(e.get("capture_sha256"),64) or not sha(e.get("spec_sha256"),64):
        return None,"missing_capture_provenance"
    if not finite(e.get("measured_ms")) or e["measured_ms"]<0 or not finite(e.get("uncertainty_ms")) or e["uncertainty_ms"]<0:
        return None,"invalid_acoustic_timing"
    if mode=="cutoff" and (not finite(e.get("silence_duration_ms")) or e["silence_duration_ms"]<50 or type(e.get("late_bleed")) is not bool):
        return None,"missing_silence_or_bleed"
    onset=e.get("physical_onset_to_silence_ms")
    if onset is not None and (not finite(onset) or onset<e["measured_ms"]):
        return None,"invalid_physical_onset"
    return e,None


def ack_valid(a,arm):
    req=a.get("requested_terms");confirmed=a.get("confirmed_terms")
    if not isinstance(req,list) or not isinstance(confirmed,list) or any(not isinstance(x,str) or not x.strip() for x in req+confirmed):
        return False
    if len(req)>50 or len(set(req))!=len(req) or set(req)!=set(confirmed) or len(req)!=len(confirmed):
        return False
    if (arm=="off" and req) or (arm=="on" and not req):
        return False
    return (a.get("ack_session")==a.get("session") and type(a.get("revision")) is int and a["revision"]>=0
            and type(a.get("ack_revision")) is int and a["ack_revision"]==a["revision"]
            and a.get("ack_before_audio") is True)


def attempt_id(a):
    return isinstance(a,dict) and isinstance(a.get("attempt_id"),str) and bool(a["attempt_id"]) and isinstance(a.get("session"),str) and bool(a["session"]) and type(a.get("turn")) is int and a["turn"]>=0


def report(data, manifest, manifest_hash, bench):
    """bench is the repository's existing module (not rewritten)."""
    candidate=data.get("candidate_sha")
    if not sha(candidate,40) or not sha(manifest_hash,64) or data.get("manifest_sha256")!=manifest_hash:
        raise ValueError("candidate/manifest checksum mismatch")
    if data.get("source") not in ("synthetic","live","replay"):
        raise ValueError("explicit evidence source required")
    clips=validate_manifest(manifest,bench.suite,candidate)
    attempts=data.get("turns"); cuts=data.get("interruptions"); plan=data.get("interruption_plan")
    if not all(isinstance(x,list) for x in (attempts,cuts,plan)):
        raise ValueError("turns, interruptions and planned interruptions arrays required")
    ids=set(); turnkeys=set(); by_pair={}; exclusion=Counter(); turn_details=[];cut_details=[]
    def check_id(a):
        if not attempt_id(a) or a["attempt_id"] in ids or (a["session"],a["turn"]) in turnkeys:
            raise ValueError("duplicate or invalid attempt/turn identity")
        ids.add(a["attempt_id"]);turnkeys.add((a["session"],a["turn"]))
        if a.get("status") not in STATUSES:raise ValueError("invalid status")
    for a in attempts:
        check_id(a)
        k=(a.get("id"),a.get("arm"))
        if k[0] not in IDS or k[1] not in ("off","on") or k in by_pair:
            raise ValueError("unknown/duplicate paired arm; retries remain separately logged, not substituted")
        by_pair[k]=a
    declared={}
    for p in plan:
        if not isinstance(p,dict) or not isinstance(p.get("attempt_id"),str) or not p["attempt_id"] or p["attempt_id"] in declared or (p.get("language"),p.get("phase")) not in COVERAGE:
            raise ValueError("invalid interruption plan")
        if p.get("rapid_group") is not None and (not isinstance(p["rapid_group"],str) or not p["rapid_group"]):
            raise ValueError("invalid rapid group")
        declared[p["attempt_id"]]=p
    by_cut={}
    for a in cuts:
        check_id(a)
        p=declared.get(a["attempt_id"])
        if p is None or any(a.get(k)!=p.get(k) for k in ("language","phase","rapid_group")):
            raise ValueError("undeclared/mismatched interruption")
        by_cut[a["attempt_id"]]=a
    legacy=[]; all_ttfa=[]; ttfa_upper=[]; all_cut=[]; cut_upper=[]
    cut_fail=False;ttfa_fail=False;recall_complete=True;pair_valid_count=0
    stale_known=0;stale_unknown=0
    for cid in sorted(IDS):
        row=dict(id=cid,off=None,on=None,ttfa_ms=None,cut_ms=None,stale_frames=None,status="pending")
        pair=[by_pair.get((cid,arm)) for arm in ("off","on")]
        shared=all(a is not None for a in pair)
        same=shared and all(sha(a.get("settings_sha256"),64) for a in pair) and pair[0]["settings_sha256"]==pair[1]["settings_sha256"]
        # settings hash excludes the deliberate keyterm toggle, arm order and session ID.
        order=shared and [a["arm"] for a in sorted(pair,key=lambda a:a.get("sequence",0) if type(a.get("sequence")) is int else -1)]==clips[cid]["condition_order"] and all(type(a.get("sequence")) is int and a["sequence"]>=0 for a in pair) and pair[0]["sequence"]!=pair[1]["sequence"]
        if same and order and all(a.get("candidate_sha")==candidate and a.get("wav_sha256")==clips[cid]["mixed_sha256"] for a in pair):pair_valid_count+=1
        for arm,a in zip(("off","on"),pair):
            reasons=[];e=None
            if a is None:reasons.append("missing_attempt")
            else:
                if a.get("status")!="ok":reasons.append("status:"+a["status"])
                if a.get("candidate_sha")!=candidate or a.get("wav_sha256")!=clips[cid]["mixed_sha256"]:reasons.append("candidate_or_audio_hash_mismatch")
                if not same:reasons.append("unmatched_common_settings")
                if not order:reasons.append("condition_order_mismatch")
                if not ack_valid(a,arm):reasons.append("vocabulary_ack_unconfirmed")
            if not reasons and isinstance(a.get("raw_transcript"),str) and a["raw_transcript"].strip():row[arm]=a["raw_transcript"]
            else:
                recall_complete=False
                if not reasons:reasons.append("missing_or_empty_raw_transcript")
            if arm=="on" and a is not None:
                if a["status"] in ("timeout","error"):ttfa_fail=True;row["status"]=a["status"]
                if a["status"]=="ok" and not any(r in reasons for r in ("candidate_or_audio_hash_mismatch","unmatched_common_settings","condition_order_mismatch","vocabulary_ack_unconfirmed")):
                    e,error=timing(a.get("acoustic"),a,"ttfa",candidate)
                    if error:reasons.append(error)
                    if e and data["source"]=="live":
                        row["ttfa_ms"]=e["measured_ms"];row["status"]="ok"
                        all_ttfa.append(e["measured_ms"]);ttfa_upper.append(e["measured_ms"]+e["uncertainty_ms"])
                if known_count(a.get("stale_frames")) and a.get("candidate_sha")==candidate:
                    row["stale_frames"]=a["stale_frames"];stale_known+=1
                    if a["stale_frames"]>0:cut_fail=True
                else:stale_unknown+=1
            elif arm=="on":stale_unknown+=1
            exclusion.update(reasons)
            turn_details.append({"id":cid,"arm":arm,"status":a["status"] if a else "missing","reasons":reasons,
                                 "raw_covered":row[arm] is not None,"corrected_transcript_present":bool(a and isinstance(a.get("corrected_transcript"),str)),
                                 "acoustic_verified":bool(e and data["source"]=="live")})
        legacy.append(row)
    legacy_cuts=[];coverage=set();rapid=Counter()
    for aid,p in declared.items():
        a=by_cut.get(aid);reasons=[];e=None
        item={"attempt_id":aid,"language":p["language"],"phase":p["phase"],"cut_ms":None,"stale_frames":None,"status":"pending","source":None,"silence_duration_ms":None,"late_bleed":None}
        if a is None:reasons.append("missing_interruption");stale_unknown+=1
        else:
            if a["status"]!="ok":reasons.append("status:"+a["status"])
            if a.get("candidate_sha")!=candidate:reasons.append("candidate_mismatch")
            if a.get("accepted_vad_verified") is not True or a.get("tutor_playback_active") is not True:reasons.append("unverified_interruption")
            if a["status"] in ("timeout","error"):cut_fail=True;item["status"]=a["status"]
            if known_count(a.get("stale_frames")) and a.get("candidate_sha")==candidate:
                item["stale_frames"]=a["stale_frames"];stale_known+=1
                if a["stale_frames"]>0:cut_fail=True
            else:stale_unknown+=1
            if not reasons:
                e,error=timing(a.get("acoustic"),a,"cutoff",candidate)
                if error:reasons.append(error)
                if e and data["source"]=="live":
                    item.update(cut_ms=e["measured_ms"],status="ok",source=e["measurement_source"],silence_duration_ms=e["silence_duration_ms"],late_bleed=e["late_bleed"])
                    all_cut.append(e["measured_ms"]);cut_upper.append(e["measured_ms"]+e["uncertainty_ms"])
                    cut_fail|=e["measured_ms"]>=300 or e["late_bleed"]
                    if item["stale_frames"] is not None:
                        coverage.add((p["language"],p["phase"]))
                        if p.get("rapid_group"):rapid[p["rapid_group"]]+=1
        exclusion.update(reasons)
        cut_details.append({"attempt_id":aid,"reasons":reasons,"physical_onset_to_silence_ms":e.get("physical_onset_to_silence_ms") if e and data["source"]=="live" else None})
        legacy_cuts.append(item)
    numeric=bench.score(legacy,legacy_cuts,source=data["source"])
    # Preserve original linear percentiles; separately report nearest-rank.
    # For promotion require both and uncertainty upper bounds under limits.
    d=distribution(all_ttfa);u=distribution(ttfa_upper)
    linear_upper=[float(x) for x in np.percentile(ttfa_upper,[50,95],method="linear")] if ttfa_upper else [None,None]
    if len(all_ttfa)==20 and (d["p50_ms"]>=900 or d["p95_ms"]>=1500 or numeric["ttfa"]["gate"]=="fail"):ttfa_fail=True
    ttfa_gate="fail" if ttfa_fail else "pass" if len(all_ttfa)==20 and u["p50_ms"]<900 and u["p95_ms"]<1500 and linear_upper[0]<900 and linear_upper[1]<1500 and numeric["ttfa"]["gate"]=="pass" else "unverified"
    rapid_complete=any(n>=2 for n in rapid.values()) and data.get("rapid_double_interruption_reviewed") is True
    enough=bool(declared) and len(all_cut)==len(declared) and coverage==COVERAGE and rapid_complete and stale_unknown==0
    cut_gate="fail" if cut_fail else "pass" if enough and max(cut_upper,default=300)<300 and numeric["interruptions"]["gate"]=="pass" else "unverified"
    if data["source"]!="live":ttfa_gate=cut_gate="unverified"
    recall_gate="complete" if recall_complete and numeric["recall"]["delta_pp"] is not None and data["source"]=="live" else "unverified"
    return {"candidate_sha":candidate,"manifest_sha256":manifest_hash,"source":data["source"],"legacy_numeric":numeric,
            "ttfa_nearest_rank":d,"ttfa_upper_bound_nearest_rank":u,"ttfa_upper_bound_linear_ms":linear_upper,"ttfa_gate":ttfa_gate,
            "cutoff_nearest_rank":distribution(all_cut),"cutoff_upper_bound":distribution(cut_upper),"cutoff_gate":cut_gate,
            "recall_evidence":recall_gate,"paired_config_order_count":pair_valid_count,
            "stale_observations_known":stale_known,"stale_observations_unknown":stale_unknown,
            "interruption_coverage":[list(x) for x in sorted(coverage)],"rapid_double_reviewed":rapid_complete,
            "planned_interruptions":len(declared),"exclusion_reasons":dict(exclusion),"turns":turn_details,"interruptions":cut_details,
            "note":"Offline verification of supplied data only. Original bench uses linear percentile; nearest-rank and uncertainty are supplemental conservative gates. No overall stage pass claim."}


def main():
    import bench
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("private_manifest",type=Path);p.add_argument("private_evidence",type=Path);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();raw=a.private_manifest.read_bytes()
    result=report(json.loads(a.private_evidence.read_text(encoding="utf-8-sig")),json.loads(raw.decode("utf-8-sig")),hashlib.sha256(raw).hexdigest(),bench)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    if "fail" in (result["ttfa_gate"],result["cutoff_gate"]):return 1
    return 0 if result["ttfa_gate"]==result["cutoff_gate"]=="pass" and result["recall_evidence"]=="complete" else 2


if __name__=="__main__":raise SystemExit(main())
