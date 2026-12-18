"""Independent rubric for reviewed retrieval observations and private text cases.

Evaluator sense labels are not product card IDs. A private, reviewed mapping
and source registry are needed before making correctness/source claims.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import urlsplit

LANGUAGES = {"en-IN", "hi-IN", "mr-IN"}
DOMAINS = {"circuits", "graph", "calculus", "signals", "complexity", "algebra", "probability", "ml"}


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def pair(domain, sense):
    return (domain, sense) if isinstance(domain, str) and domain in DOMAINS and nonempty(sense) else None


def validate_manifest(manifest):
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or not isinstance(manifest.get("cases"), list):
        raise ValueError("invalid manifest")
    seen, queries, pairs = set(), set(), defaultdict(list)
    for row in manifest["cases"]:
        if not isinstance(row, dict):
            raise ValueError("invalid case")
        cid, query, lang = (row.get(k) for k in ("case_id", "query", "language"))
        if not nonempty(cid) or cid in seen or not nonempty(query) or len(query)>1024 or query in queries:
            raise ValueError("missing or duplicate case/query")
        queries.add(query); seen.add(cid)
        if not isinstance(lang,str) or lang not in LANGUAGES or row.get("split") not in ("development","held_out"):
            raise ValueError("invalid language/split")
        if row.get("kind") not in ("contrast","ambiguous","romanized","synthetic"):
            raise ValueError("invalid case kind")
        status = row.get("expected_status")
        choices = row.get("expected_choices")
        if not isinstance(choices, list):
            raise ValueError("missing choices")
        if status == "resolved":
            if not pair(row.get("expected_domain"), row.get("expected_sense")) or choices:
                raise ValueError("invalid resolved expectation")
        elif status == "clarify":
            if row.get("expected_domain") is not None or row.get("expected_sense") is not None:
                raise ValueError("invalid clarify expectation")
            opts = [pair(*x) if isinstance(x,list) and len(x)==2 else None for x in choices]
            if not 2<=len(opts)<=3 or None in opts or len(set(opts))!=len(opts):
                raise ValueError("invalid expected options")
        elif status == "miss":
            if choices or row.get("expected_domain") is not None or row.get("expected_sense") is not None:
                raise ValueError("invalid miss")
        else:
            raise ValueError("invalid expected status")
        if row["kind"]=="contrast":
            if status!="resolved" or not nonempty(row.get("pair_id")):
                raise ValueError("invalid contrast")
            pairs[row["pair_id"]].append(row)
    for group in pairs.values():
        senses = {(r["expected_domain"],r["expected_sense"]) for r in group}
        if len(group)!=6 or len(senses)!=2 or len({r["split"] for r in group})!=1:
            raise ValueError("contrast pair must have two senses in one split")
        for s in senses:
            if {r["language"] for r in group if (r["expected_domain"],r["expected_sense"])==s}!=LANGUAGES:
                raise ValueError("contrast pair lacks language forms")
    return {"total":len(seen),"pairs":len(pairs),"by_split":dict(Counter(r["split"] for r in manifest["cases"])),
            "by_kind":dict(Counter(r["kind"] for r in manifest["cases"])),
            "by_language":dict(Counter(r["language"] for r in manifest["cases"]))}


def source_url(value):
    if value is None:
        return True
    if not nonempty(value):
        return False
    try:
        u=urlsplit(value)
        return u.scheme=="https" and bool(u.hostname) and u.username is None and u.password is None
    except ValueError:
        return False


def response_errors(response):
    if not isinstance(response,dict):
        return ["missing_response"]
    errs=[]
    if type(response.get("v")) is not int or response["v"]!=1:
        errs.append("version")
    if response.get("method") not in ("lexical","hybrid","none") or not nonempty(response.get("corpus_version")):
        errs.append("method_or_corpus")
    status=response.get("status"); hits=response.get("hits"); choices=response.get("choices")
    if not isinstance(hits,list) or not isinstance(choices,list):
        return errs+["hits_or_choices"]
    for hit in hits:
        if not isinstance(hit,dict) or not all(nonempty(hit.get(k)) for k in ("card_id","source_id","source_label","text")):
            errs.append("hit_fields");continue
        if len(hit["text"])>480 or not source_url(hit.get("source_url")) or "source_url" not in hit:
            errs.append("hit_text_or_url")
        if pair(hit.get("domain"),hit.get("sense"))!=pair(response.get("domain"),response.get("sense")):
            errs.append("hit_sense_mismatch")
    if len({h["card_id"] for h in hits if isinstance(h,dict) and nonempty(h.get("card_id"))})!=len(hits):
        errs.append("duplicate_cards")
    opts=[]
    for option in choices:
        if not isinstance(option,dict) or not nonempty(option.get("label")) or not pair(option.get("domain"),option.get("sense")):
            errs.append("invalid_choice")
        else:
            opts.append(pair(option["domain"],option["sense"]))
    if len(set(opts))!=len(opts):
        errs.append("duplicate_choice")
    if status=="resolved":
        if not pair(response.get("domain"),response.get("sense")) or not 1<=len(hits)<=2 or choices:
            errs.append("resolved_shape")
    elif status=="clarify":
        if response.get("domain") is not None or response.get("sense") is not None or hits or not 2<=len(choices)<=3:
            errs.append("clarify_shape")
    elif status in ("miss","unavailable"):
        if hits or choices or response.get("domain") is not None or response.get("sense") is not None:
            errs.append("miss_shape")
    else:
        errs.append("status")
    return errs


def verified_source(hit, reviewed):
    # Compare all provenance and text; an otherwise plausible URL isn't proof.
    entry=reviewed.get(hit["card_id"])
    if not isinstance(entry,dict) or entry.get("reviewed") is not True:
        return None
    return all(k in entry and hit.get(k)==entry[k] for k in
               ("domain","sense","source_id","source_label","source_url","text"))


def score(manifest, observations, *, sense_map=None, reviewed_cards=None):
    """Use reviewed (domain, production_sense) -> evaluator_sense mappings.

    No identity mapping is assumed. Missing observations, mapping or review
    remain unverified. A resolved answer on an ambiguous request is a confident
    wrong answer for this rubric even if its chosen sense is plausible.
    """
    summary=validate_manifest(manifest)
    if not isinstance(observations,list):
        raise ValueError("observations must be a list")
    sense_map=sense_map or {}; reviewed_cards=reviewed_cards or {}
    known={r["case_id"] for r in manifest["cases"]}
    by_id={}
    for obs in observations:
        if not isinstance(obs,dict) or not nonempty(obs.get("case_id")) or obs["case_id"] not in known or obs["case_id"] in by_id:
            raise ValueError("unknown/duplicate observation")
        by_id[obs["case_id"]]=obs
    out=[]
    for case in manifest["cases"]:
        obs=by_id.get(case["case_id"])
        item={"case_id":case["case_id"],"split":case["split"],"language":case["language"],"kind":case["kind"],
              "outcome":"missing","correct_sense":None,"confident_wrong":None,"clarification_useful":None,
              "source_supported":None,"language_retained":None,"errors":[]}
        if obs is None:
            out.append(item);continue
        response=obs.get("response")
        if obs.get("outcome") in ("timeout","error","cancelled"):
            item["outcome"]=obs["outcome"];out.append(item);continue
        if obs.get("outcome")!="ok":
            item["outcome"]="invalid";item["errors"]=["unknown_observation_outcome"];out.append(item);continue
        errors=response_errors(response)
        if errors:
            item["outcome"]="invalid";item["errors"]=errors;out.append(item);continue
        item["outcome"]="ok"
        status=response["status"]; expected=case["expected_status"]
        if status=="resolved":
            actual=pair(response["domain"],response["sense"])
            mapped=sense_map.get(actual)
            if expected!="resolved" or response["domain"]!=case["expected_domain"]:
                item["correct_sense"]=False
            elif mapped is not None:
                item["correct_sense"]=mapped==case["expected_sense"]
            item["confident_wrong"]=None if item["correct_sense"] is None else not item["correct_sense"]
            checks=[verified_source(h,reviewed_cards) for h in response["hits"]]
            item["source_supported"]=False if False in checks else None if None in checks else True
        elif expected=="resolved":
            item["correct_sense"]=False
            item["confident_wrong"]=False
        else:
            item["confident_wrong"]=False
            if expected=="miss":
                item["correct_sense"]=status=="miss"
        if expected=="clarify":
            if status!="clarify":
                item["clarification_useful"]=False
            else:
                mapped_opts=[(c["domain"],sense_map.get(pair(c["domain"],c["sense"]))) for c in response["choices"]]
                if all(s is not None for _,s in mapped_opts):
                    item["clarification_useful"]=set(mapped_opts)==set(map(tuple,case["expected_choices"]))
        # Language requires an independent human review, not script heuristics.
        language=obs.get("reviewed_reply_language")
        if isinstance(language,str) and language in LANGUAGES:
            item["language_retained"]=language==case["language"]
        out.append(item)
    def aggregate(rows):
        result={"planned":len(rows),"outcomes":dict(Counter(r["outcome"] for r in rows))}
        for field in ("correct_sense","confident_wrong","clarification_useful","source_supported","language_retained"):
            counts=Counter(r[field] for r in rows)
            result[field]={"true":counts[True],"false":counts[False],"unverified":counts[None],
                           "reviewed_denominator":counts[True]+counts[False]}
        return result
    return {"manifest":summary,"overall":aggregate(out),
            "by_split":{s:aggregate([r for r in out if r["split"]==s]) for s in sorted({r["split"] for r in out})},
            "by_language":{l:aggregate([r for r in out if r["language"]==l]) for l in sorted(LANGUAGES)},
            "cases":out}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest")
    p.add_argument("--observations")
    p.add_argument("--review-registry",help="private JSON with reviewed mapping and card records")
    p.add_argument("--output")
    a=p.parse_args()
    m=load(a.manifest)
    if a.observations:
        registry=load(a.review_registry) if a.review_registry else {}
        mappings={}
        for row in registry.get("sense_map",[]):
            key=pair(row["domain"],row["production_sense"])
            if key is None or key in mappings or not nonempty(row.get("evaluator_sense")) or row.get("reviewed") is not True:
                raise ValueError("invalid or duplicate reviewed mapping")
            mappings[key]=row["evaluator_sense"]
        cards={}
        for row in registry.get("cards",[]):
            if not nonempty(row.get("card_id")) or row["card_id"] in cards:
                raise ValueError("invalid or duplicate card")
            cards[row["card_id"]]=row
        report=score(m,load(a.observations),sense_map=mappings,reviewed_cards=cards)
    else:
        report=validate_manifest(m)
    data=json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)
    if a.output: Path(a.output).write_text(data+"\n",encoding="utf-8")
    else: print(data)


if __name__=="__main__":
    main()
