import copy
from pathlib import Path
import unittest

from evaluation.classroom.tokens import evaluate
from evaluation.classroom.visual import analyze
from evaluation import token_eval, attempt_import
from session import Session

SHA="a"*40
HASH="b"*64
WORKLOAD=Path(token_eval.__file__).with_name("token_workload.example.json")


def fixture_arm(workload,h,arm):
    run=token_eval.template(workload,h,arm)
    run.update(provider="fixture-provider",model="fixture-model",hardware_id="fixture",
               settings_hash=HASH,rubric_id="fixture-review",source="synthetic")
    states={label:Session() for label in {q["session"] for q in workload}}
    mapping=[]
    for s in states.values():s.evaluation_mode=arm
    for q,r in zip(workload,run["turns"]):
        s=states[q["session"]];turn=s.turn+1;s.start_turn(turn)
        bypass=arm=="optimized" and q["category"]=="local"
        route="local-fixture" if bypass else "question"
        s.ledger_route(turn,route,local_bypass=bypass)
        if not bypass:
            usage=100 if arm=="baseline" else 30
            a=s.begin_attempt(turn,run["provider"],run["model"],retry=False)
            s.finish_attempt(turn,a,"ok",dict(total_tokens=usage,input_tokens=usage-10,
                             output_tokens=10,cached_tokens=5,reasoning_tokens=2,
                             repeated_context_tokens=10))
        s.finish_ledger(turn,"ok")
        r.update(status="ok",route=route,quality="correct",elapsed_ms=100)
        mapping.append(dict(workload_id=q["id"],session_id=s.id,turn_id=turn,complete=True))
    e=dict(candidate_sha=SHA,arm=arm,source="synthetic",common_settings_sha256=HASH,
           cache_policy="fixture-fixed",input_manifest_sha256=HASH,run_id=arm+"-fixture",
           capture_complete_reviewed=True,quality_reviewed_independently=True,
           mapping=mapping,snapshots=[s.snapshot() for s in states.values()])
    return run,e


def snapshot_row(e,i):
    m=e["mapping"][i]
    snap=next(s for s in e["snapshots"] if s["session"]==m["session_id"])
    row=next(r for r in snap["token_ledger"] if r["turn_id"]==m["turn_id"])
    flat=[a for a in snap["token_attempts"] if a["turn_id"]==m["turn_id"]]
    return row,flat


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.w,self.h=token_eval.read_workload(WORKLOAD)
        self.b,self.be=fixture_arm(self.w,self.h,"baseline")
        self.o,self.oe=fixture_arm(self.w,self.h,"optimized")

    def result(self):
        return evaluate(self.w,self.h,self.b,self.o,self.be,self.oe)

    def test_actual_core_exports_and_arithmetic(self):
        r=self.result();c=r["comparison"]
        self.assertEqual(c["baseline"]["usage"]["total_tokens"]["complete_total"],3000)
        self.assertEqual(c["optimized"]["usage"]["total_tokens"]["complete_total"],600)
        self.assertEqual(c["token_saving_percent"],80)
        self.assertEqual(c["optimized"]["confirmed_completed_bypasses"],10)
        self.assertEqual(c["baseline"]["usage"]["cached_tokens"]["known_sum"],150)
        self.assertEqual(c["baseline"]["usage"]["reasoning_tokens"]["known_sum"],60)
        self.assertIsNone(r["verified_live_saving_percent"])
        self.assertEqual(r["team_savings_goal"],"unverified")

    def test_missing_total_not_zero(self):
        row,flat=snapshot_row(self.oe,0)
        row["attempts"][0]["usage"]["total_tokens"]=None
        flat[0]["usage"]["total_tokens"]=None
        r=self.result()
        self.assertIsNone(r["comparison"]["token_saving_percent"])
        self.assertIn("unknown_or_zero_provider_total",r["comparison_blockers"])

    def test_partial_log_and_retry_remain_visible(self):
        row,flat=snapshot_row(self.oe,0)
        self.oe["mapping"][0]["complete"]=False
        r=self.result()
        self.assertIsNone(r["comparison"])
        self.assertEqual(r["arms"]["optimized"]["partial_attempt_count"],1)
        self.assertIn("incomplete_attempt_log",r["comparison_blockers"])
        self.assertEqual(r["arms"]["optimized"]["observed_attempt_statuses"]["ok"],20)

    def test_model_fallback_separate(self):
        row,flat=snapshot_row(self.oe,0)
        row["attempts"][0]["model"]="fallback"
        flat[0]["model"]="fallback"
        r=self.result()
        self.assertIsNone(r["comparison"])
        self.assertIn("model_changing_fallback",r["comparison_blockers"])
        self.assertEqual(len(r["arms"]["optimized"]["provider_model_breakdown_observed_only"]),2)

    def test_cancelled_and_failed_requests_count(self):
        row,flat=snapshot_row(self.oe,0)
        snapshot=next(s for s in self.oe["snapshots"] if s["session"]==self.oe["mapping"][0]["session_id"])
        for i,status in enumerate(("cancelled","error","timeout")):
            a=copy.deepcopy(row["attempts"][0]);a["attempt_id"]="extra-"+str(i);a["status"]=status;a["retry"]=True
            row["attempts"].append(a)
            snapshot["token_attempts"].append(dict(a,session_id=snapshot["session"],turn_id=row["turn_id"]))
        r=self.result()
        self.assertEqual(r["arms"]["optimized"]["observed_retry_calls"],3)
        self.assertEqual(r["arms"]["optimized"]["observed_attempt_statuses"]["cancelled"],1)
        self.assertEqual(r["arms"]["optimized"]["observed_attempt_statuses"]["error"],1)
        self.assertEqual(r["arms"]["optimized"]["observed_attempt_statuses"]["timeout"],1)
        self.assertEqual(r["comparison"]["optimized"]["usage"]["total_tokens"]["complete_total"],690)

    def test_verified_bypass_required(self):
        i=next(i for i,q in enumerate(self.w) if q["category"]=="local")
        row,_=snapshot_row(self.oe,i);row["local_bypass"]=False
        with self.assertRaises(ValueError):self.result()

    def test_flat_export_mismatch(self):
        row,flat=snapshot_row(self.oe,0)
        flat[0]["usage"]["total_tokens"]+=1
        with self.assertRaises(ValueError):self.result()

    def test_matched_policy_provider_and_inputs(self):
        self.oe["cache_policy"]="other"
        self.assertIn("unmatched_cache_policy",self.result()["comparison_blockers"])
        self.oe["cache_policy"]=self.be["cache_policy"]
        self.oe["input_manifest_sha256"]="c"*64
        self.assertIn("unmatched_input_manifest_sha256",self.result()["comparison_blockers"])

    def test_quality_regression_not_savings_acceptance(self):
        self.o["turns"][0]["quality"]="incorrect"
        r=self.result()
        self.assertEqual(r["comparison"]["token_saving_percent"],80)
        self.assertIn("quality_or_completion_regression",r["comparison_blockers"])

    def test_session_mapping_and_order(self):
        self.oe["mapping"][0]["session_id"]=self.oe["mapping"][-1]["session_id"]
        with self.assertRaises(ValueError):self.result()

    def test_prior_arm_runtime_identity_reuse(self):
        self.oe["run_id"]=self.be["run_id"]
        with self.assertRaises(ValueError):self.result()

    def test_capture_attestation_required(self):
        self.oe["capture_complete_reviewed"]=False
        r=self.result();self.assertIsNone(r["comparison"])
        self.assertIn("capture_completeness_not_reviewed",r["comparison_blockers"])


def e(kind,turn=1,clause=1,session="s",time=100,**kw):
    a=dict(kind=kind,session=session,turn=turn,clause=clause,time_ms=time,clock_id="browser-"+session)
    if kind=="playback.start":a["source"]="output timestamp estimate"
    if kind=="visual.paint":a["source"]="rAF paint proxy"
    a.update(kw);return a


def p(turn=1,clause=1,session="s",**kw):
    a=dict(session=session,turn=turn,clause=clause,paint_required=True)
    a.update(kw);return a


def capture(turn=1,clause=1,session="s",**kw):
    a=dict(session=session,turn=turn,clause=clause,candidate_sha=SHA,source="physical",
           reviewed=True,clocks_aligned=True,display_identified=True,tutor_identified=True,
           capture_consent=True,capture_sha256=HASH,calibration_sha256=HASH,clock_id="capture",
           visible_ms=155,audible_ms=100,uncertainty_ms=5)
    a.update(kw);return a


def audio_trace():
    return [e("visual.expected"),e("playback.start"),e("visual.paint",time=155),e("playback.complete",time=300)]


class VisualTests(unittest.TestCase):
    def r(self,trace=None,plan=None,physical=None,source="synthetic"):
        return analyze(audio_trace() if trace is None else trace,[p()] if plan is None else plan,
                       [] if physical is None else physical,candidate=SHA,source=source)

    def test_proxy_is_not_physical(self):
        r=self.r()
        self.assertEqual(r["browser_paint_proxy"]["absolute_nearest_rank"]["p95_ms"],55)
        self.assertEqual(r["legacy_proxy_summary"]["p95_absolute_ms"],55)
        self.assertEqual(r["physical"]["team_goal"],"unverified")
        self.assertEqual(r["physical"]["absolute_nearest_rank"]["n"],0)

    def test_synthetic_physical_label_not_promoted(self):
        r=self.r(physical=[capture()])
        self.assertEqual(r["physical"]["absolute_nearest_rank"]["n"],0)
        self.assertIn("nonlive_physical_fixture",r["unverified_reasons"])

    def test_reviewed_physical_fixture_logic(self):
        # Fabricated live-labelled evidence tests logic only, not actual measurements.
        r=self.r(physical=[capture()],source="live")
        self.assertEqual(r["physical"]["team_goal"],"pass")
        self.assertEqual(r["physical"]["absolute_nearest_rank"]["p95_ms"],55)
        r=self.r(physical=[capture(visible_ms=198)],source="live")
        self.assertEqual(r["physical"]["team_goal"],"unverified")
        r=self.r(physical=[capture(visible_ms=201)],source="live")
        self.assertEqual(r["physical"]["team_goal"],"fail")

    def test_unreviewed_and_missing_clock(self):
        r=self.r(physical=[capture(display_identified=False)],source="live")
        self.assertEqual(r["physical"]["team_goal"],"unverified")
        self.assertIn("unreviewed_physical_capture",r["unverified_reasons"])
        t=audio_trace();t[2]["clock_id"]="different"
        self.assertEqual(self.r(trace=t)["browser_paint_proxy"]["diagnostic_gate"],"unverified")

    def test_barge_in_stale_paint(self):
        t=[e("visual.expected"),e("playback.start"),e("vad.speech_start",turn=2),
           e("visual.paint",time=150)]
        r=self.r(trace=t,source="live")
        self.assertEqual(r["counters"]["stale_paints"],1)
        self.assertEqual(r["physical"]["team_goal"],"fail")

    def test_cut_before_paint_is_not_rendered(self):
        t=[e("visual.expected"),e("playback.start"),e("playback.cut")]
        r=self.r(trace=t,plan=[p(paint_required=False)])
        self.assertEqual(r["missing_required"],[])
        t.append(e("visual.paint"))
        r=self.r(trace=t,plan=[p(paint_required=False)])
        self.assertEqual(r["counters"]["unexpected_suppressed_paints"],1)

    def test_stale_revision_and_missing_revision(self):
        r=self.r(plan=[p(context_revision=3)])
        self.assertEqual(r["counters"]["revision_unverified"],1)
        self.assertEqual(r["browser_paint_proxy"]["diagnostic_gate"],"unverified")
        t=audio_trace();t[2]["context_revision"]=2
        self.assertEqual(self.r(trace=t,plan=[p(context_revision=3)])["counters"]["stale_revision_paints"],1)
        t[2]["context_revision"]=3
        self.assertEqual(self.r(trace=t,plan=[p(context_revision=3)])["browser_paint_proxy"]["diagnostic_gate"],"pass")

    def test_duplicate_and_paint_before_start(self):
        t=audio_trace();t.insert(3,e("visual.paint",time=160))
        self.assertEqual(self.r(trace=t)["counters"]["duplicate_paints"],1)
        t=audio_trace();t[1],t[2]=t[2],t[1]
        self.assertEqual(self.r(trace=t)["counters"]["paint_before_start"],1)

    def test_interleaved_sessions_do_not_cross(self):
        t=audio_trace()[:2]+[e("visual.expected",session="s2"),e("playback.start",session="s2"),
                            e("visual.paint",session="s",time=155),e("visual.paint",session="s2",time=160)]
        r=self.r(trace=t,plan=[p(),p(session="s2")])
        self.assertEqual(r["browser_paint_proxy"]["absolute_nearest_rank"]["n"],2)
        self.assertEqual(r["browser_paint_proxy"]["diagnostic_gate"],"pass")

    def test_disconnect_and_plan_gap(self):
        t=audio_trace()[:2]+[e("session.disconnect"),e("visual.paint")]
        r=self.r(trace=t)
        self.assertEqual(r["counters"]["stale_paints"],1)
        r=self.r(trace=audio_trace(),plan=[p(),p(clause=2)])
        self.assertEqual(r["browser_paint_proxy"]["diagnostic_gate"],"unverified")
        self.assertEqual(r["missing_required"],[["s",1,2]])

    def test_duplicate_terminal_is_diagnostic(self):
        t=audio_trace()+[e("playback.cut")]
        r=self.r(trace=t)
        self.assertEqual(r["counters"]["duplicate_terminal_notifications"],1)
        self.assertEqual(r["browser_paint_proxy"]["diagnostic_gate"],"pass")


if __name__=="__main__":unittest.main()
