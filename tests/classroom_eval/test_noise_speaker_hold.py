import copy
import json
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np
from evaluation.classroom.noise import mix, prepare, wav_write, read_pcm, offset_for, KINDS
from evaluation.classroom.speaker import score_speakers
from evaluation.classroom.hold import check_hold

HERE=Path(__file__).resolve().parents[2]/"evaluation/classroom"
BASE=json.loads((HERE/"trials.example.json").read_text())[0]
SHA=BASE["sha"]

class NoiseTests(unittest.TestCase):
    def setUp(self):
        t=np.arange(1600)/16000
        self.s=2000*np.sin(2*np.pi*200*t)
        self.n=np.random.default_rng(9).normal(0,1000,900)

    def test_levels_and_post_quantization(self):
        for level in (20,10,5,0):
            with self.subTest(level=level):
                pcm,m=mix(self.s,self.n,level,7)
                self.assertAlmostEqual(m["pre_quantization_snr_db"],level,places=9)
                self.assertAlmostEqual(m["post_quantization_estimated_snr_db"],level,places=2)
                self.assertEqual(m["clipped_samples"],0)
                self.assertEqual(len(pcm),len(self.s))

    def test_repeat_and_order_independent_offsets(self):
        a=offset_for("A","fan",900)
        offset_for("B","typing",900)
        self.assertEqual(a,offset_for("A","fan",900))
        x,m=mix(self.s,self.n,10,a);y,n=mix(self.s,self.n,10,a)
        np.testing.assert_array_equal(x,y);self.assertEqual(m,n)

    def test_clean_and_invalid_inputs(self):
        _,meta=mix(self.s,None,None,0)
        self.assertIsNone(meta["pre_quantization_snr_db"])
        self.assertIsNone(meta["post_quantization_estimated_snr_db"])
        for noise in (np.zeros(5),np.ones(5),np.array([float("nan")])):
            with self.assertRaises(ValueError):mix(self.s,noise,10,0)
        with self.assertRaises(ValueError):mix(np.zeros(5),self.n,10,0)
        with self.assertRaises(ValueError):mix(self.s,self.n,7,0)

    def test_matrix_reproducibility_and_consent(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            wav_write(root/"speech.wav",np.rint(self.s).astype("<i2"))
            wav_write(root/"noise.wav",np.rint(self.n).astype("<i2"))
            spec=dict(source="synthetic",clips=[dict(clip_id="clip",lang="synthetic",
                      path=str(root/"speech.wav"),device_route="synthetic")],
                      noises={kind:dict(path=str(root/"noise.wav")) for kind in KINDS})
            a=prepare(spec,root/"a");b=prepare(spec,root/"b")
            self.assertEqual(a,b)
            self.assertEqual(len(a["cases"]),25)
            for k in KINDS:
                rows=[r for r in a["cases"] if r["kind"]==k]
                self.assertEqual(len({r["noise_offset_samples"] for r in rows}),1)
            with self.assertRaises(FileExistsError):prepare(spec,root/"a")
            with self.assertRaises(ValueError):prepare(dict(spec,source="consented_recording"),root/"no-consent")
            self.assertFalse((root/"no-consent").exists())

    def test_reject_clipped_and_wrong_rate(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"clip.wav";wav_write(path,np.array([32767,2],dtype="<i2"))
            with self.assertRaises(ValueError):read_pcm(path)
            with wave.open(str(path),"wb") as f:
                f.setparams((1,2,8000,0,"NONE","NONE"));f.writeframes(b"\x01\x01"*10)
            with self.assertRaises(ValueError):read_pcm(path)


def trial(i,**kw):
    row=dict(BASE,trial_id=f"fixture-{i}",run_id="run",source="synthetic",mode="shadow",
             lang="hi-IN",truth="target",accepted=True,tutor_playback_active=True,
             short_command=False,shadow_decision=None,playback_cut=False,echo_present=False,
             reset_count=0,score_timeout_count=0)
    row.update(kw)
    if row["accepted"] is not True:
        row["accepted_frame"]=row["first_silent_frame"]=None
    return row


def run(**kw):
    row=dict(sha=SHA,run_id="run",source="synthetic",mode="shadow",lang="hi-IN",
             device_route="fixture",valid_duration_s=120,coverage_complete=True,
             false_starts=3,bystander_cuts=1)
    row.update(kw);return row


class SpeakerTests(unittest.TestCase):
    def test_actual_vs_shadow(self):
        rows=[trial(1,truth="other",accepted=True,shadow_decision=False,playback_cut=True),
              trial(2,truth="target",accepted=False,shadow_decision=True,short_command=True),
              trial(3,truth="target",accepted=None,short_command=True),
              trial(4,truth="overlap",accepted=True,shadow_decision=None)]
        result=score_speakers(rows,[run()])["groups"][0]
        self.assertEqual(result["actual"]["false_accepts"],1)
        self.assertEqual(result["actual"]["false_rejects"],1)
        self.assertEqual(result["actual"]["target_abstentions"],1)
        self.assertEqual(result["shadow"]["false_accepts"],0)
        self.assertEqual(result["bystander_cuts"]["count"],1)
        self.assertEqual(result["short_commands"]["count"],1)
        self.assertEqual(result["short_commands"]["unknown"],1)
        self.assertEqual(result["false_starts_rate"]["events_per_minute"],1.5)

    def test_modes_separate_and_missing_denominator(self):
        result=score_speakers([trial(1),trial(2,mode="normal",run_id="r2",lang="mr-IN")],[])
        self.assertEqual(len(result["groups"]),2)
        normal=next(g for g in result["groups"] if g["mode"]=="normal")
        self.assertIsNone(normal["shadow"])
        self.assertIsNone(normal["actual"]["false_accept_rate"])
        self.assertIsNone(normal["false_starts_rate"]["events_per_minute"])

    def test_incomplete_duration_not_counted(self):
        result=score_speakers([], [run(coverage_complete=False)])["groups"][0]
        self.assertEqual(result["false_starts_rate"]["unknown_runs"],1)
        self.assertIsNone(result["false_starts_rate"]["events_per_minute"])
        with self.assertRaises(ValueError):score_speakers([], [run(valid_duration_s=0)])
        with self.assertRaises(ValueError):score_speakers([], [run(),run()])

    def test_duplicate_invalid_and_run_mismatch(self):
        rows=[trial(1),trial(1),trial(2,mode="normal"),trial(3,playback_cut=True,tutor_playback_active=False)]
        result=score_speakers(rows,[run()])
        self.assertEqual(result["excluded_attempts"],4)
        self.assertIn("duplicate_trial_id",result["exclusion_reasons"])
        self.assertIn("run_condition_mismatch",result["exclusion_reasons"])
        self.assertIn("cut_without_confirmed_playback",result["exclusion_reasons"])

    def test_mixed_candidate_rejected(self):
        with self.assertRaises(ValueError):score_speakers([trial(1),trial(2,sha="1"*40)],[])

    def test_conditions_and_shadow_delay(self):
        rows=[trial(1,snr_db=10,shadow_decision_ms=80),trial(2,snr_db=0,shadow_decision_ms=120)]
        r=score_speakers(rows,[])
        self.assertEqual(len(r["by_condition"]),2)
        self.assertEqual(r["groups"][0]["shadow_decision_delay_ms"]["p95_ms"],120)
        self.assertEqual(score_speakers([trial(1,shadow_decision_ms=-1)],[])["excluded_attempts"],1)

    def test_resets_echo_timeouts(self):
        result=score_speakers([trial(1,echo_present=True,playback_cut=True,reset_count=2,score_timeout_count=None)],[])["groups"][0]
        self.assertEqual(result["echo_interruptions"]["count"],1)
        self.assertEqual(result["reset_count"]["count"],2)
        self.assertEqual(result["score_timeout_count"]["unknown"],1)


def state(seq=1,held=False,mode="hold",status="ready",session="s1"):
    return dict(kind="classroom.state",v=1,seq=seq,mode=mode,held=held,status=status,session=session)


def effects(**kw):
    row=dict(new_turns=0,mic_pcm_samples=0,pre_press_pcm_samples=0,speech_ends=0,
             playback_cuts=0,rendered_tutor_samples=128,stale_rendered_samples=0)
    row.update(kw);return row


def case(op,**kw):
    return dict(operation=op,session="s1",open_turn_before=False,queued_tutor_audio=True,**kw)


class HoldTests(unittest.TestCase):
    def test_closed_hold_and_delayed_scores(self):
        for op in ("closed_input","delayed_score","fallback"):
            with self.subTest(op=op):
                obs=dict(before=state(),after=state(),effects=effects())
                self.assertEqual(check_hold(case(op),obs)["status"],"pass")
                obs["effects"]["mic_pcm_samples"]=1
                self.assertIn("unexpected:mic_pcm_samples",check_hold(case(op),obs)["failures"])

    def test_hold_closed_does_not_cut_or_stop_playback(self):
        obs=dict(before=state(),after=state(),effects=effects(playback_cuts=1,rendered_tutor_samples=0))
        f=check_hold(case("closed_input"),obs)["failures"]
        self.assertIn("unexpected:playback_cuts",f)
        self.assertIn("queued_tutor_audio_not_rendered",f)

    def test_press_release_exactly_one_end(self):
        press=dict(before=state(),after=state(2,True),effects=effects())
        self.assertEqual(check_hold(case("press",request_seq=2),press)["status"],"pass")
        release=dict(before=state(2,True),after=state(3),effects=effects(speech_ends=1),release_sent_immediately=True)
        c=case("release",request_seq=3,press_ack_pending=True);c["open_turn_before"]=True
        self.assertEqual(check_hold(c,release)["status"],"pass")
        release["effects"]["speech_ends"]=2
        self.assertIn("unexpected:speech_ends",check_hold(c,release)["failures"])

    def test_duplicate_release_no_fake_turn(self):
        obs=dict(before=state(3),after=state(4),effects=effects())
        self.assertEqual(check_hold(case("duplicate_release",request_seq=4),obs)["status"],"pass")
        obs["effects"]["speech_ends"]=1
        self.assertEqual(check_hold(case("duplicate_release",request_seq=4),obs)["status"],"fail")

    def test_busy_ack_and_release_pending(self):
        obs=dict(before=state(),after=state(2,status="busy"),effects=effects())
        self.assertEqual(check_hold(case("busy",request_seq=2),obs)["status"],"pass")
        obs=dict(before=state(2,True),after=state(3,status="busy",held=True),effects=effects(),release_sent_immediately=False)
        result=check_hold(case("release",request_seq=3,press_ack_pending=True),obs)
        self.assertIn("release_rejected",result["failures"])
        self.assertIn("release_waited_for_press_ack",result["failures"])

    def test_old_session_and_stale_sequence(self):
        for op in ("stale","wrong_session"):
            obs=dict(before=state(3),after=state(3),effects=effects())
            self.assertEqual(check_hold(case(op),obs)["status"],"pass")
            obs["after"]=state(2,True)
            self.assertIn("sequence_regressed",check_hold(case(op),obs)["failures"])

    def test_missing_ack_timeout_fail_closed(self):
        obs=dict(before=state(2,True),after=None,effects=effects(),input_connected=False,ui_protected=False,restart_required=True)
        self.assertEqual(check_hold(case("timeout"),obs)["status"],"pass")
        obs["input_connected"]=True
        self.assertIn("unsafe:input_connected",check_hold(case("timeout"),obs)["failures"])

    def test_reconnect_and_lost_focus(self):
        obs=dict(before=state(session="old"),after=state(0),effects=effects(),input_connected=False,ui_protected=False)
        self.assertEqual(check_hold(case("reconnect"),obs)["status"],"pass")
        obs["after"]=state(0,True)
        self.assertIn("hold_not_closed",check_hold(case("reconnect"),obs)["failures"])
        obs=dict(before=state(3,True),after=state(4),effects=effects(speech_ends=1),input_connected=False,ui_protected=False)
        c=case("lost_focus");c["open_turn_before"]=True
        self.assertEqual(check_hold(c,obs)["status"],"pass")

    def test_missing_counter_not_pass(self):
        obs=dict(before=state(),after=state(),effects=effects())
        del obs["effects"]["stale_rendered_samples"]
        self.assertEqual(check_hold(case("closed_input"),obs)["status"],"unverified")

    def test_initial_normal_contract(self):
        obs=dict(after=state(0,mode="normal"),effects=effects())
        self.assertEqual(check_hold(case("query"),obs)["status"],"pass")
        obs["after"]=state(0,mode="normal",held=True)
        self.assertIn("after:normal_held",check_hold(case("query"),obs)["failures"])



class RecognitionTests(unittest.TestCase):
    def test_raw_corrected_are_separate(self):
        from evaluation.classroom.recognition import paired_score
        case=dict(case_id="a",wav_sha256="a"*64,reference="node क्या",terms=["node"])
        obs=[dict(case_id="a",wav_sha256="a"*64,arm="off",outcome="ok",raw_transcript="anode क्या",corrected_transcript="node क्या"),
             dict(case_id="a",wav_sha256="a"*64,arm="on",outcome="ok",raw_transcript="node क्या")]
        report=paired_score([case],obs,["off","on"])
        self.assertEqual(report["complete_raw_pairs"],1)
        off=report["arms"][0]["metrics"]
        self.assertEqual(off["raw"]["term_recall"],0)
        self.assertEqual(off["corrected"]["term_recall"],1)
        self.assertEqual(off["raw"]["wer"],0.5)
        self.assertIsNone(report["arms"][1]["metrics"]["corrected"]["wer"])

    def test_wrong_hash_and_missing(self):
        from evaluation.classroom.recognition import paired_score
        case=dict(case_id="a",wav_sha256="a"*64,reference="node",terms=["node"])
        obs=[dict(case_id="a",wav_sha256="b"*64,arm="off",outcome="ok",raw_transcript="node")]
        result=paired_score([case],obs,["off","on"])
        self.assertEqual(result["complete_raw_pairs"],0)
        self.assertEqual(result["arms"][0]["outcomes"],{"hash_mismatch":1})
        self.assertEqual(result["arms"][1]["outcomes"],{"missing":1})

    def test_empty_transcript_is_error_not_missing(self):
        from evaluation.classroom.recognition import paired_score
        case=dict(case_id="a",wav_sha256="a"*64,reference="node",terms=["node"])
        obs=[dict(case_id="a",wav_sha256="a"*64,arm="off",outcome="ok",raw_transcript="")]
        result=paired_score([case],obs,["off","on"])
        self.assertEqual(result["arms"][0]["metrics"]["raw"]["wer"],1)
        self.assertEqual(result["arms"][0]["metrics"]["raw"]["term_recall"],0)

    def test_duplicate_rejected(self):
        from evaluation.classroom.recognition import paired_score
        case=dict(case_id="a",wav_sha256="a"*64,reference="node",terms=["node"])
        o=dict(case_id="a",wav_sha256="a"*64,arm="off",outcome="timeout")
        with self.assertRaises(ValueError):paired_score([case],[o,o],["off","on"])

if __name__=="__main__":unittest.main()
