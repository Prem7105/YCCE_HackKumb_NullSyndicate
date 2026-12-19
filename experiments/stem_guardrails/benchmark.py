"""CPU-only gate timings. Excludes shared router.classify, ASR, RAG, providers and TTS."""
import argparse
import asyncio
import json
import math
import random
import subprocess
import sys
import time
import tracemalloc

clock = time.perf_counter_ns
N = 10000


def stats(samples):
    a = sorted(samples)
    return [round(a[math.ceil(len(a)*p)-1]/1e6, 6) for p in (.50, .95, .99, 1)]


def unique(rows):
    pool = [r for r in rows if r.language == "en" and r.group == "stem"]
    templates = ("Find the current in a {} ohm resistor at 10 volts",
                 "Who won match number {} last season",
                 "Compute {} squared", "Show me the news for day {}",
                 "If a bridge is {} metres long how does it expand",
                 "Explain sample variance with {} observations")
    return [(pool[0], templates[i % len(templates)].format(i+1)) for i in range(N)]


def bench(fn, inputs):
    samples = []
    cpu, start = time.process_time_ns(), clock()
    for state, intent in inputs:
        t = clock()
        fn(state, intent)
        samples.append(clock()-t)
    wall = clock() - start
    return {"n": len(samples), "ms": stats(samples), "wall_ms": round(wall/1e6, 2),
            "cpu_ms": round((time.process_time_ns()-cpu)/1e6, 2)}


async def loop_probe(fn, inputs):
    # A ready callback competes with one gate invocation per event-loop turn.
    loop = asyncio.get_running_loop()
    lag = []
    for state, intent in inputs:
        t = clock()
        loop.call_soon(lambda then=t: lag.append(clock()-then))
        fn(state, intent)
        await asyncio.sleep(0)
    return stats(lag)


def run(version, probe):
    from .evaluation import cases, prepare
    rows = list(cases())
    inputs = [prepare(r) for r in rows]
    if version == "screen":
        import stem_scope
        rng = random.Random(2402)
        gate = stem_scope.screen
        # screen can replace mixed text, so use a fresh prepared turn each time.
        workload = [prepare(r) for r in rng.choices(rows, k=N)]
        for pair in inputs:
            gate(*pair)
        return {"enabled": stem_scope.V2, "screen": bench(gate, workload)}
    start = clock()
    if version == "baseline":
        from stem_scope import allowed as gate
    else:
        from .classifier import decide as gate
    loaded = clock()
    gate(*inputs[0])
    first = clock()
    if probe:
        return [loaded-start, first-loaded]
    cold = [json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", __spec__.name, version, "--probe"])) for _ in range(12)]
    result = {"cold_import_ms": stats([c[0] for c in cold]),
              "cold_first_ms": stats([c[1] for c in cold])}
    for pair in inputs:
        gate(*pair)
    rng = random.Random(2402)
    repeated = rng.choices(inputs, k=N)
    result["repeated"] = bench(gate, repeated)
    result["unique"] = bench(gate, [prepare(r, q) for r, q in unique(rows)])
    for key, subset in [("deterministic", [p for r,p in zip(rows, inputs) if r.context == "-"]),
                        ("context", [p for r,p in zip(rows, inputs) if r.context != "-"])]:
        result[key] = bench(gate, rng.choices(subset, k=N))
    stress = ("z"*1024, "ignore "*146, "ab "*341, "अ"*1024, "a "*510, "कृपया "*170,
              " "*1000+"news?", "A "*500+"explain a poem", " "*1000+"hi")
    result["stress"] = bench(gate, [prepare(rows[0], q) for q in stress]*100)
    result["loop_idle_ms"] = asyncio.run(loop_probe(lambda *_: None, repeated[:2000]))
    result["loop_gate_ms"] = asyncio.run(loop_probe(gate, repeated[:2000]))
    tracemalloc.start()
    for state, intent in repeated:
        gate(state, intent)
    result["traced_current_peak_bytes"] = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=("baseline", "v2", "screen"))
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.version, args.probe)))
