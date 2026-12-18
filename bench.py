"""Offline ED-02 evidence tools; no provider or microphone measurements are made here."""
import argparse
import csv
import json
import math
import re
import unicodedata
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
IDS = {f"{i:02}" for i in range(1, 21)}
SEED = 42


def load_suite(path=ROOT / "suite.tsv"):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    terms = [norm(t) for row in rows for t in row["terms"].split(";")]
    if (len(rows) != 20 or {r["id"] for r in rows} != IDS
            or sum(r["lang"] == "hi" for r in rows) != 10
            or sum(r["lang"] == "mr" for r in rows) != 10
            or len(terms) != 25 or len(set(terms)) != 25 or "  " in terms):
        raise ValueError("Expected 20 unique IDs, 10 questions per language, 25 distinct terms")
    return rows


def norm(x):
    return " " + " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", x).casefold())) + " "


suite = load_suite()


def read(path):
    with wave.open(str(path), "rb") as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, 16000):
            raise ValueError("Expected mono PCM16 at 16 kHz")
        data = f.readframes(f.getnframes())
        if len(data) != f.getnframes() * 2:
            raise ValueError("Truncated WAV")
        x = np.frombuffer(data, dtype="<i2").astype(float)
    if not len(x) or np.std(x) < 1:
        raise ValueError("Empty or silent input")
    return x - x.mean()


def mix_arrays(speech, noise, rng):
    offset = int(rng.integers(len(noise)))
    n = np.take(noise, np.arange(len(speech)) + offset, mode="wrap")
    n = n - n.mean()
    if np.linalg.norm(n) < 1 or np.linalg.norm(speech) < 1:
        raise ValueError("Silent noise or speech segment")
    n *= np.linalg.norm(speech) / (math.sqrt(10) * np.linalg.norm(n))
    y = speech + n
    peak = np.max(np.abs(y))
    if peak <= 0:
        raise ValueError("Silent mixed signal")
    return np.rint(y * 30000 / peak).astype("<i2"), offset, float(10 * np.log10(np.sum(speech**2) / np.sum(n**2)))


def mix(clean=Path("clean"), noise_path=Path("noise.wav"), output=Path("mixed")):
    clean, output = Path(clean), Path(output)
    noise = read(noise_path)
    rng = np.random.default_rng(SEED)
    # Validate every input and prepare all clips before writing any output.
    prepared = []
    for q in suite:
        name = q["id"] + ".wav"
        data, offset, snr = mix_arrays(read(clean / name), noise, rng)
        prepared.append((name, data, offset, snr))
    if output.exists() and any((output / x[0]).exists() for x in prepared):
        raise FileExistsError("Mixed output already exists; choose a new --output directory")
    output.mkdir(parents=True, exist_ok=True)
    for name, data, offset, snr in prepared:
        with wave.open(str(output / name), "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            f.writeframes(data.tobytes())
        print(f"{name}: seed={SEED} offset={offset} pre-rounding SNR={snr:.6f} dB")


def latency(value, label):
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"Invalid {label}; expected nonnegative finite milliseconds or null")
    return value


def count(value, label):
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid {label}; expected nonnegative integer or null")
    return value


def percentiles(values):
    if not values:
        return None, None
    return [float(x) for x in np.percentile(values, [50, 95], method="linear")]


def score(rows, interruptions=None, *, source="unspecified"):
    """Summarize supplied observations. A computed pass is not independent verification."""
    if not isinstance(rows, list) or len(rows) != 20 or {r["id"] for r in rows} != IDS:
        raise ValueError("Need all 20 unique IDs")
    by_id = {r["id"]: r for r in rows}
    recall = {}
    for mode in ("off", "on"):
        hits = covered = 0
        missing = []
        for q in suite:
            raw = by_id[q["id"]].get(mode)
            if raw is None or raw == "":
                missing.append(q["id"])
                continue
            if not isinstance(raw, str):
                raise ValueError(f"{q['id']} {mode}: transcript must be text or null")
            for term in q["terms"].split(";"):
                covered += 1
                hits += int(norm(term) in norm(raw))
        recall[mode] = {"hits": hits, "denominator": 25, "covered_terms": covered,
                        "percent": hits * 4 if covered == 25 else None, "missing_ids": missing}
    recall["delta_pp"] = (recall["on"]["percent"] - recall["off"]["percent"]
                          if all(recall[m]["percent"] is not None for m in ("off", "on")) else None)
    times, missing, failures = [], [], []
    for r in rows:
        status = r.get("status", "ok")
        if status not in ("ok", "pending", "timeout", "error"):
            raise ValueError("Unknown trial status")
        t = latency(r.get("ttfa_ms"), "ttfa_ms")
        if status in ("timeout", "error"):
            failures.append(r["id"])
        if t is None or status != "ok":
            missing.append(r["id"])
        else:
            times.append(t)
    p50, p95 = percentiles(times)
    ttfa_gate = "fail" if failures or (len(times) == 20 and (p50 >= 900 or p95 >= 1500)) else ("pass" if len(times) == 20 else "pending")
    cuts = []
    stale = [count(r.get("stale_frames"), "stale_frames") for r in rows]
    for r in rows:
        t = latency(r.get("cut_ms"), "cut_ms")
        if t is not None:
            cuts.append({"attempt_id": "row-" + r["id"], "cut_ms": t,
                         "stale_frames": r.get("stale_frames"), "status": "ok"})
    if interruptions is not None:
        if not isinstance(interruptions, list):
            raise ValueError("Interruptions must be an array")
        # Separate manifest is authoritative; legacy per-row cuts must be empty to avoid double counting.
        if cuts:
            raise ValueError("Use either legacy row cuts or the complete interruption log, not both")
        cuts = interruptions
    seen = set()
    measured_cuts, cut_stale = [], []
    failed_cut = False
    missing_cut = False
    for attempt in cuts:
        aid = attempt.get("attempt_id")
        if not isinstance(aid, str) or not aid or aid in seen:
            raise ValueError("Unique interruption attempt_id required")
        seen.add(aid)
        status = attempt.get("status", "ok")
        if status not in ("ok", "pending", "timeout", "error"):
            raise ValueError("Unknown interruption status")
        t = latency(attempt.get("cut_ms"), "cut_ms")
        s = count(attempt.get("stale_frames"), "stale_frames")
        if interruptions is not None:
            cut_stale.append(s)
        failed_cut |= status in ("timeout", "error") or (t is not None and t >= 300) or (s is not None and s > 0)
        missing_cut |= status != "ok" or t is None or s is None
        if t is not None and status == "ok":
            measured_cuts.append(t)
    stale_known = [v for v in stale + cut_stale if v is not None]
    failed_cut |= any(v > 0 for v in stale_known)
    cut_gate = ("fail" if failed_cut else "pass" if cuts and not missing_cut
                and all(v is not None for v in stale) else "pending")
    return {"source": source, "measurement_warning": "Scores supplied rows only; confirm actual calibrated playback independently.",
            "recall": recall, "ttfa": {"n": len(times), "expected": 20, "p50_ms": p50, "p95_ms": p95,
            "missing_ids": missing, "failures": failures, "gate": ttfa_gate},
            "interruptions": {"attempts": len(cuts), "measured": len(measured_cuts), "worst_ms": max(measured_cuts, default=None),
            "known_stale_frames": sum(stale_known) if stale_known else None,
            "unknown_stale_observations": sum(v is None for v in stale + cut_stale), "gate": cut_gate}}


def template():
    return [dict(id=q["id"], off=None, on=None, ttfa_ms=None, cut_ms=None,
                 stale_frames=None, status="pending") for q in suite]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    m = sub.add_parser("mix")
    m.add_argument("--clean", type=Path, default=Path("clean"))
    m.add_argument("--noise", type=Path, default=Path("noise.wav"))
    m.add_argument("--output", type=Path, default=Path("mixed"))
    sub.add_parser("template")
    s = sub.add_parser("score")
    s.add_argument("results", type=Path)
    s.add_argument("--interruptions", type=Path)
    s.add_argument("--source", choices=("synthetic", "live", "unspecified"), default="unspecified")
    args = p.parse_args()
    if args.command == "mix":
        mix(args.clean, args.noise, args.output)
    elif args.command == "template":
        print(json.dumps(template(), indent=2))
    else:
        rows = json.loads(args.results.read_text(encoding="utf-8-sig"))
        attempts = json.loads(args.interruptions.read_text(encoding="utf-8-sig")) if args.interruptions else None
        result = score(rows, attempts, source=args.source)
        print(json.dumps(result, indent=2))
        if any(result[k]["gate"] == "fail" for k in ("ttfa", "interruptions")):
            return 1
        if any(result[k]["gate"] == "pending" for k in ("ttfa", "interruptions")) or result["recall"]["delta_pp"] is None:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
