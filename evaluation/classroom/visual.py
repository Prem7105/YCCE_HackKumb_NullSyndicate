"""Independent clause/revision audit plus separate optical/acoustic skew.

Browser rAF and getOutputTimestamp are proxies, never measured screen/speaker
skew. Existing evaluation.visual_sync remains unchanged.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from .scorer import distribution, finite

CLAUSE_KINDS=("visual.expected","playback.start","playback.cut","playback.complete","visual.paint")
OTHER_KINDS=("vad.speech_start","vad.cutoff","session.reset","session.disconnect")


def sha(x,n=64):
    return isinstance(x,str) and re.fullmatch(rf"[0-9a-f]{{{n}}}",x) is not None


def key(e):
    if not isinstance(e,dict) or not isinstance(e.get("session"),str) or not e["session"] or type(e.get("turn")) is not int or e["turn"]<0 or type(e.get("clause")) is not int or e["clause"]<0:
        raise ValueError("invalid clause identity")
    return (e["session"],e["turn"],e["clause"])


def physical_value(row,candidate):
    if row.get("candidate_sha")!=candidate or row.get("source")!="physical":
        return None,"nonphysical_or_candidate_mismatch"
    if not all(row.get(k) is True for k in ("reviewed","clocks_aligned","display_identified","tutor_identified","capture_consent")):
        return None,"unreviewed_physical_capture"
    if not sha(row.get("capture_sha256")) or not sha(row.get("calibration_sha256")):
        return None,"missing_physical_provenance"
    if not isinstance(row.get("clock_id"),str) or not row["clock_id"]:
        return None,"missing_clock"
    if not all(finite(row.get(k)) and row[k]>=0 for k in ("visible_ms","audible_ms","uncertainty_ms")):
        return None,"invalid_physical_timing"
    return (row["visible_ms"]-row["audible_ms"],row["uncertainty_ms"]),None


def analyze(trace, plan, physical, *, candidate, source, legacy=None):
    if not sha(candidate,40) or source not in ("synthetic","browser","live","replay"):
        raise ValueError("candidate/source required")
    if not all(isinstance(x,list) for x in (trace,plan,physical)):
        raise ValueError("trace, predeclared plan and physical captures must be arrays")
    if legacy is None:
        from evaluation.visual_sync import analyze as legacy
    planned={}
    for row in plan:
        k=key(row)
        if k in planned or type(row.get("paint_required")) is not bool:
            raise ValueError("duplicate plan or missing paint expectation")
        # Revision is an optional v1 adapter field, not present in old HUD export.
        if row.get("context_revision") is not None and (type(row["context_revision"]) is not int or row["context_revision"]<0):
            raise ValueError("invalid expected revision")
        planned[k]=row
    phys={}
    for row in physical:
        k=key(row)
        if k in phys or k not in planned:
            raise ValueError("duplicate/unplanned physical capture")
        phys[k]=row
    state={};active={};closed=set();starts={};painted={};terminal=set();expected=set()
    counters=Counter();reasons=Counter();proxy=[];details=[];legacy_trace=[]
    sessions={k[0] for k in planned}
    for e in trace:
        if not isinstance(e,dict) or e.get("kind") not in CLAUSE_KINDS+OTHER_KINDS:
            counters["unknown_event"]+=1;continue
        kind=e["kind"];session=e.get("session");turn=e.get("turn")
        if not isinstance(session,str) or not session or type(turn) is not int or turn<0:
            counters["invalid_event"]+=1;continue
        if session not in sessions:
            counters["unexpected_session"]+=1
            if kind=="visual.paint":counters["stale_paints"]+=1
            continue
        if kind=="vad.cutoff":
            # Cutoff estimates are not visual paints, not physical latency.
            continue
        if kind in ("session.reset","session.disconnect"):
            closed.add(session);active.pop(session,None)
            continue
        if session in closed:
            counters["events_after_reset_or_disconnect"]+=1
            if kind=="visual.paint":counters["stale_paints"]+=1
            continue
        if kind=="vad.speech_start":
            if turn<state.get(session,turn):
                counters["stale_vad"]+=1;continue
            if turn>state.get(session,-1):
                old=active.pop(session,None)
                if old is not None:terminal.add(old)
                state[session]=turn
            legacy_trace.append(e);continue
        try:k=key(e)
        except ValueError:
            counters["invalid_event"]+=1;continue
        if k not in planned:
            counters["unplanned_clause"]+=1
            if kind=="visual.paint":counters["stale_paints"]+=1
            continue
        legacy_trace.append(e)
        if kind=="visual.expected":
            if k in expected:counters["duplicate_expected"]+=1
            expected.add(k);continue
        if kind=="playback.start":
            if turn<state.get(session,turn) or k in terminal:
                counters["stale_starts"]+=1;continue
            if k in starts:
                counters["duplicate_starts"]+=1;continue
            old=active.get(session)
            if old is not None and old!=k:terminal.add(old)
            state[session]=turn;active[session]=k;starts[k]=e
            continue
        if kind in ("playback.cut","playback.complete"):
            if k in terminal:counters["duplicate_terminal_notifications"]+=1
            elif k not in starts:counters["terminal_without_start"]+=1
            terminal.add(k)
            if active.get(session)==k:active.pop(session,None)
            continue
        # Actual observed browser paint. No optimistic or inferred paint.
        if k in painted:
            counters["duplicate_paints"]+=1
        if not planned[k]["paint_required"]:
            counters["unexpected_suppressed_paints"]+=1
        if (turn<state.get(session,turn) or k in terminal or
                (active.get(session) is not None and active[session]!=k)):
            counters["stale_paints"]+=1;continue
        if k not in starts:
            counters["paint_before_start"]+=1;continue
        if k in painted:continue
        painted[k]=e
        a=starts[k]
        if e.get("source")!="rAF paint proxy" or a.get("source")!="output timestamp estimate":
            counters["unsupported_proxy_source"]+=1;continue
        if not isinstance(e.get("clock_id"),str) or not e["clock_id"] or e["clock_id"]!=a.get("clock_id") or not finite(e.get("time_ms")) or not finite(a.get("time_ms")):
            counters["unknown_clock_comparisons"]+=1;continue
        proxy.append(e["time_ms"]-a["time_ms"])
    required={k for k,r in planned.items() if r["paint_required"]}
    physical_samples=[];physical_upper=[]
    for k,row in planned.items():
        paint=painted.get(k)
        revision_status="not_requested"
        if row.get("context_revision") is not None:
            if paint is None or type(paint.get("context_revision")) is not int:
                revision_status="unverified";counters["revision_unverified"]+=1
            elif paint["context_revision"]!=row["context_revision"]:
                revision_status="fail";counters["stale_revision_paints"]+=1
            else:revision_status="pass"
        if k in required and paint is None:reasons["missing_required_paint"]+=1
        p=phys.get(k);value=None;reason=None
        if k in required:
            if p is None:reason="missing_physical_capture"
            elif paint is None:reason="missing_correlated_paint"
            elif row.get("context_revision") is not None and revision_status!="pass":reason="unverified_revision"
            else:value,reason=physical_value(p,candidate)
            if reason:reasons[reason]+=1
            if value and source=="live":
                skew,uncertainty=value
                physical_samples.append(skew);physical_upper.append(abs(skew)+uncertainty)
            elif value:reasons["nonlive_physical_fixture"]+=1
        details.append({"session":k[0],"turn":k[1],"clause":k[2],"paint_required":row["paint_required"],
                        "paint_observed":paint is not None,"revision_status":revision_status,"physical_reason":reason})
    missing=sorted(required-set(painted))
    missing_expected=sorted(required-expected)
    bad=sum(counters[k] for k in ("stale_paints","paint_before_start","duplicate_paints","unexpected_suppressed_paints","stale_revision_paints","stale_starts","duplicate_starts","unplanned_clause","unexpected_session","invalid_event"))
    proxy_dist=distribution([abs(v) for v in proxy])
    proxy_gate="fail" if bad or (proxy_dist["p95_ms"] is not None and proxy_dist["p95_ms"]>100) else (
        "pass" if required and not missing and not missing_expected and len(proxy)==len(required) and not counters["revision_unverified"] else "unverified")
    phys_dist=distribution([abs(v) for v in physical_samples]);upper=distribution(physical_upper)
    physical_gate="unverified"
    if source=="live":
        if bad or (len(physical_samples)==len(required) and phys_dist["p95_ms"] is not None and phys_dist["p95_ms"]>100):physical_gate="fail"
        elif required and not missing and not missing_expected and len(physical_samples)==len(required) and upper["p95_ms"]<=100 and not counters["revision_unverified"]:physical_gate="pass"
    # Legacy compatibility is diagnostic, never upgrades proxy provenance.
    old=legacy(legacy_trace)
    return {"candidate_sha":candidate,"source":source,"planned_required":len(required),"planned_suppressed":len(planned)-len(required),
            "missing_required":[list(k) for k in missing],"missing_expected_events":[list(k) for k in missing_expected],
            "counters":dict(counters),"unverified_reasons":dict(reasons),
            "browser_paint_proxy":{"signed_skew_ms":proxy,"absolute_nearest_rank":proxy_dist,"diagnostic_gate":proxy_gate},
            "physical":{"signed_skew_ms":physical_samples,"absolute_nearest_rank":phys_dist,"upper_bound_nearest_rank":upper,"team_goal":physical_gate},
            "legacy_proxy_summary":old,"clauses":details,
            "note":"rAF/estimated output mapping is not physical screen/speaker skew. Physical capture requires synchronized visible display and audible tutor signal, consent and independent review."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for flag in ("trace","plan","physical","output"):p.add_argument("--"+flag,required=True,type=Path)
    p.add_argument("--candidate",required=True);p.add_argument("--source",choices=("synthetic","browser","live","replay"),required=True)
    a=p.parse_args()
    def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))
    r=analyze(read(a.trace),read(a.plan),read(a.physical),candidate=a.candidate,source=a.source)
    with a.output.open("x",encoding="utf-8") as f:json.dump(r,f,indent=2,allow_nan=False);f.write("\n")
    return 1 if r["physical"]["team_goal"]=="fail" else 0 if r["physical"]["team_goal"]=="pass" else 2


if __name__=="__main__":raise SystemExit(main())
