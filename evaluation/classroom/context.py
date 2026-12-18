"""Read-only oracle for v1 topic snapshots and observed browser state.

The harness supplies captured checkpoints, not generated app behavior.
Expected values come from an independent scenario; never derive them from
the observed snapshot being judged. No snapshot or effect is presumed.
"""
import hashlib
import json
from .meaning import DOMAINS, LANGUAGES, nonempty


def code_identity(scene):
    if (not isinstance(scene,dict) or scene.get("type")!="code"
            or not isinstance(scene.get("lines"),list) or not scene["lines"]
            or len(scene["lines"])>24 or any(not isinstance(x,str) or len(x)>180 for x in scene["lines"])
            or not any(x.strip() for x in scene["lines"])):
        return None
    return hashlib.sha256(json.dumps(scene["lines"],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def snapshot_errors(s):
    if not isinstance(s,dict) or s.get("kind")!="snapshot" or not isinstance(s.get("state"),dict):
        return ["missing_snapshot"]
    a=s["state"]; c=a.get("context")
    if not isinstance(c,dict):
        return ["missing_context"]
    errors=[]
    if not nonempty(s.get("session")) or s.get("session")!=a.get("session") or type(s.get("turn")) is not int or s.get("turn")!=a.get("turn") or s["turn"]<0:
        errors.append("snapshot_identity")
    for obj in (a,c):
        if type(obj.get("revision")) is not int or obj["revision"]<0:
            errors.append("invalid_revision")
    if type(c.get("v")) is not int or c["v"]!=1 or c.get("language") not in tuple(LANGUAGES):
        errors.append("invalid_context_version_language")
    threads=c.get("threads"); ids=[]
    if not isinstance(threads,list) or len(threads)>6:
        errors.append("thread_shape")
    else:
        for t in threads:
            if not isinstance(t,dict) or not nonempty(t.get("id")) or not t["id"].isascii() or len(t["id"])>80 or not nonempty(t.get("label")) or len(t["label"])>80 or (t.get("domain") is not None and t["domain"] not in tuple(DOMAINS)):
                errors.append("invalid_thread")
            else:
                ids.append(t["id"])
        if len(set(ids))!=len(ids) or (c.get("active_id") is not None and c["active_id"] not in ids):
            errors.append("active_or_duplicate_thread")
    sources=c.get("sources")
    if not isinstance(sources,list) or len(sources)>2:
        errors.append("source_shape")
    else:
        from .meaning import source_url
        for src in sources:
            if not isinstance(src,dict) or not nonempty(src.get("source_id")) or not nonempty(src.get("source_label")) or "source_url" not in src or not source_url(src["source_url"]):
                errors.append("invalid_source")
    # Restrict context extension to public v1 keys; base state has other fields.
    if set(c)-{"v","revision","active_id","language","threads","sources"}:
        errors.append("unexpected_context_fields")
    if isinstance(threads,list):
        if any(isinstance(t,dict) and set(t)-{"id","label","domain"} for t in threads):
            errors.append("unexpected_thread_fields")
    if isinstance(sources,list):
        if any(isinstance(t,dict) and set(t)-{"source_id","source_label","source_url"} for t in sources):
            errors.append("unexpected_source_fields")
    scene=a.get("visible")
    if isinstance(scene,dict) and scene.get("type")=="code":
        line=scene.get("line")
        if code_identity(scene) is None or (line is not None and (type(line) is not int or not 1<=line<=len(scene["lines"]))):
            errors.append("invalid_code_scene")
    return errors


def semantic_state(s):
    a=s["state"]; c=a["context"]
    # Revision may advance on a benign reissue; compare semantics, not counters.
    return {"turn":s["turn"],"active_id":c.get("active_id"),"language":c.get("language"),
            "threads":c.get("threads"),"sources":c.get("sources"),"visible":a.get("visible"),
            "viva":a.get("viva"),"notes":a.get("notes"),"completed":a.get("completed"),
            "interrupted":a.get("interrupted"),"terms_revision":a.get("terms_revision"),
            "keyterms":a.get("keyterms")}


def check_step(case, observation):
    """Check one before/after event, optional peer snapshot and observed effects.

    Required expectation keys: operation/session. For accepted switches use
    expected_active_id, expected_language and (when known) expected_scene.
    For preserved fields, use `preserve` names from semantic_state.
    Expected code identity is derived from the independent expected scene.
    """
    if not isinstance(case,dict) or not isinstance(observation,dict):
        return {"status":"unverified","failures":["missing_case_or_observation"],"unverified":[]}
    op=case.get("operation"); before=observation.get("before"); after=observation.get("after")
    failures=[]; missing=[]
    if op=="disconnect":
        if observation.get("after") is not None:
            failures.append("snapshot_after_disconnect")
        for field,expected in (("ui_active_id",None),("ui_threads",[])):
            if field not in observation: missing.append(field)
            elif observation[field]!=expected: failures.append(field)
        return finish(failures,missing)
    for name,s in (("before",before),("after",after)):
        if s is None:
            missing.append(name)
        else:
            failures += [name+":"+x for x in snapshot_errors(s)]
    if failures or missing:
        return finish(failures,missing)
    b=semantic_state(before); a=semantic_state(after)
    bs=before["state"]; as_=after["state"]
    if before["session"]!=case.get("session") or after["session"]!=case.get("session"):
        failures.append("session_mismatch")
    if after["turn"]<before["turn"] or as_["revision"]<bs["revision"] or as_["context"]["revision"]<bs["context"]["revision"]:
        failures.append("regressed_snapshot")
    if op=="select":
        if a["turn"]!=b["turn"] or as_["revision"]<=bs["revision"] or as_["context"]["revision"]<=bs["context"]["revision"]:
            failures.append("select_revision_or_turn")
        if case.get("expected_active_id") not in [t["id"] for t in b["threads"]]:
            failures.append("select_not_existing_thread")
        effects=observation.get("effects")
        if not isinstance(effects,dict):
            missing.append("switch_audio_effects")
        else:
            for k in ("speech_turns_allocated","audio_replays","synthetic_receipts"):
                if k not in effects: missing.append(k)
                elif type(effects[k]) is not int or effects[k]!=0: failures.append(k)
    elif op in ("stale","busy","wrong_session","late_result","stale_ack"):
        if a!=b: failures.append("rejected_event_mutated_state")
        expected_error={"stale":"context_stale","busy":"context_busy"}.get(op)
        if expected_error:
            err=observation.get("error")
            if err is None: missing.append("error")
            elif not isinstance(err,dict) or err.get("code")!=expected_error or err.get("fatal") is not False or err.get("session")!=case["session"]:
                failures.append("wrong_error")
        if op=="wrong_session":
            if "error" not in observation: missing.append("wrong_session_response_evidence")
            elif observation["error"] is not None: failures.append("wrong_session_not_dropped")
        if observation.get("ui_after") is None: missing.append("ui_after")
        elif observation["ui_after"]!=b["active_id"]: failures.append("optimistic_or_stale_ui")
    elif op=="language":
        if a["active_id"]!=b["active_id"]: failures.append("language_changed_topic")
    elif op=="reset":
        if a["threads"] or a["active_id"] is not None or a["sources"]:
            failures.append("reset_context_not_empty")
    elif op not in ("voice_turn","observe"):
        failures.append("unknown_operation")
    for key,field in (("expected_active_id","active_id"),("expected_language","language"),("expected_viva","viva"),
                      ("expected_notes","notes"),("expected_scene","visible")):
        if key in case:
            if field in ("visible","viva","notes") and field not in as_: missing.append(field)
            elif a[field]!=case[key]: failures.append(key)
    for field in case.get("preserve",[]):
        if field not in b: failures.append("unknown_preserve_field")
        elif field not in ("turn","active_id","language","threads","sources") and (field not in bs or field not in as_): missing.append(field)
        elif a[field]!=b[field]: failures.append("changed:"+field)
    if "expected_code" in case:
        expected=case["expected_code"]; scene=a["visible"]
        ref=code_identity(expected)
        if ref is None or code_identity(scene)!=ref:
            failures.append("code_identity")
        elif scene.get("line")!=expected.get("line"):
            failures.append("code_line_reference")
    if "peer_before" in observation or "peer_after" in observation or case.get("require_peer"):
        p0=observation.get("peer_before"); p1=observation.get("peer_after")
        if p0 is None or p1 is None: missing.append("peer_snapshots")
        elif snapshot_errors(p0) or snapshot_errors(p1) or p0["session"]==case["session"] or p0["session"]!=p1["session"] or semantic_state(p0)!=semantic_state(p1):
            failures.append("cross_session_mutation")
    return finish(failures,missing)


def finish(failures,missing):
    return {"status":"fail" if failures else "unverified" if missing else "pass",
            "failures":failures,"unverified":missing}
