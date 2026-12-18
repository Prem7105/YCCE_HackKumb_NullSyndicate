"""Separate actual gate behavior from research shadow predictions."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from .scorer import validate, identity, finite, distribution, SHA

MODES=("normal","hold","shadow","automatic")
LANGS=("hi-IN","mr-IN","en-IN","unknown")
FLAGS=("short_command","playback_cut","echo_present")
COUNTS=("reset_count","score_timeout_count")
RUN_COUNTS=("false_starts","bystander_cuts")


def ratio(a,b):
    return a/b if b else None


def summarize(part, runs):
    def confusion(field):
        c=Counter((r["truth"],r.get(field)) for r in part)
        other=sum(n for (t,_),n in c.items() if t=="other")
        target=sum(n for (t,_),n in c.items() if t=="target")
        return {"target_attempts":target,"other_attempts":other,
                "false_accepts":c["other",True],"false_rejects":c["target",False],
                "false_accept_rate":ratio(c["other",True],other),
                "false_reject_rate":ratio(c["target",False],target),
                "abstentions":sum(n for (_,v),n in c.items() if v is None),
                "target_abstentions":c["target",None],"other_abstentions":c["other",None],
                "overlap_attempts":sum(n for (t,_),n in c.items() if t=="overlap"),
                "confusion":[{"truth":t,"decision":v,"count":n} for (t,v),n in c.items()]}
    actual=confusion("accepted")
    short=[r for r in part if r.get("short_command") is True and r["truth"]=="target"]
    echo=[r for r in part if r.get("echo_present") is True and r.get("tutor_playback_active") is True]
    cuts=[r for r in part if r["truth"]=="other" and r.get("tutor_playback_active") is True]
    def count_known(field, rows, yes):
        known=[r[field] for r in rows if r.get(field) is not None]
        return {"eligible":len(rows),"known":len(known),"unknown":len(rows)-len(known),"count":sum(yes(v) for v in known)}
    joined={"attempts":len(part),"actual":actual,"short_commands":count_known("accepted",short,lambda x:x is False),
            "echo_interruptions":count_known("playback_cut",echo,lambda x:x is True),
            "bystander_cuts":count_known("playback_cut",cuts,lambda x:x is True),
            "decision_delay_ms":distribution([(r["accepted_frame"]-r["candidate_frame"])*1000/r["sample_rate"] for r in part
                if r["accepted_frame"] is not None and r["candidate_frame"] is not None]),
            "shadow":confusion("shadow_decision") if part and all(r["mode"]=="shadow" for r in part) else None,
            "shadow_decision_delay_ms":distribution([r["shadow_decision_ms"] for r in part if r.get("shadow_decision_ms") is not None])}
    for field in COUNTS:
        joined[field]=count_known(field,part,lambda x:x)
    for count in RUN_COUNTS:
        complete=[r for r in runs if r.get("coverage_complete") is True and r[count] is not None]
        duration=sum(r["valid_duration_s"] for r in complete)
        joined[count+"_rate"]={"known_runs":len(complete),"unknown_runs":len(runs)-len(complete),
                               "valid_duration_s":duration,"events":sum(r[count] for r in complete),
                               "events_per_minute":ratio(60*sum(r[count] for r in complete),duration)}
    return joined


def score_speakers(trials, run_manifest):
    if not isinstance(trials,list) or not isinstance(run_manifest,list):
        raise ValueError("expected arrays of trials and private continuous-run metadata")
    run_ids=set(); runs={}
    for r in run_manifest:
        if not isinstance(r,dict) or not isinstance(r.get("sha"),str) or not SHA.fullmatch(r["sha"]) or not isinstance(r.get("run_id"),str) or not r["run_id"]:
            raise ValueError("invalid run identity")
        key=(r["sha"],r["run_id"])
        if key in run_ids: raise ValueError("duplicate continuous run")
        run_ids.add(key)
        if r.get("mode") not in MODES or r.get("source") not in ("synthetic","replay","physical") or r.get("lang") not in LANGS or type(r.get("coverage_complete")) is not bool:
            raise ValueError("invalid run condition")
        if not isinstance(r.get("device_route"),str) or not r["device_route"].strip():
            raise ValueError("run device route required")
        if not finite(r.get("valid_duration_s")) or r["valid_duration_s"]<=0:
            raise ValueError("invalid run duration")
        if any(k not in r or (r[k] is not None and (type(r[k]) is not int or r[k]<0)) for k in RUN_COUNTS):
            raise ValueError("invalid run event counts")
        runs[key]=r
    ids=Counter(i for r in trials if (i:=identity(r)) is not None)
    shas={i[0] for i in ids}|{i[0] for i in runs}
    if len(shas)>1:
        raise ValueError("mixed candidate SHAs; score separately")
    groups=defaultdict(list); condition_groups=defaultdict(list); run_groups=defaultdict(list); excluded=Counter()
    for r in trials:
        reasons=validate(r)
        if reasons:
            excluded.update(reasons);continue
        i=identity(r)
        if ids[i]>1: reasons.append("duplicate_trial_id")
        if r.get("invalid_reason") is not None: reasons.append("declared_invalid")
        if r.get("mode") not in MODES or r.get("lang") not in LANGS:
            reasons.append("invalid_mode_or_language")
        for k in FLAGS+("shadow_decision",):
            if r.get(k) is not None and type(r[k]) is not bool: reasons.append("bad:"+k)
        for k in COUNTS:
            if r.get(k) is not None and (type(r[k]) is not int or r[k]<0): reasons.append("bad:"+k)
        if r.get("shadow_decision_ms") is not None and (not finite(r["shadow_decision_ms"]) or r["shadow_decision_ms"]<0):
            reasons.append("invalid_shadow_delay")
        if (r.get("shadow_decision") is not None or r.get("shadow_decision_ms") is not None) and r.get("mode")!="shadow":
            reasons.append("shadow_value_outside_shadow_arm")
        if r.get("playback_cut") is True and r.get("tutor_playback_active") is not True:
            reasons.append("cut_without_confirmed_playback")
        run=runs.get(i[:2])
        if run and (r.get("source"),r.get("mode"),r.get("lang"))!=(run["source"],run["mode"],run["lang"]):
            reasons.append("run_condition_mismatch")
        if reasons:
            excluded.update(reasons);continue
        groups[(r["source"],r["mode"],r["lang"])].append(r)
        condition_groups[(r["source"],r["mode"],r["lang"],r["condition"],r["snr_db"])].append(r)
    for key,run in runs.items():
        run_groups[(run["source"],run["mode"],run["lang"])].append(run)
    keys=sorted(set(groups)|set(run_groups))
    return {"candidate_sha":next(iter(shas)) if shas else None,"input_attempts":len(trials),
            "valid_attempts":sum(map(len,groups.values())),"excluded_attempts":len(trials)-sum(map(len,groups.values())),
            "exclusion_reasons":dict(excluded),"groups":[{"source":s,"mode":m,"lang":l,**summarize(groups[(s,m,l)],run_groups[(s,m,l)])} for s,m,l in keys],
            "by_condition":[{"source":s,"mode":m,"lang":l,"condition":c,"snr_db":sn,**summarize(v,[])} for (s,m,l,c,sn),v in sorted(condition_groups.items(),key=lambda item:str(item[0]))],
            "note":"shadow prediction is never a prevented interruption; rates use only complete continuous-run counters and valid durations."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trials");p.add_argument("private_run_manifest");p.add_argument("--output")
    a=p.parse_args()
    def load(path):return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    result=score_speakers(load(a.trials),load(a.private_run_manifest))
    data=json.dumps(result,indent=2,allow_nan=False)
    if a.output:Path(a.output).write_text(data+"\n",encoding="utf-8")
    else:print(data)
    return 2 if result["excluded_attempts"] else 0


if __name__=="__main__":
    raise SystemExit(main())
