"""Offline analysis of a reviewed isolated tutor-output acoustic trace.

Do not use a mixed student/tutor microphone or AudioWorklet callback as the
isolated source. Synthetic fixtures validate algorithms, not acoustic hardware.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import wave
import numpy as np


def number(v):
    return type(v) in (int,float) and math.isfinite(v)


def align(anchors, *, capture_rate, path_uncertainty_ms, anchor_uncertainty_ms):
    """Fit capture milliseconds = slope * event milliseconds + intercept.

    Use >=3 synchronized before/during/after reference markers. The max
    absolute residual plus attested path/marker uncertainty is a conservative
    uncertainty estimate, not a statistical confidence interval.
    """
    if type(capture_rate) is not int or capture_rate<=0 or not isinstance(anchors,list) or len(anchors)<3:
        raise ValueError("need >=3 ordered anchor pairs and positive capture rate")
    if not all(number(x) and x>=0 for x in (path_uncertainty_ms,anchor_uncertainty_ms)):
        raise ValueError("uncertainty must be nonnegative")
    e=[];c=[]
    for a in anchors:
        if not isinstance(a,dict) or not number(a.get("event_ms")) or type(a.get("capture_frame")) is not int or a["capture_frame"]<0:
            raise ValueError("bad anchor")
        e.append(a["event_ms"]);c.append(a["capture_frame"]*1000/capture_rate)
    if any(b<=a for a,b in zip(e,e[1:])) or any(b<=a for a,b in zip(c,c[1:])):
        raise ValueError("anchors must increase strictly")
    x=np.array(e,dtype=float);y=np.array(c,dtype=float)
    centered=x-x.mean();slope=float(np.dot(centered,y-y.mean())/np.dot(centered,centered))
    intercept=float(y.mean()-slope*x.mean())
    if not math.isfinite(slope) or not 0.995<=slope<=1.005:
        raise ValueError("clock drift exceeds 5000 ppm; recalibrate")
    residual=float(np.max(np.abs(y-(slope*x+intercept))))
    return {"slope":slope,"intercept_ms":intercept,"drift_ppm":(slope-1)*1e6,
            "max_residual_ms":residual,"uncertainty_ms":residual+path_uncertainty_ms+anchor_uncertainty_ms,
            "event_range_ms":[e[0],e[-1]]}


def event_frame(cal, event_ms, rate):
    if not number(event_ms) or not cal["event_range_ms"][0]<=event_ms<=cal["event_range_ms"][1]:
        raise ValueError("event outside calibration range")
    return int(round((cal["slope"]*event_ms+cal["intercept_ms"])*rate/1000))


def analyze(samples, rate, spec):
    """Measure candidate TTFA or interruption in the provided capture.

    RMS on fixed 5 ms blocks; silence is >=50 ms below a
    reviewed threshold; require >=500 ms post-silence observation. Silence
    timestamp is start of first qualifying quiet block. A later loud block
    marks bleed; use an isolated tutor reference and manually review signal
    attribution, weak tails, and threshold. Not robust to overlapping voices
    without isolation.
    """
    x=np.asarray(samples,dtype=float)
    if type(rate) is not int or rate<8000 or x.ndim!=1 or len(x)==0 or not np.isfinite(x).all():
        raise ValueError("invalid capture")
    if np.max(np.abs(x))>1:
        raise ValueError("expected normalized PCM")
    mode=spec.get("mode")
    if mode not in ("ttfa","cutoff"):
        raise ValueError("unknown measurement mode")
    for k in ("threshold_rms","silence_duration_ms","bleed_monitor_ms"):
        if not number(spec.get(k)):raise ValueError("missing "+k)
    threshold=spec["threshold_rms"]
    if not 0<threshold<1 or spec["silence_duration_ms"]<50 or spec["bleed_monitor_ms"]<500:
        raise ValueError("invalid threshold or insufficient monitor period")
    for k in ("isolation_reviewed","threshold_reviewed","capture_consent","acoustic_output","echo_reviewed","reviewed"):
        if type(spec.get(k)) is not bool:raise ValueError("missing reviewed flag "+k)
    cal=align(spec["anchors"],capture_rate=rate,path_uncertainty_ms=spec["path_uncertainty_ms"],anchor_uncertainty_ms=spec["anchor_uncertainty_ms"])
    start_ms=spec.get("vad_end_ms" if mode=="ttfa" else "accepted_vad_ms")
    start=event_frame(cal,start_ms,rate)
    limit=event_frame(cal,spec.get("observation_end_ms"),rate)
    if not 0<=start<limit<=len(x):raise ValueError("invalid capture window")
    width=max(1,round(rate*.005));block_ms=width/rate*1000
    rms=[]
    # Fixed blocks from absolute capture frame zero; no per-block DC removal:
    # a low-frequency tutor signal must not be accidentally subtracted.
    for a in range(0,limit-width+1,width):
        b=x[a:a+width]
        rms.append(float(np.sqrt(np.mean(b*b))))
    above=[v>=threshold for v in rms]
    eligible=math.ceil(start/width)
    uncertainty=cal["uncertainty_ms"]+block_ms+1000/rate
    cutoff=first_audio=None; bleed=None; quiet_ms=None; reason=None
    if mode=="ttfa":
        if any(above[max(0,eligible-math.ceil(30/block_ms)):eligible]):
            reason="tutor_audio_precedes_turn_end"
        need=math.ceil(10/block_ms)
        for j in range(eligible,len(above)-need+1):
            if all(above[j:j+need]):
                first_audio=j*width;break
        if first_audio is None:reason=reason or "no_sustained_audio"
    else:
        # Require tutor present immediately before accepted VAD, in 50 ms window.
        prior=above[max(0,eligible-math.ceil(50/block_ms)):eligible]
        if not prior or not prior[-1]:reason="no_confirmed_pre_cut_tutor_signal"
        else:
            need=math.ceil(spec["silence_duration_ms"]/block_ms)
            monitor=math.ceil(spec["bleed_monitor_ms"]/block_ms)
            for j in range(eligible,len(above)-need+1):
                if not any(above[j:j+need]):
                    cutoff=j*width
                    k=j
                    while k<len(above) and not above[k]:k+=1
                    quiet_ms=(k-j)*block_ms
                    if len(above)<j+need+monitor:
                        reason="insufficient_post_cut_observation"
                    else:
                        # Inspect the entire supplied post-cut interval.
                        bleed=any(above[j+need:])
                    break
            if cutoff is None:reason="no_sustained_silence"
    target=first_audio if mode=="ttfa" else cutoff
    estimate=(target-start)*1000/rate if target is not None else None
    onset=None
    if mode=="cutoff" and spec.get("physical_onset_ms") is not None:
        if spec["physical_onset_ms"]>start_ms:raise ValueError("physical onset after accepted VAD")
        f=event_frame(cal,spec["physical_onset_ms"],rate)
        if f<0 or f>start:raise ValueError("invalid physical onset frame")
        if target is not None:onset=(target-f)*1000/rate
    reviewed=spec.get("source")=="physical" and spec.get("measurement_source") in ("loopback","validated_output_timestamp") and all(spec[k] is True for k in
        ("isolation_reviewed","threshold_reviewed","capture_consent","acoustic_output","echo_reviewed","reviewed"))
    if not reviewed:reason=reason or "not_reviewed_physical_capture"
    if np.any(np.abs(x)>=32767/32768):reason=reason or "clipped_capture"
    verified=reason is None and estimate is not None
    return {"source":spec.get("source"),"measurement_source":spec.get("measurement_source"),"mode":mode,"verified":verified,"reason":reason,
            "candidate_ms":estimate,"measured_ms":estimate if verified else None,
            "physical_onset_to_silence_ms":onset if verified else None,
            "first_audio_frame":first_audio,"first_silent_frame":cutoff,"event_frame":start,
            "silence_duration_ms":quiet_ms,"late_bleed":bleed,"uncertainty_ms":uncertainty,
            "calibration":cal,"threshold_rms":threshold,"observation_end_frame":limit,
            "note":"Offline analysis; requires external validation of signal isolation, acoustic output, event markers and consent."}


def read_wav(path):
    with wave.open(str(path),"rb") as f:
        if f.getnchannels()!=1 or f.getsampwidth()!=2 or f.getcomptype()!="NONE":
            raise ValueError("expected isolated mono PCM16")
        rate=f.getframerate();n=f.getnframes();data=f.readframes(n)
    if len(data)!=2*n:raise ValueError("truncated capture")
    return np.frombuffer(data,dtype="<i2").astype(float)/32768,rate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("private_capture",type=Path);p.add_argument("private_spec",type=Path)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();x,r=read_wav(a.private_capture)
    spec=json.loads(a.private_spec.read_text(encoding="utf-8-sig"))
    result=analyze(x,r,spec)
    result.update(capture_sha256=hashlib.sha256(a.private_capture.read_bytes()).hexdigest(),
                  spec_sha256=hashlib.sha256(a.private_spec.read_bytes()).hexdigest(),
                  candidate_sha=spec.get("candidate_sha"),attempt_id=spec.get("attempt_id"),session=spec.get("session"),turn=spec.get("turn"))
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return 0 if result["verified"] else 2


if __name__=="__main__":raise SystemExit(main())
