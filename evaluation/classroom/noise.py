"""Deterministic *extended* noise matrix. Does not replace official bench.mix."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import wave

import numpy as np

RATE = 16000
SEED = 42
LEVELS = (20, 10, 5, 0)
KINDS = ("fan", "typing", "classroom", "echo", "competing_voice", "overlap")
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_pcm(path):
    with wave.open(str(path), "rb") as f:
        if (f.getnchannels(),f.getsampwidth(),f.getframerate(),f.getcomptype())!=(1,2,RATE,"NONE"):
            raise ValueError("expected uncompressed mono PCM16 16kHz")
        count=f.getnframes()
        data=f.readframes(count)
    if count==0 or len(data)!=2*count:
        raise ValueError("empty/truncated WAV")
    arr=np.frombuffer(data,dtype="<i2").astype(np.float64)
    if np.any((arr==-32768)|(arr==32767)) or np.linalg.norm(arr)<1:
        raise ValueError("input is clipped or silent")
    return arr


def mix(speech, noise, snr_db, offset):
    speech=np.asarray(speech,dtype=np.float64)
    if speech.ndim!=1 or not len(speech) or not np.isfinite(speech).all() or np.linalg.norm(speech)<1:
        raise ValueError("invalid speech array")
    if snr_db is None:
        n=np.zeros_like(speech)
    else:
        noise=np.asarray(noise,dtype=np.float64)
        if snr_db not in LEVELS or noise.ndim!=1 or not len(noise) or not np.isfinite(noise).all() or type(offset) is not int or not 0<=offset<len(noise):
            raise ValueError("invalid noise/level/offset")
        n=np.take(noise,np.arange(len(speech))+offset,mode="wrap")
        n=n-n.mean()
        if np.linalg.norm(n)<1:
            raise ValueError("silent noise after DC removal")
        n*=np.linalg.norm(speech)/(10**(snr_db/20)*np.linalg.norm(n))
    y=speech+n
    peak=float(np.max(np.abs(y)))
    if not math.isfinite(peak) or peak<=0:
        raise ValueError("silent/nonfinite mixture")
    gain=30000/peak
    # Match official convention: whole-clip energy, shared mix gain, rounded PCM.
    pcm=np.rint(y*gain).astype("<i2")
    reference=np.rint(speech*gain).astype(np.int64)
    residual=pcm.astype(np.int64)-reference
    # Quantization residual includes noise and rounding; no independent measured SNR.
    # Reference can exceed PCM16 in destructive interference, retain int64.
    den=float(np.dot(residual.astype(float),residual.astype(float)))
    num=float(np.dot(reference.astype(float),reference.astype(float)))
    pre=None if snr_db is None else float(10*np.log10(np.sum(speech**2)/np.sum(n**2)))
    post=None if den<=0 or num<=0 else float(10*np.log10(num/den))
    return pcm, {"pre_quantization_snr_db":pre,"post_quantization_estimated_snr_db":post,
                 "gain":gain,"duration_s":len(speech)/RATE,
                 "clipped_samples":int(np.count_nonzero((pcm==-32768)|(pcm==32767))),
                 "reference_out_of_pcm16_samples":int(np.count_nonzero((reference<-32768)|(reference>32767)))}


def offset_for(clip_id, noise_kind, n_samples):
    # Stable keyed seed: independent of iteration order, reused for all SNRs/arms.
    key=hashlib.sha256(f"{SEED}:{clip_id}:{noise_kind}".encode()).digest()
    return int.from_bytes(key[:8],"big") % n_samples


def wav_write(path, data):
    with wave.open(str(path),"wb") as f:
        f.setparams((1,2,RATE,0,"NONE","NONE"))
        f.writeframes(data.tobytes())


def prepare(spec, output):
    """Input spec and output paths are private. Reuse same WAV for every arm."""
    if not isinstance(spec,dict) or spec.get("source") not in ("synthetic","consented_recording"):
        raise ValueError("source must be explicitly declared")
    clips=spec.get("clips"); noises=spec.get("noises")
    if not isinstance(clips,list) or not clips or not isinstance(noises,dict) or set(noises)!=set(KINDS):
        raise ValueError("require clean clips and all six labelled noise sources")
    def item(entry):
        if not isinstance(entry,dict) or not isinstance(entry.get("path"),str) or not entry["path"]:
            raise ValueError("missing input path")
        if spec["source"]=="consented_recording" and (not isinstance(entry.get("consent_scope"),str) or not entry["consent_scope"].strip()):
            raise ValueError("recording permission required")
        path=Path(entry["path"])
        return read_pcm(path),sha_bytes(path.read_bytes())
    prepared=[]
    ids=set()
    noise_data={kind:item(noises[kind]) for kind in KINDS}
    for clip in clips:
        if not isinstance(clip,dict) or not isinstance(clip.get("clip_id"),str) or not SAFE.fullmatch(clip["clip_id"]) or clip["clip_id"] in ids:
            raise ValueError("invalid/duplicate clip ID")
        if clip.get("lang") not in ("hi-IN","mr-IN","en-IN","synthetic"):
            raise ValueError("invalid language")
        ids.add(clip["clip_id"]); samples,clean_hash=item(clip)
        if not isinstance(clip.get("device_route"),str) or not clip["device_route"].strip():
            raise ValueError("device route required")
        cases=[("clean",None,None,0,None)]
        for kind in KINDS:
            n,h=noise_data[kind]; off=offset_for(clip["clip_id"],kind,len(n))
            cases.extend((kind,l,n,off,h) for l in LEVELS)
        for kind,level,n,off,noise_hash in cases:
            pcm,metrics=mix(samples,n,level,off)
            case_id=f'{clip["clip_id"]}__{kind}__{level if level is not None else "clean"}'
            row={"case_id":case_id,"clip_id":clip["clip_id"],"kind":kind,"snr_db":level,
                 "noise_offset_samples":off if level is not None else None,
                 "clean_sha256":clean_hash,"noise_sha256":noise_hash,
                 "paired_arms_same_pcm":True,"sample_rate":RATE,"lang":clip["lang"],
                 "device_route":clip["device_route"],"file":case_id+".wav",**metrics}
            prepared.append((row,pcm))
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    for row,pcm in prepared:
        dest=output/row["file"]; wav_write(dest,pcm)
        row["wav_sha256"]=sha_bytes(dest.read_bytes())
    result={"version":1,"seed":SEED,"source":spec["source"],"official_suite":False,
            "limitations":"Synthetic noise labels are not real classroom recordings; SNR estimated from known separate inputs. Official 10 dB corpus still uses evaluation.dataset/bench exactly.",
            "cases":[r for r,_ in prepared]}
    (output/"manifest.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("private_spec",type=Path);p.add_argument("new_private_output",type=Path)
    a=p.parse_args()
    result=prepare(json.loads(a.private_spec.read_text(encoding="utf-8-sig")),a.new_private_output)
    print(f"Prepared {len(result['cases'])} paired cases; source={result['source']}; no live recognition metrics.")


if __name__=="__main__":
    main()
