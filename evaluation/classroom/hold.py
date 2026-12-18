"""Read-only assertions on observed classroom MessagePort and UI/worklet effects.

No worklet, VAD, or microphone is simulated by this oracle. The adapter must
capture counter deltas over an isolated interval; unknown counters never pass.
"""
OPS=("query","close","closed_input","press","release","duplicate_release","stale",
     "wrong_session","busy","timeout","reconnect","delayed_score","input_gap","fallback","lost_focus")
COUNTERS=("new_turns","mic_pcm_samples","pre_press_pcm_samples","speech_ends",
          "playback_cuts","rendered_tutor_samples","stale_rendered_samples")


def state_errors(s):
    if not isinstance(s,dict):return ["missing_state"]
    errors=[]
    if s.get("kind")!="classroom.state" or type(s.get("v")) is not int or s["v"]!=1:
        errors.append("invalid_kind_version")
    if not isinstance(s.get("session"),str) or not s["session"] or type(s.get("seq")) is not int or s["seq"]<0:
        errors.append("invalid_session_sequence")
    if s.get("mode") not in ("normal","hold") or type(s.get("held")) is not bool or s.get("status") not in ("ready","busy"):
        errors.append("invalid_mode")
    if s.get("mode")=="normal" and s.get("held") is not False:errors.append("normal_held")
    return errors


def check_hold(case,obs):
    if not isinstance(case,dict) or case.get("operation") not in OPS or not isinstance(obs,dict):
        return {"status":"unverified","failures":[],"unverified":["invalid_case_or_observation"]}
    op=case["operation"];fail=[];missing=[]
    before=obs.get("before");after=obs.get("after")
    for name,s in (("before",before),("after",after)):
        if s is None:
            if name=="before" and op in ("query","reconnect"):continue
            if name=="after" and op=="timeout":continue
            missing.append(name)
        else:fail.extend(name+":"+r for r in state_errors(s))
    # Return immediately for malformed state, avoiding fabricated metrics.
    if any(x.endswith(("missing_state","invalid_kind_version","invalid_session_sequence","invalid_mode","normal_held")) for x in fail):
        return finish(fail,missing)
    if before is not None and op!="reconnect" and before["session"]!=case.get("session"):
        fail.append("wrong_before_session")
    if after is not None and after["session"]!=case.get("session"):
        fail.append("wrong_after_session")
    if before is not None and after is not None and op!="reconnect":
        if after["seq"]<before["seq"]:fail.append("sequence_regressed")
    if op=="query" and after is not None:
        if after["seq"]!=0:fail.append("initial_query_sequence")
    if op in ("close","release","duplicate_release","closed_input","delayed_score","fallback","input_gap","lost_focus","reconnect"):
        if after is not None and (after["mode"]!="hold" or after["held"] is not False):
            fail.append("hold_not_closed")
    if op=="press" and after is not None and (after["mode"]!="hold" or after["held"] is not True or after["status"]!="ready"):
        fail.append("press_not_acknowledged")
    if op in ("stale","wrong_session","busy") and before is not None and after is not None:
        if (after["mode"],after["held"])!=(before["mode"],before["held"]):
            fail.append("rejected_command_mutated_mode")
        if op in ("stale","wrong_session") and after["seq"]!=before["seq"]:
            fail.append("rejected_command_advanced_seq")
        if op=="busy" and after["status"]!="busy":fail.append("missing_busy_ack")
    if op in ("close","press","release","busy","duplicate_release"):
        seq=case.get("request_seq")
        if type(seq) is not int:missing.append("request_seq")
        elif after is not None and after["seq"]!=seq:fail.append("wrong_ack_sequence")
        if before is not None and type(seq) is int and seq<=before["seq"]:fail.append("nonincreasing_request_sequence")
        if op=="release" and after is not None and after["status"]!="ready":fail.append("release_rejected")
    effects=obs.get("effects")
    if not isinstance(effects,dict):effects={}
    def count(k,expect=None):
        v=effects.get(k)
        if v is None:missing.append(k);return None
        if type(v) is not int or v<0:fail.append("invalid:"+k);return None
        if expect is not None and v!=expect:fail.append("unexpected:"+k)
        return v
    closed_ops=("close","closed_input","delayed_score","fallback","input_gap","lost_focus","reconnect","timeout","release","duplicate_release")
    if op in closed_ops:
        for key in ("new_turns","mic_pcm_samples","pre_press_pcm_samples","playback_cuts"):
            count(key,0)
        previously=case.get("open_turn_before")
        if type(previously) is not bool:
            missing.append("open_turn_before")
        else:
            count("speech_ends",1 if op in ("release","input_gap","lost_focus","timeout","fallback") and previously else 0)
    elif op=="press":
        count("pre_press_pcm_samples",0)
    elif op in ("stale","wrong_session") and before is not None and before["mode"]=="hold" and not before["held"]:
        for key in ("new_turns","mic_pcm_samples","pre_press_pcm_samples","speech_ends","playback_cuts"):
            count(key,0)
    count("stale_rendered_samples",0)
    if case.get("queued_tutor_audio") is True:
        rendered=count("rendered_tutor_samples")
        if rendered==0:fail.append("queued_tutor_audio_not_rendered")
    if op in ("timeout","reconnect","lost_focus"):
        for field,expected in (("input_connected",False),("ui_protected",False)):
            if field not in obs:missing.append(field)
            elif obs[field] is not expected:fail.append("unsafe:"+field)
    if op=="timeout":
        if "restart_required" not in obs:missing.append("restart_required")
        elif obs["restart_required"] is not True:fail.append("restart_not_required")
    if op=="release" and case.get("press_ack_pending") is True:
        for field in ("release_sent_immediately",):
            if field not in obs:missing.append(field)
            elif obs[field] is not True:fail.append("release_waited_for_press_ack")
    return finish(fail,missing)


def finish(fail,missing):
    return {"status":"fail" if fail else "unverified" if missing else "pass",
            "failures":fail,"unverified":missing}
