"""Integrated-candidate smoke test using actual Core Session exports.

All counts are synthetic fixtures, never live measurements. Must run in
a Core+Evidence checkout; no network/provider credentials required.
"""
from pathlib import Path
from evaluation.attempt_import import core_snapshot_ledger, join_attempts
from evaluation.token_eval import aggregate, compare, read_workload, template


def main():
    from session import Session
    workload, sha = read_workload(Path(__file__).with_name("token_workload.example.json"))
    arm = template(workload, sha, "optimized")
    arm.update(provider="gemini", model="fixture-model", hardware_id="synthetic",
               settings_hash="fixture", rubric_id="fixture", source="synthetic")
    a, b = Session(), Session()
    for state in (a, b):
        state.evaluation_mode = "optimized"
    a.start_turn(1)
    a.ledger_route(1, "question", local_bypass=False)
    for i, status in enumerate(("error", "cancelled", "timeout", "ok")):
        attempt = a.begin_attempt(1, "gemini", "fixture-model", retry=i > 0)
        a.finish_attempt(1, attempt, status, {"input_tokens": 8} if i == 0 else
                         {"input_tokens": 10, "output_tokens": 4, "total_tokens": 16,
                          "cached_tokens": 2, "reasoning_tokens": 2})
    a.finish_ledger(1, "ok")
    b.start_turn(1)
    b.ledger_route(1, "repeat", local_bypass=True)
    b.finish_ledger(1, "ok")
    b.start_turn(2)
    b.ledger_route(2, "question", local_bypass=False)
    b.begin_attempt(2, "gemini", "fixture-model", retry=False)
    mapping = []
    for i, (state, turn, route, complete) in enumerate(
            ((a, 1, "question", True), (b, 1, "repeat", True), (b, 2, "question", False))):
        arm["turns"][i].update(route=route, status="ok" if complete else "pending")
        mapping.append(dict(workload_id=arm["turns"][i]["id"], session_id=state.id,
                            turn_id=turn, complete=complete))
    snapshots = [a.snapshot(), b.snapshot()]
    flat = core_snapshot_ledger(arm, mapping, snapshots)
    output, report = join_attempts(workload, sha, arm, mapping, flat)
    totals = aggregate(output, workload, sha)
    assert len(flat) == 4 and [x["status"] for x in flat] == ["error","cancelled","timeout","ok"]
    assert len(output["turns"][0]["attempts"]) == 4
    assert output["turns"][1]["attempts"] == []
    assert output["turns"][2]["attempts"] is None
    assert totals["retry_calls"] == 3 and totals["cancelled_calls"] == 1
    assert totals["usage"]["total_tokens"]["known_sum"] == 48  # no subcount double sum
    assert totals["usage"]["total_tokens"]["complete_total"] is None
    assert not report["same_model_comparison_ready"]
    # Actual Core model-changing callback/attempt path, separately diagnosed.
    a.start_turn(3)
    a.ledger_route(3, "question", local_bypass=False)
    attempt = a.begin_attempt(3, "sarvam", "fallback-fixture", retry=True)
    a.finish_attempt(3, attempt, "ok", {"total_tokens": 5})
    a.finish_ledger(3, "ok")
    arm["turns"][3].update(route="question", status="ok")
    mapping.append(dict(workload_id=arm["turns"][3]["id"], session_id=a.id, turn_id=3, complete=True))
    flat = core_snapshot_ledger(arm, mapping, [a.snapshot(), b.snapshot()])
    _, report = join_attempts(workload, sha, arm, mapping, flat)
    assert not report["same_model"] and len(report["provider_model_breakdown_observed_only"]) == 2
    baseline = dict(output, arm="baseline", model="different-fixture")
    try:
        compare(workload, sha, baseline, output)
    except ValueError as exc:
        assert "metadata differ" in str(exc)
    else:
        raise AssertionError("Mismatched models must not be compared")
    print("PASS: actual Core Session exports, session scoping, statuses, missing usage, "
          "verified bypass, inflight log, fallback and cross-model rejection (synthetic only)")


if __name__ == "__main__":
    main()
