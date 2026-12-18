import copy
import json
from pathlib import Path
import unittest
import numpy as np
from evaluation.classroom.acoustic import align, analyze, event_frame
from evaluation.classroom.official import report, ack_valid

RATE=16000
SHA="a"*40
HASH="b"*64

def spec(mode="cutoff",source="synthetic",**kw):
    s=dict(mode=mode,source=source,measurement_source="loopback",threshold_rms=.03,
           silence_duration_ms=50,bleed_monitor_ms=500,
           anchors=[dict(event_ms=t,capture_frame=int(t*RATE/1000)) for t in (0,500,1500)],
           path_uncertainty_ms=2,anchor_uncertainty_ms=1,
           isolation_reviewed=True,threshold_reviewed=True,capture_consent=True,
           acoustic_output=True,echo_reviewed=True,reviewed=True,
           accepted_vad_ms=400,physical_onset_ms=350,vad_end_ms=400,observation_end_ms=1500)
    s.update(kw);return s


def signal(start,end,bleed=None):
    x=np.zeros(int(RATE*1.5));t=np.arange(len(x))/RATE
    x[int(start*RATE/1000):int(end*RATE/1000)]=.2*np.sin(2*np.pi*300*t[int(start*RATE/1000):int(end*RATE/1000)])
    if bleed:
        a,b=bleed;x[int(a*RATE/1000):int(b*RATE/1000)]=.15
    return x


class AlignmentTests(unittest.TestCase):
    def test_affine_mapping_and_uncertainty(self):
        a=[dict(event_ms=t,capture_frame=int((t*1.001+30)*16)) for t in (0,500,1000)]
        r=align(a,capture_rate=RATE,path_uncertainty_ms=2,anchor_uncertainty_ms=1)
        self.assertAlmostEqual(r["drift_ppm"],1000,delta=100)
        self.assertAlmostEqual(event_frame(r,500,RATE),int(530.5*16),delta=1)
        self.assertGreaterEqual(r["uncertainty_ms"],3)

    def test_bad_anchors_and_extrapolation(self):
        a=spec()["anchors"]
        for bad in (a[:2],[a[0],a[2],a[1]], [a[0],dict(event_ms=500,capture_frame=100),a[2]]):
            with self.assertRaises(ValueError):align(bad,capture_rate=RATE,path_uncertainty_ms=0,anchor_uncertainty_ms=0)
        r=align(a,capture_rate=RATE,path_uncertainty_ms=0,anchor_uncertainty_ms=0)
        with self.assertRaises(ValueError):event_frame(r,1501,RATE)


class AcousticTests(unittest.TestCase):
    def test_synthetic_never_verified(self):
        r=analyze(signal(100,490),RATE,spec())
        self.assertFalse(r["verified"]);self.assertIsNone(r["measured_ms"])
        self.assertAlmostEqual(r["candidate_ms"],90)

    def test_physical_fields_and_onset(self):
        # Fabricated physical-labelled record to exercise the validation path only.
        r=analyze(signal(100,490),RATE,spec(source="physical"))
        self.assertTrue(r["verified"])
        self.assertAlmostEqual(r["measured_ms"],90)
        self.assertAlmostEqual(r["physical_onset_to_silence_ms"],140)
        self.assertFalse(r["late_bleed"])
        self.assertGreaterEqual(r["silence_duration_ms"],50)

    def test_bleed_detected(self):
        r=analyze(signal(100,490,(800,820)),RATE,spec(source="physical"))
        self.assertTrue(r["verified"]);self.assertTrue(r["late_bleed"])

    def test_no_isolation_or_source_review(self):
        r=analyze(signal(100,490),RATE,spec(source="physical",isolation_reviewed=False))
        self.assertFalse(r["verified"])
        self.assertEqual(r["reason"],"not_reviewed_physical_capture")

    def test_no_post_cut_observation(self):
        r=analyze(signal(100,490),RATE,spec(source="physical",observation_end_ms=700))
        self.assertEqual(r["reason"],"insufficient_post_cut_observation")
        self.assertIsNone(r["measured_ms"])

    def test_already_silent_not_zero_cutoff(self):
        r=analyze(signal(100,300),RATE,spec(source="physical"))
        self.assertEqual(r["reason"],"no_confirmed_pre_cut_tutor_signal")
        self.assertIsNone(r["measured_ms"])

    def test_ttfa_and_preceding_output(self):
        r=analyze(signal(650,1000),RATE,spec(mode="ttfa",source="physical"))
        self.assertAlmostEqual(r["measured_ms"],250)
        r=analyze(signal(300,1000),RATE,spec(mode="ttfa",source="physical"))
        self.assertFalse(r["verified"])
        self.assertEqual(r["reason"],"tutor_audio_precedes_turn_end")

    def test_clipping_and_short_silence(self):
        x=signal(100,490);x[9000]=1
        self.assertEqual(analyze(x,RATE,spec(source="physical"))["reason"],"clipped_capture")
        with self.assertRaises(ValueError):analyze(signal(100,490),RATE,spec(silence_duration_ms=49))

    def test_genuine_zero_is_possible_only_active_preceding(self):
        r=analyze(signal(100,400),RATE,spec(source="physical"))
        self.assertEqual(r["measured_ms"],0)
        self.assertGreater(r["uncertainty_ms"],0)


class FixtureBench:
    """Synthetic stand-in for dependency-independent tests; no official prompts."""
    suite=[dict(id=f"{i:02}",lang="hi" if i%2 else "mr") for i in range(1,21)]
    @staticmethod
    def score(rows,cuts,source):
        obs=[r["ttfa_ms"] for r in rows if r["ttfa_ms"] is not None]
        ok=len(obs)==20 and all(r["status"]=="ok" for r in rows)
        cg=bool(cuts) and all(c["cut_ms"] is not None and c["cut_ms"]<300 and c["stale_frames"]==0 for c in cuts) and all(r["stale_frames"]==0 for r in rows)
        return dict(ttfa=dict(gate="pass" if ok else "pending"),
                    interruptions=dict(gate="pass" if cg else "pending"),
                    recall=dict(delta_pp=0 if all(r["off"] and r["on"] for r in rows) else None))


def fixture():
    m=dict(candidate_sha=SHA,seed=42,snr_db=10,sample_rate_hz=16000,channels=1,format="PCM16",
           noise=dict(consent_scope="synthetic fixture"),clips=[])
    data=dict(candidate_sha=SHA,manifest_sha256=HASH,source="live",turns=[],interruptions=[],
              interruption_plan=[],rapid_double_interruption_reviewed=True)
    def att(aid,mode,ms,turn):
        a=dict(attempt_id=aid,session="synthetic-"+aid,turn=turn,status="ok",candidate_sha=SHA,stale_frames=0)
        a["acoustic"]=dict(attempt_id=aid,session=a["session"],turn=turn,candidate_sha=SHA,mode=mode,
                           source="physical",measurement_source="loopback",verified=True,capture_sha256="c"*64,
                           spec_sha256="d"*64,measured_ms=ms,uncertainty_ms=10,silence_duration_ms=80,late_bleed=False)
        return a
    for q in FixtureBench.suite:
        cid=q["id"]
        m["clips"].append(dict(id=cid,lang=q["lang"],split="evaluation",mixed_sha256=HASH,clean_sha256=HASH,
                               speaker_id="fixture",consent_scope="fixture",condition_order=["off","on"],
                               pre_quantization_snr_db=10,mixed_clipped_samples=0,duration_s=1))
        for seq,arm in enumerate(("off","on")):
            a=att(cid+arm,"ttfa",700,seq)
            terms=[] if arm=="off" else ["fixture"]
            a.update(id=cid,arm=arm,sequence=seq,settings_sha256=HASH,wav_sha256=HASH,raw_transcript="fixture",
                     requested_terms=terms,confirmed_terms=terms,ack_session=a["session"],revision=1,ack_revision=1,ack_before_audio=True)
            data["turns"].append(a)
    for i,(lang,phase) in enumerate((l,p) for l in ("hi","mr") for p in ("early","middle","late")):
        aid="cut"+str(i);p=dict(attempt_id=aid,language=lang,phase=phase,rapid_group="r" if i in (0,1) else None)
        data["interruption_plan"].append(p)
        a=att(aid,"cutoff",150,i);a.update(p,accepted_vad_verified=True,tutor_playback_active=True)
        a["acoustic"]["physical_onset_to_silence_ms"]=200
        data["interruptions"].append(a)
    return data,m


class OfficialTests(unittest.TestCase):
    def test_complete_fixture_and_nonlive_guard(self):
        d,m=fixture()
        r=report(d,m,HASH,FixtureBench)
        self.assertEqual(r["ttfa_gate"],"pass");self.assertEqual(r["cutoff_gate"],"pass")
        self.assertEqual(r["recall_evidence"],"complete")
        self.assertEqual(r["ttfa_nearest_rank"]["n"],20)
        d["source"]="synthetic"
        r=report(d,m,HASH,FixtureBench)
        self.assertEqual(r["ttfa_gate"],"unverified");self.assertEqual(r["cutoff_gate"],"unverified");self.assertEqual(r["recall_evidence"],"unverified")

    def test_missing_ack_hash_and_order(self):
        d,m=fixture()
        d["turns"][1]["ack_revision"]=2
        d["turns"][2]["wav_sha256"]="1"*64
        d["turns"][4]["sequence"]=2
        r=report(d,m,HASH,FixtureBench)
        self.assertEqual(r["recall_evidence"],"unverified")
        self.assertEqual(r["ttfa_gate"],"unverified")
        self.assertIn("vocabulary_ack_unconfirmed",r["exclusion_reasons"])
        self.assertIn("candidate_or_audio_hash_mismatch",r["exclusion_reasons"])
        self.assertIn("condition_order_mismatch",r["exclusion_reasons"])

    def test_stale_and_cut_boundary_fail(self):
        d,m=fixture()
        d["interruptions"][0]["acoustic"].update(measured_ms=300,physical_onset_to_silence_ms=350)
        r=report(d,m,HASH,FixtureBench);self.assertEqual(r["cutoff_gate"],"fail")
        d,m=fixture();d["interruptions"][0]["stale_frames"]=1
        self.assertEqual(report(d,m,HASH,FixtureBench)["cutoff_gate"],"fail")
        d,m=fixture();d["interruptions"][0]["acoustic"]["late_bleed"]=True
        self.assertEqual(report(d,m,HASH,FixtureBench)["cutoff_gate"],"fail")

    def test_uncertainty_near_threshold_not_pass(self):
        d,m=fixture()
        d["interruptions"][0]["acoustic"].update(measured_ms=295,physical_onset_to_silence_ms=345)
        for a in d["turns"]:
            a["acoustic"]["measured_ms"]=895
        r=report(d,m,HASH,FixtureBench)
        self.assertEqual(r["cutoff_gate"],"unverified");self.assertEqual(r["ttfa_gate"],"unverified")

    def test_missing_plan_rapid_and_stale(self):
        d,m=fixture();d["interruptions"].pop()
        self.assertEqual(report(d,m,HASH,FixtureBench)["cutoff_gate"],"unverified")
        d,m=fixture();d["rapid_double_interruption_reviewed"]=False
        self.assertEqual(report(d,m,HASH,FixtureBench)["cutoff_gate"],"unverified")
        d,m=fixture();d["turns"][1]["stale_frames"]=None
        self.assertEqual(report(d,m,HASH,FixtureBench)["cutoff_gate"],"unverified")

    def test_reject_bad_manifest_and_duplicates(self):
        d,m=fixture();m["clips"][0]["pre_quantization_snr_db"]=5
        with self.assertRaises(ValueError):report(d,m,HASH,FixtureBench)
        d,m=fixture();d["turns"].append(copy.deepcopy(d["turns"][0]))
        with self.assertRaises(ValueError):report(d,m,HASH,FixtureBench)
        d,m=fixture()
        with self.assertRaises(ValueError):report(d,m,"d"*64,FixtureBench)

    def test_identity_and_calibration_unverified(self):
        d,m=fixture();d["turns"][1]["acoustic"]["turn"]=99;d["interruptions"][0]["acoustic"]["verified"]=False
        r=report(d,m,HASH,FixtureBench)
        self.assertEqual(r["ttfa_nearest_rank"]["n"],19)
        self.assertEqual(r["cutoff_nearest_rank"]["n"],5)
        self.assertIn("acoustic_identity_mismatch",r["exclusion_reasons"])

    def test_timeout_visible(self):
        d,m=fixture();d["turns"][1]["status"]="timeout"
        r=report(d,m,HASH,FixtureBench)
        self.assertEqual(r["ttfa_gate"],"fail")
        self.assertIn("status:timeout",r["exclusion_reasons"])

if __name__=="__main__":unittest.main()
