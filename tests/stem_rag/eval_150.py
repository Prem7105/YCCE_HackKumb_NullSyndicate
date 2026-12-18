"""Reproducible 150-case evaluation and comparative benchmark runner for stem_rag.

Usage (from repository root):
    python -m tests.stem_rag.eval_150
    python -m tests.stem_rag.eval_150 --mode all --repeats 20 --json path/to/out.json
    python -m tests.stem_rag.eval_150 --mode lexical --fixture path/to/retrieval.json

Dataset provenance:
    tests/stem_rag/eval_150_cases.json contains strictly synthetic developer-authored
    cases grounded in the reviewed corpus (stem-v1-c9c2675b1d12). Independent judge
    datasets, suite.tsv, private recordings, and held-out evaluations stay outside Git.
    Real dense/hybrid numbers are reported ONLY when AAROH_E5_DIR holds checksum-verified
    intfloat/multilingual-e5-small ONNX assets and optional runtime packages are installed.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from stem_rag import _hit, dense, lexical, retrieve, schema, warmup

DEFAULT_CASES_PATH = Path(__file__).with_name("eval_150_cases.json")
EXPECTED_RESPONSE_KEYS = {
    "v", "status", "domain", "sense", "hits", "choices", "method", "corpus_version",
}
EXPECTED_HIT_KEYS = {
    "card_id", "domain", "sense", "text", "source_id", "source_label", "source_url",
}
DENSE_THRESHOLD = 0.80
DENSE_MARGIN = 0.03


def _deny_network(*args, **kwargs):
    raise AssertionError("network access detected during offline retrieval")


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return round(ordered[idx], 4)


def _rss_mb() -> tuple[float | None, str]:
    try:
        import psutil  # type: ignore[import-not-found]
        return round(psutil.Process().memory_info().rss / (1024 * 1024), 3), "psutil_rss_mb"
    except ImportError:
        return None, "psutil_unavailable"


def _gpu_memory_status() -> str:
    if shutil.which("nvidia-smi"):
        try:
            proc = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=5, check=True,
            )
            return f"cuda_present: {proc.stdout.strip()} (stem_rag uses CPUExecutionProvider)"
        except Exception as exc:
            return f"nvidia_smi_error: {type(exc).__name__}"
    return "N/A (no CUDA/nvidia-smi; dense.py uses ONNX Runtime CPUExecutionProvider)"


def _normalize_target(target):
    return set(target) if isinstance(target, list) else target


def _cold_start_subprocess(mode: str, e5_dir: str | None) -> dict:
    repo_root = str(Path(__file__).resolve().parents[2])
    script = (
        "import json, os, sys, time; "
        f"sys.path.insert(0, {repo_root!r}); "
        f"os.environ['AAROH_RAG_MODE'] = {mode!r}; "
        + (f"os.environ['AAROH_E5_DIR'] = {e5_dir!r}; " if e5_dir else "os.environ.pop('AAROH_E5_DIR', None); ")
        + "t0 = time.perf_counter_ns(); "
        "from stem_rag import retrieve, warmup; "
        "t1 = time.perf_counter_ns(); "
        "w = warmup(); "
        "t2 = time.perf_counter_ns(); "
        "r = retrieve({'v':1,'query':'What is a node?','language':'en-IN','domain_hint':None,'explicit_domain':None,'recent_concepts':[],'limit':2}); "
        "t3 = time.perf_counter_ns(); "
        "print(json.dumps({'import_ms': round((t1-t0)/1e6,3), 'warmup_ms': round((t2-t1)/1e6,3), "
        "'first_retrieve_ms': round((t3-t2)/1e6,3), 'warmup_method': w['method'], "
        "'corpus_version': w['corpus_version'], 'first_status': r['status']}))"
    )
    proc = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, text=True, check=True, timeout=120)
    return json.loads(proc.stdout.strip())


def _real_e5_availability() -> tuple[bool, str]:
    missing = [m for m in ("numpy", "onnxruntime", "tokenizers") if not importlib.util.find_spec(m)]
    if missing:
        return False, f"missing optional packages: {', '.join(missing)}"
    e5_dir = os.getenv("AAROH_E5_DIR")
    if not e5_dir:
        return False, "AAROH_E5_DIR is not set"
    root = Path(e5_dir).expanduser()
    for rel in ("onnx/model.onnx", "onnx/tokenizer.json"):
        if not (root / rel).is_file():
            return False, f"missing local asset: {rel} under AAROH_E5_DIR"
    return True, ""


def _evaluate_retrieve_suite(
    cases: list[dict],
    *,
    rag_mode: str,
    e5_dir: str | None,
    reviewed_cards: dict[str, dict],
    unreviewed_ids: set[str],
    pair_to_id: dict[tuple[str, str], str],
    expected_version: str,
    repeats: int,
    override_case_mode: bool = False,
) -> dict:
    rss_before, rss_source = _rss_mb()

    if e5_dir is None:
        os.environ.pop("AAROH_E5_DIR", None)

    records = []
    leakage = source_errors = key_errors = version_errors = len_errors = label_errors = 0
    methods = Counter()
    with (
        patch.object(socket, "create_connection", side_effect=_deny_network),
        patch.object(socket, "socket", side_effect=_deny_network),
        patch.object(socket, "getaddrinfo", side_effect=_deny_network),
        patch.object(urllib.request, "urlopen", side_effect=_deny_network),
    ):
        tracemalloc.start()
        for case in cases:
            case_mode = case.get("mode", "lexical")
            effective_mode = rag_mode if (override_case_mode or case_mode == "lexical") else case_mode
            os.environ["AAROH_RAG_MODE"] = effective_mode
            if e5_dir is not None:
                os.environ["AAROH_E5_DIR"] = e5_dir
            else:
                os.environ.pop("AAROH_E5_DIR", None)
            res = retrieve(case["request"])
            methods[res["method"]] += 1

            if set(res.keys()) != EXPECTED_RESPONSE_KEYS or res["v"] != 1:
                key_errors += 1
            if res["corpus_version"] != expected_version:
                version_errors += 1
            for h in res["hits"]:
                if h["card_id"] in unreviewed_ids or h["card_id"] not in reviewed_cards:
                    leakage += 1
                if set(h.keys()) != EXPECTED_HIT_KEYS:
                    key_errors += 1
                if len(h["text"]) > schema.MAX_HIT_TEXT_CHARS:
                    len_errors += 1
                card = reviewed_cards.get(h["card_id"])
                if not card or not all(h[k] == card[k] for k in ("source_id", "source_label", "source_url")):
                    source_errors += 1
            for ch in res["choices"]:
                cid = pair_to_id.get((ch["domain"], ch["sense"]))
                if cid is None or cid in unreviewed_ids:
                    leakage += 1
                if case["request"]["language"] != "en-IN" and not any("\u0900" <= ch_c <= "\u097f" for ch_c in ch["label"]):
                    label_errors += 1

            exp_status = case["expected_status"]
            exp_target = _normalize_target(case["expected_target"])
            hit_ids = [h["card_id"] for h in res["hits"]]
            choice_ids = {pair_to_id.get((c["domain"], c["sense"])) for c in res["choices"]}
            recall2_hit = False
            if exp_status == "resolved":
                ok = res["status"] == "resolved" and len(hit_ids) in (1, 2) and hit_ids[0] == exp_target and not res["choices"]
                recall2_hit = res["status"] == "resolved" and exp_target in hit_ids[:2]
            elif exp_status == "clarify":
                ok = (
                    res["status"] == "clarify" and not hit_ids
                    and res["domain"] is None and res["sense"] is None
                    and choice_ids == exp_target and len(res["choices"]) == len(exp_target)
                )
            else:
                ok = (
                    res["status"] == exp_status and not hit_ids and not res["choices"]
                    and res["domain"] is None and res["sense"] is None
                    and (exp_status != "unavailable" or res["method"] == "none")
                )
            if "expect_first" in case and res["status"] == "clarify":
                first_id = pair_to_id.get((res["choices"][0]["domain"], res["choices"][0]["sense"])) if res["choices"] else None
                ok = ok and first_id == case["expect_first"]

            records.append({
                "id": case["id"],
                "domain": case.get("domain", case.get("pair", case.get("category", "other"))),
                "lang_bucket": case.get("lang_bucket", case["request"]["language"]),
                "expected_status": exp_status,
                "expected_target": case["expected_target"],
                "got_status": res["status"],
                "got_hits": hit_ids,
                "got_choices": sorted(c for c in choice_ids if c),
                "method": res["method"],
                "ok": ok,
                "recall2_hit": recall2_hit,
            })

        _, peak_py_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        # Measure warm latency and CPU outside tracemalloc so allocations are not skewed.
        bench_cases = [c for c in cases if override_case_mode or c.get("mode", "lexical") == "lexical"]
        os.environ["AAROH_RAG_MODE"] = rag_mode
        if e5_dir is not None:
            os.environ["AAROH_E5_DIR"] = e5_dir
        else:
            os.environ.pop("AAROH_E5_DIR", None)
        for c in bench_cases:
            retrieve(c["request"])
        times_ms: list[float] = []
        cpu_start = time.process_time()
        for _ in range(repeats):
            for c in bench_cases:
                t0 = time.perf_counter_ns()
                retrieve(c["request"])
                times_ms.append((time.perf_counter_ns() - t0) / 1e6)
        cpu_elapsed_ms = (time.process_time() - cpu_start) * 1000.0

    rss_after, _ = _rss_mb()

    res_exp = [r for r in records if r["expected_status"] == "resolved"]
    clar_exp = [r for r in records if r["expected_status"] == "clarify"]
    miss_exp = [r for r in records if r["expected_status"] == "miss"]
    unavail_exp = [r for r in records if r["expected_status"] == "unavailable"]
    nonres_exp = clar_exp + miss_exp + unavail_exp
    pred_miss = [r for r in records if r["got_status"] == "miss"]
    pred_res = [r for r in records if r["got_status"] == "resolved"]

    top1 = sum(r["ok"] for r in res_exp)
    recall2 = sum(r["recall2_hit"] for r in res_exp)
    wrong_card_res = sum(1 for r in res_exp if r["got_status"] == "resolved" and not r["ok"])
    fcr = sum(1 for r in nonres_exp if r["got_status"] == "resolved")
    clar_ok = sum(r["ok"] for r in clar_exp)
    tp_miss = sum(r["ok"] for r in miss_exp)
    unavail_ok = sum(r["ok"] for r in unavail_exp)

    by_lang = defaultdict(list)
    by_domain = defaultdict(list)
    for r in records:
        by_lang[r["lang_bucket"]].append(r["ok"])
        by_domain[r["domain"]].append(r["ok"])

    return {
        "total_cases": len(records),
        "exact_match": f"{sum(r['ok'] for r in records)}/{len(records)}",
        "exact_match_pct": round(100.0 * sum(r["ok"] for r in records) / len(records), 2) if records else 0.0,
        "top1_accuracy": f"{top1}/{len(res_exp)}",
        "top1_accuracy_pct": round(100.0 * top1 / len(res_exp), 2) if res_exp else None,
        "recall_at_2": f"{recall2}/{len(res_exp)}",
        "recall_at_2_pct": round(100.0 * recall2 / len(res_exp), 2) if res_exp else None,
        "wrong_card_resolved": wrong_card_res,
        "false_confident_resolutions": f"{fcr}/{len(nonres_exp)}",
        "clarification_accuracy": f"{clar_ok}/{len(clar_exp)}",
        "unknown_rejection_recall": f"{tp_miss}/{len(miss_exp)}",
        "miss_precision": f"{tp_miss}/{len(pred_miss)}",
        "unavailable_exact": f"{unavail_ok}/{len(unavail_exp)}",
        "source_attribution_correct": f"{len(pred_res) - source_errors}/{len(pred_res)}",
        "methods_seen": dict(methods),
        "errors": {
            "unreviewed_leakage": leakage,
            "contract_key_errors": key_errors,
            "version_errors": version_errors,
            "hit_length_errors": len_errors,
            "source_errors": source_errors,
            "non_devanagari_choice_labels": label_errors,
        },
        "by_language": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_lang.items())},
        "by_domain": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_domain.items())},
        "latency": {
            "warm_calls": len(times_ms),
            "p50_ms": _percentile(times_ms, 0.50),
            "p95_ms": _percentile(times_ms, 0.95),
            "p99_ms": _percentile(times_ms, 0.99),
            "max_ms": round(max(times_ms), 4) if times_ms else None,
        },
        "resources": {
            "cpu_total_ms": round(cpu_elapsed_ms, 3),
            "cpu_avg_per_call_ms": round(cpu_elapsed_ms / len(times_ms), 4) if times_ms else None,
            "rss_before_mb": rss_before,
            "rss_after_mb": rss_after,
            "rss_source": rss_source,
            "python_tracemalloc_peak_kb": round(peak_py_bytes / 1024.0, 2),
            "gpu_memory": _gpu_memory_status(),
        },
        "failures": [r for r in records if not r["ok"]],
    }


def _evaluate_dense_only(cases: list[dict], repeats: int) -> dict:
    ready, reason = _real_e5_availability()
    if not ready:
        return {
            "status": "unavailable",
            "reason": reason,
            "note": "Real intfloat/multilingual-e5-small metrics are not fabricated when assets/runtime are absent.",
            "gpu_memory": _gpu_memory_status(),
        }
    version, entries = lexical.corpus()
    with patch.dict(os.environ, AAROH_RAG_MODE="hybrid"):
        if not dense.warmup(version, entries):
            return {
                "status": "unavailable",
                "reason": "dense.warmup() failed (missing/stale .npz index or checksum mismatch)",
                "gpu_memory": _gpu_memory_status(),
            }
    rss_before, rss_source = _rss_mb()
    tracemalloc.start()
    resolved_cases = [c for c in cases if c["expected_status"] == "resolved" and c.get("mode", "lexical") == "lexical"]
    miss_cases = [c for c in cases if c["expected_status"] == "miss" and c.get("mode", "lexical") == "lexical"]
    clar_cases = [c for c in cases if c["expected_status"] == "clarify" and c.get("mode", "lexical") == "lexical"]
    top1 = recall2 = guarded_ok = fcr = wrong_guarded = 0
    times_ms: list[float] = []
    with (
        patch.object(socket, "create_connection", side_effect=_deny_network),
        patch.object(socket, "socket", side_effect=_deny_network),
        patch.object(socket, "getaddrinfo", side_effect=_deny_network),
    ):
        for c in resolved_cases + miss_cases + clar_cases:
            t0 = time.perf_counter_ns()
            scores = dense.similarities(c["request"]["query"], version)
            times_ms.append((time.perf_counter_ns() - t0) / 1e6)
            assert scores is not None
            ranked = sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
            best_id, best_score = ranked[0]
            second_score = ranked[1][1] if len(ranked) > 1 else -1.0
            confident = best_score >= DENSE_THRESHOLD and (best_score - second_score) >= DENSE_MARGIN
            if c["expected_status"] == "resolved":
                top1 += int(best_id == c["expected_target"])
                recall2 += int(c["expected_target"] in [cid for cid, _ in ranked[:2]])
                if confident:
                    if best_id == c["expected_target"]:
                        guarded_ok += 1
                    else:
                        wrong_guarded += 1
            elif confident:
                fcr += 1
        cpu_start = time.process_time()
        warm_times = []
        sample_queries = [c["request"]["query"] for c in (resolved_cases + miss_cases)]
        for _ in range(max(1, min(repeats, 5))):
            for q in sample_queries:
                t0 = time.perf_counter_ns()
                dense.similarities(q, version)
                warm_times.append((time.perf_counter_ns() - t0) / 1e6)
        cpu_elapsed_ms = (time.process_time() - cpu_start) * 1000.0
    _, peak_py_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after, _ = _rss_mb()
    return {
        "status": "measured",
        "model": f"intfloat/multilingual-e5-small@{dense.REVISION}",
        "top1_raw": f"{top1}/{len(resolved_cases)}",
        "recall_at_2_raw": f"{recall2}/{len(resolved_cases)}",
        "guarded_top1": f"{guarded_ok}/{len(resolved_cases)}",
        "wrong_card_guarded": wrong_guarded,
        "false_confident_resolutions_guarded": f"{fcr}/{len(miss_cases) + len(clar_cases)}",
        "guard_params": {"min_cosine": DENSE_THRESHOLD, "min_margin": DENSE_MARGIN},
        "latency": {
            "warm_calls": len(warm_times),
            "p50_ms": _percentile(warm_times, 0.50),
            "p95_ms": _percentile(warm_times, 0.95),
            "p99_ms": _percentile(warm_times, 0.99),
            "max_ms": round(max(warm_times), 4) if warm_times else None,
        },
        "resources": {
            "cpu_total_ms": round(cpu_elapsed_ms, 3),
            "rss_before_mb": rss_before,
            "rss_after_mb": rss_after,
            "rss_source": rss_source,
            "python_tracemalloc_peak_kb": round(peak_py_bytes / 1024.0, 2),
            "gpu_memory": _gpu_memory_status(),
        },
    }


def _run_reliability_checks() -> dict:
    checks: dict[str, str] = {}
    base_req = {
        "v": 1, "query": "node", "language": "en-IN",
        "domain_hint": None, "explicit_domain": None, "recent_concepts": [], "limit": 2,
    }
    # 1. Default mode is off and invalid modes fail closed
    os.environ.pop("AAROH_RAG_MODE", None)
    off_res = retrieve(base_req)
    with patch.dict(os.environ, AAROH_RAG_MODE="invalid"):
        inv_res = retrieve(base_req)
    checks["default_off_and_invalid_mode"] = (
        "PASS" if off_res["status"] == "unavailable" and inv_res["status"] == "unavailable" else "FAIL"
    )
    # 2. Missing and corrupt model assets degrade safely to lexical
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "onnx").mkdir()
        (root / "onnx" / "model.onnx").write_bytes(b"corrupt")
        (root / "onnx" / "tokenizer.json").write_bytes(b"corrupt")
        with (
            patch.dict(os.environ, AAROH_RAG_MODE="hybrid", AAROH_E5_DIR=tmp),
            patch.object(dense, "_index", None),
        ):
            w = warmup()
            r_hyb = retrieve({**base_req, "query": "graph node"})
        with patch.dict(os.environ, AAROH_RAG_MODE="lexical"):
            r_lex = retrieve({**base_req, "query": "graph node"})
        checks["corrupt_assets_fallback"] = "PASS" if w["method"] == "lexical" and r_hyb == r_lex else "FAIL"
    # 3. Invalid index version (requires numpy)
    if importlib.util.find_spec("numpy"):
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            p = dense.index_path(Path(tmp), schema.corpus_version())
            ids = [c["card_id"] for c in schema.load_cards()]
            vecs = np.zeros((len(ids), dense._WIDTH), dtype=np.float32)
            vecs[:, 0] = 1.0
            np.savez(p, key="wrong-version-key", ids=ids, vectors=vecs)
            try:
                dense.read_vectors(p, tuple(ids))
                checks["invalid_index_version"] = "FAIL"
            except ValueError:
                checks["invalid_index_version"] = "PASS"
    else:
        checks["invalid_index_version"] = "SKIP (numpy unavailable)"
    # 4. Concurrent offline calls & mutation isolation
    with (
        patch.dict(os.environ, AAROH_RAG_MODE="lexical"),
        patch.object(socket, "create_connection", side_effect=_deny_network),
        patch.object(socket, "socket", side_effect=_deny_network),
        patch.object(socket, "getaddrinfo", side_effect=_deny_network),
    ):
        batch = [{**base_req, "explicit_domain": d} for d in ("graphs", "circuits", None, "ml")] * 40
        expected = [retrieve(x) for x in batch]
        with ThreadPoolExecutor(max_workers=8) as pool:
            actual = list(pool.map(retrieve, batch))
        actual[0]["hits"][0]["text"] = "MUTATED"
        checks["concurrent_offline_isolation"] = (
            "PASS" if actual[1:] == expected[1:] and retrieve(batch[0]) == expected[0] else "FAIL"
        )
    # 5. Timeout and cancellation safety
    started, release = threading.Event(), threading.Event()
    orig_analyze = lexical.analyze

    def delayed(query, entries, explicit):
        if query == "delayed node":
            started.set()
            release.wait(3)
        return orig_analyze(query, entries, explicit)

    async def exercise_timeout_cancel():
        with patch.dict(os.environ, AAROH_RAG_MODE="lexical"):
            t = asyncio.create_task(asyncio.to_thread(retrieve, {**base_req, "query": "delayed node"}))
            try:
                await asyncio.to_thread(started.wait, 2)
                try:
                    await asyncio.wait_for(asyncio.shield(t), timeout=0.05)
                    return False
                except asyncio.TimeoutError:
                    pass
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
                return retrieve({**base_req, "query": "graph node"})["sense"] == "vertex"
            finally:
                release.set()

    with patch.object(lexical, "analyze", side_effect=delayed):
        checks["timeout_and_cancellation"] = "PASS" if asyncio.run(exercise_timeout_cancel()) else "FAIL"
    # 6. Cross-session isolation
    with patch.dict(os.environ, AAROH_RAG_MODE="lexical"):
        a = retrieve({**base_req, "explicit_domain": "circuits", "recent_concepts": ["junction"]})
        b = retrieve({**base_req, "explicit_domain": "graph", "recent_concepts": ["vertex"]})
        c = retrieve({**base_req, "query": "in Marathi", "language": "mr-IN", "recent_concepts": []})
    checks["cross_session_isolation"] = (
        "PASS" if a["sense"] == "junction" and b["sense"] == "vertex" and c["status"] == "miss" else "FAIL"
    )
    # 7. Unreviewed cards excluded & unsafe URLs stripped
    unreviewed_ok = True
    with patch.dict(os.environ, AAROH_RAG_MODE="lexical"):
        for q in ("mutual inductance", "Laplace transform"):
            if retrieve({**base_req, "query": q})["status"] != "miss":
                unreviewed_ok = False
    checks["unreviewed_excluded"] = "PASS" if unreviewed_ok else "FAIL"
    sample_card = schema.load_cards()[0]
    urls_ok = (
        _hit(dict(sample_card, source_url="https://openstax.org/books/x"), "en-IN")["source_url"] is not None
        and _hit(dict(sample_card, source_url="http://openstax.org/books/x"), "en-IN")["source_url"] is None
        and _hit(dict(sample_card, source_url="https://evil.example/x"), "en-IN")["source_url"] is None
        and _hit(dict(sample_card, source_url="https://openstax.org:444/x"), "en-IN")["source_url"] is None
    )
    checks["source_url_sanitization"] = "PASS" if urls_ok else "FAIL"
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproducible stem_rag evaluation & comparative benchmark runner.")
    parser.add_argument(
        "--mode",
        choices=("all", "lexical", "dense", "hybrid", "hybrid_missing", "disambiguation", "reliability"),
        default="all",
    )
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument("--fixture", type=Path, default=None, help="Optional external retrieval.json fixture.")
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--json", type=Path, dest="json_out", default=None)
    args = parser.parse_args()

    payload = json.loads(args.cases.read_text(encoding="utf-8"))
    cases = list(payload["cases"])
    unseen_probes = list(payload.get("unseen_probes", []))
    disambig_cases = list(payload.get("disambiguation_cases", []))
    expected_version = payload["corpus_version"]
    actual_version = schema.corpus_version()
    if actual_version != expected_version:
        print(f"Corpus version mismatch: actual={actual_version} expected={expected_version}", file=sys.stderr)
        return 1

    if args.fixture:
        fx = json.loads(args.fixture.read_text(encoding="utf-8"))
        cases.append({
            "id": "FX01", "domain": "fixture", "lang_bucket": fx["request"]["language"],
            "request": fx["request"], "mode": "lexical", "expected_status": "resolved",
            "expected_target": f"{fx['response']['domain']}.{fx['response']['sense']}.v1", "note": "external fixture",
        })

    all_cards = {c["card_id"]: c for c in schema.load_cards(include_ineligible=True)}
    reviewed_cards = {c["card_id"]: c for c in schema.load_cards(include_ineligible=False)}
    unreviewed_ids = set(all_cards) - set(reviewed_cards)
    pair_to_id = {(c["domain"], c["sense"]): c["card_id"] for c in reviewed_cards.values()}

    orig_mode = os.environ.get("AAROH_RAG_MODE")
    orig_e5 = os.environ.get("AAROH_E5_DIR")
    report: dict = {
        "corpus_version": actual_version,
        "provenance": payload.get("provenance", {}),
        "real_e5_ready": _real_e5_availability()[0],
        "real_e5_status": _real_e5_availability()[1] or "ready",
        "results": {},
    }
    try:
        modes = (
            ["lexical", "dense", "hybrid", "hybrid_missing", "disambiguation", "reliability"]
            if args.mode == "all" else [args.mode]
        )
        if "lexical" in modes:
            report["results"]["lexical_cold_start"] = _cold_start_subprocess("lexical", None)
            report["results"]["lexical_eval_150"] = _evaluate_retrieve_suite(
                cases, rag_mode="lexical", e5_dir=None, reviewed_cards=reviewed_cards,
                unreviewed_ids=unreviewed_ids, pair_to_id=pair_to_id,
                expected_version=expected_version, repeats=args.repeats,
            )
            if unseen_probes:
                report["results"]["lexical_unseen_probes"] = _evaluate_retrieve_suite(
                    unseen_probes, rag_mode="lexical", e5_dir=None, reviewed_cards=reviewed_cards,
                    unreviewed_ids=unreviewed_ids, pair_to_id=pair_to_id,
                    expected_version=expected_version, repeats=5, override_case_mode=True,
                )
        if "dense" in modes:
            report["results"]["dense_eval_150"] = _evaluate_dense_only(cases, args.repeats)
            if unseen_probes:
                report["results"]["dense_unseen_probes"] = _evaluate_dense_only(unseen_probes, 5)
        if "hybrid" in modes:
            ready, reason = _real_e5_availability()
            if ready:
                e5_dir = os.environ["AAROH_E5_DIR"]
                report["results"]["hybrid_cold_start"] = _cold_start_subprocess("hybrid", e5_dir)
                report["results"]["hybrid_eval_150"] = _evaluate_retrieve_suite(
                    cases, rag_mode="hybrid", e5_dir=e5_dir, reviewed_cards=reviewed_cards,
                    unreviewed_ids=unreviewed_ids, pair_to_id=pair_to_id,
                    expected_version=expected_version, repeats=args.repeats,
                )
                if unseen_probes:
                    report["results"]["hybrid_unseen_probes"] = _evaluate_retrieve_suite(
                        unseen_probes, rag_mode="hybrid", e5_dir=e5_dir, reviewed_cards=reviewed_cards,
                        unreviewed_ids=unreviewed_ids, pair_to_id=pair_to_id,
                        expected_version=expected_version, repeats=5, override_case_mode=True,
                    )
            else:
                report["results"]["hybrid_with_weights"] = {
                    "status": "unavailable",
                    "reason": reason,
                }
        if "hybrid_missing" in modes:
            with tempfile.TemporaryDirectory() as empty_dir:
                report["results"]["hybrid_missing_cold_start"] = _cold_start_subprocess("hybrid", empty_dir)
                report["results"]["hybrid_missing_eval_150"] = _evaluate_retrieve_suite(
                    cases, rag_mode="hybrid", e5_dir=empty_dir, reviewed_cards=reviewed_cards,
                    unreviewed_ids=unreviewed_ids, pair_to_id=pair_to_id,
                    expected_version=expected_version, repeats=args.repeats,
                )
        if "disambiguation" in modes and disambig_cases:
            report["results"]["disambiguation_lexical"] = _evaluate_retrieve_suite(
                disambig_cases, rag_mode="lexical", e5_dir=None, reviewed_cards=reviewed_cards,
                unreviewed_ids=unreviewed_ids, pair_to_id=pair_to_id,
                expected_version=expected_version, repeats=3, override_case_mode=True,
            )
        if "reliability" in modes:
            report["results"]["reliability"] = _run_reliability_checks()
    finally:
        if orig_mode is None:
            os.environ.pop("AAROH_RAG_MODE", None)
        else:
            os.environ["AAROH_RAG_MODE"] = orig_mode
        if orig_e5 is None:
            os.environ.pop("AAROH_E5_DIR", None)
        else:
            os.environ["AAROH_E5_DIR"] = orig_e5

    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json_out:
        args.json_out.write_text(rendered + "\n", encoding="utf-8")
        print(f"Wrote report: {args.json_out}")
    else:
        print(rendered)

    exit_code = 0
    lex = report["results"].get("lexical_eval_150")
    if lex and lex["failures"]:
        exit_code = 1
    dis = report["results"].get("disambiguation_lexical")
    if dis and dis["failures"]:
        exit_code = 1
    rel = report["results"].get("reliability")
    if rel and any(v == "FAIL" for v in rel.values()):
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
