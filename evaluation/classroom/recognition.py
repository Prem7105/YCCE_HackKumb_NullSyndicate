"""Paired raw/corrected STT diagnostics on exact mixed-WAV hashes.

Not a replacement for the official 25-term scorer. NFC/casefold and
whitespace normalization; punctuation is preserved (documented convention).
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata


def norm(text):
    if not isinstance(text,str):raise ValueError("transcript must be text")
    return " ".join(unicodedata.normalize("NFC",text).casefold().split())


def distance(a,b):
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):
            row.append(min(prev[j]+1,row[j-1]+1,prev[j-1]+(x!=y)))
        prev=row
    return prev[-1]


def term_found(term,text):
    # Unicode word boundaries prevent 'node' matching 'anode'.
    return bool(re.search(r"(?<!\w)"+re.escape(norm(term))+r"(?!\w)",text))


def paired_score(cases, observations, arms):
    if not isinstance(cases,list) or not isinstance(observations,list) or not isinstance(arms,list) or len(arms)<2 or any(not isinstance(a,str) or not a for a in arms) or len(set(arms))!=len(arms):
        raise ValueError("expected cases, observations, unique named arms")
    expected={}
    for c in cases:
        if not isinstance(c,dict) or not isinstance(c.get("case_id"),str) or not c["case_id"] or c["case_id"] in expected or not isinstance(c.get("wav_sha256"),str) or not re.fullmatch("[0-9a-f]{64}",c["wav_sha256"]):
            raise ValueError("invalid case identity/hash")
        if not norm(c.get("reference")) or not isinstance(c.get("terms"),list) or any(not norm(t) for t in c["terms"]):
            raise ValueError("invalid reference/terms")
        expected[c["case_id"]]=c
    indexed={}
    for o in observations:
        if not isinstance(o,dict) or not isinstance(o.get("case_id"),str) or not isinstance(o.get("arm"),str):
            raise ValueError("invalid observation")
        k=(o["case_id"],o["arm"])
        if k in indexed or k[0] not in expected or k[1] not in arms:
            raise ValueError("duplicate/unknown observation")
        indexed[k]=o
    out=[]
    for arm in arms:
        status=Counter();metrics={stage:Counter() for stage in ("raw","corrected")}
        for cid,c in expected.items():
            o=indexed.get((cid,arm));ref=norm(c["reference"]);terms=c["terms"]
            if o is None:status["missing"]+=1;continue
            if o.get("wav_sha256")!=c["wav_sha256"]:status["hash_mismatch"]+=1;continue
            if o.get("outcome")!="ok":
                result=o.get("outcome")
                status[result if result in ("timeout","error","cancelled") else "invalid"]+=1;continue
            status["ok"]+=1
            for stage in metrics:
                m=metrics[stage];value=o.get(stage+"_transcript")
                if value is None:m["missing_transcript"]+=1;continue
                if not isinstance(value,str):m["invalid_transcript"]+=1;continue
                text=norm(value);m["observations"]+=1
                m["word_errors"]+=distance(ref.split(),text.split())
                m["reference_words"]+=len(ref.split())
                # Character metric includes single normalized spaces, Unicode codepoints.
                m["character_errors"]+=distance(ref,text)
                m["reference_characters"]+=len(ref)
                m["term_hits"]+=sum(term_found(t,text) for t in terms)
                m["reviewed_terms"]+=len(terms)
        summary={}
        for stage,m in metrics.items():
            summary[stage]={**{k:m[k] for k in ("observations","missing_transcript","invalid_transcript","word_errors","reference_words","character_errors","reference_characters","term_hits","reviewed_terms")},
                            "wer":m["word_errors"]/m["reference_words"] if m["reference_words"] else None,
                            "cer":m["character_errors"]/m["reference_characters"] if m["reference_characters"] else None,
                            "term_recall":m["term_hits"]/m["reviewed_terms"] if m["reviewed_terms"] else None}
        out.append({"arm":arm,"planned_cases":len(cases),"outcomes":dict(status),"metrics":summary})
    complete_pairs=sum(all((o:=indexed.get((cid,a))) is not None and o.get("wav_sha256")==c["wav_sha256"] and o.get("outcome")=="ok" and isinstance(o.get("raw_transcript"),str) for a in arms) for cid,c in expected.items())
    return {"planned_pairs":len(cases),"complete_raw_pairs":complete_pairs,"arms":out,
            "note":"Descriptive per-arm metrics include observed transcripts only; failure/missing counts retained. Do not infer paired improvement from unequal observed subsets."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("private_cases");p.add_argument("private_observations");p.add_argument("--arms",nargs="+",required=True);p.add_argument("--output")
    a=p.parse_args()
    def load(path):return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    r=paired_score(load(a.private_cases),load(a.private_observations),a.arms)
    text=json.dumps(r,indent=2,allow_nan=False)
    if a.output:Path(a.output).write_text(text+"\n",encoding="utf-8")
    else:print(text)


if __name__=="__main__":main()
