"""Real-time WebSocket replay for private ED-02 utterances.

Diagnostic network timings only. No fabricated browser playback receipts or
audible-output TTFA/cutoff values. Requires a running local Aaroh server.
"""
import argparse
import asyncio
import base64
import hashlib
import json
import time
import wave
from pathlib import Path
from urllib.parse import urlsplit

import bench

RATE = 16000
CHUNK_FRAMES = 320  # 20 ms, 640 bytes PCM16
MAX_WAV_SECONDS = 60


def read_pcm(path):
    bench.read(path)  # same WAV validation as mixer
    with wave.open(str(path), "rb") as f:
        if f.getnframes() > RATE * MAX_WAV_SECONDS:
            raise ValueError("Recording exceeds 60-second replay safety limit")
        return f.readframes(f.getnframes())


def local_endpoint(url):
    u = urlsplit(url)
    if (u.scheme not in ("ws", "wss") or u.hostname not in ("localhost", "127.0.0.1", "::1")
            or u.username or u.password or u.path != "/voice" or u.query or u.fragment):
        raise ValueError("Use the local Aaroh /voice WebSocket URL")
    return ("https" if u.scheme == "wss" else "http") + "://" + u.netloc


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normalize_terms(terms):
    if not isinstance(terms, list):
        raise ValueError("Glossary terms must be a list")
    seen = {}
    for term in terms:
        if not isinstance(term, str) or not term.strip() or len(term.strip()) > 64 or not term.isprintable():
            raise ValueError("Invalid glossary term")
        seen.setdefault(term.strip().casefold(), term.strip())
    if not 1 <= len(seen) <= 50:
        raise ValueError("Enabled topic glossary requires 1–50 distinct terms")
    return list(seen.values())


def load_workload(manifest_path, glossary_path, root):
    manifest_path, root = Path(manifest_path), Path(root).resolve()
    manifest_bytes = manifest_path.read_bytes()
    m = json.loads(manifest_bytes)
    if m.get("seed") != 42 or m.get("snr_db") != 10:
        raise ValueError("Expected seed-42, 10 dB manifest")
    clips = m.get("clips", [])
    if len(clips) != 20 or {c["id"] for c in clips} != bench.IDS:
        raise ValueError("Manifest must have all 20 unique trial IDs")
    glossary_bytes = Path(glossary_path).read_bytes()
    glossary = json.loads(glossary_bytes)
    if not isinstance(glossary, dict):
        raise ValueError("Expected a topic-to-terms glossary object")
    missing_topics = sorted({q["topic"] for q in bench.suite} - set(glossary))
    if missing_topics:
        raise ValueError("Glossary missing exact suite topic keys: " + ", ".join(missing_topics))
    by_id = {c["id"]: c for c in clips}
    jobs = []
    for q in bench.suite:
        c = by_id[q["id"]]
        if c.get("lang") != q["lang"] or c.get("topic") != q["topic"] or c.get("split") != "evaluation":
            raise ValueError(f'{q["id"]}: manifest metadata mismatch')
        if not isinstance(c.get("consent_scope"), str) or not c["consent_scope"].strip():
            raise ValueError(f'{q["id"]}: recording consent metadata required')
        expected_path = f'mixed/{q["id"]}.wav'
        if c.get("mixed_path") != expected_path:
            raise ValueError(f'{q["id"]}: unexpected mixed path')
        path = (root / expected_path).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Audio path escapes private root")
        if digest(path.read_bytes()) != c.get("mixed_sha256"):
            raise ValueError(f'{q["id"]}: mixed file checksum mismatch')
        order = ["off", "on"] if int(q["id"]) % 2 else ["on", "off"]
        if c.get("condition_order") != order:
            raise ValueError(f'{q["id"]}: paired order differs from frozen protocol')
        terms = normalize_terms(glossary[q["topic"]])
        pcm = read_pcm(path)
        for mode in order:
            jobs.append({"id": q["id"], "condition": mode, "pcm": pcm,
                         "terms": terms if mode == "on" else []})
    return jobs, {"manifest_sha256": digest(manifest_bytes), "glossary_sha256": digest(glossary_bytes),
                  "candidate_sha": m.get("candidate_sha")}


async def pace_pcm(ws, pcm, *, clock=time.monotonic, sleep=asyncio.sleep):
    """Send exactly the input bytes at 16 kHz PCM16, with no fabricated speech."""
    if not pcm or len(pcm) % 2:
        raise ValueError("Expected nonempty complete PCM16 samples")
    start = clock()
    for pos in range(0, len(pcm), CHUNK_FRAMES * 2):
        # Avoid sending a burst to catch up after a delayed write.
        chunk = pcm[pos:pos + CHUNK_FRAMES * 2]
        sent_at = clock()
        await ws.send(chunk)
        await sleep(max(0, len(chunk) / (RATE * 2) - (clock() - sent_at)))
    return (clock() - start) * 1000


class ReplayFailure(Exception):
    pass


async def phase_deadline(awaitable, timeout, phase):
    """A separate wall-clock deadline for each replay phase."""
    return await asyncio.wait_for(awaitable, timeout)


async def run_trial(ws, job, *, timeout=12, clock=time.monotonic, sleep=asyncio.sleep,
                    deadline=phase_deadline):
    """One fresh session/utterance; observations only, no playback acknowledgments."""
    result = {"id": job["id"], "condition": job["condition"], "status": "pending",
              "transcript": None, "detected": None, "speech_end_to_pcm_arrival_ms": None,
              "ttfa_ms": None, "cut_ms": None, "stale_frames": None,
              "ack_terms": None, "ack_revision": None, "ack_verified": False, "events": []}
    session = None
    ended = None
    started = clock()
    seen_pcm = None
    stale_packets = 0
    turn = 1
    phase = "ready"

    async def send(event, **fields):
        payload = {"event": event, **fields}
        if session is not None:
            payload["session"] = session
        await ws.send(json.dumps(payload))

    async def recv():
        nonlocal stale_packets
        raw = await ws.recv()
        if not isinstance(raw, str):
            raise ReplayFailure("unexpected binary server message")
        event = json.loads(raw)
        if not isinstance(event, dict) or not isinstance(event.get("kind"), str):
            raise ReplayFailure("invalid server event")
        kind = event["kind"]
        if session is not None and event.get("session") != session:
            stale_packets += 1
            return None
        if event.get("turn", turn) not in (None, 0, turn):
            stale_packets += 1
            return None
        result["events"].append({"kind": kind, "turn": event.get("turn"),
                                 "clause": event.get("clause"),
                                 "elapsed_ms": (clock() - started) * 1000})
        if kind == "error":
            raise ReplayFailure(str(event.get("code", "server_error"))[:100])
        return event

    async def until(kind):
        async def wait():
            while True:
                event = await recv()
                if event and event["kind"] == kind:
                    return event
        return await deadline(wait(), timeout, kind)

    async def consume():
        nonlocal seen_pcm
        while True:
            event = await recv()
            if event is None:
                continue
            if event["kind"] == "transcript.final":
                if event.get("turn") != turn or not isinstance(event.get("text"), str):
                    raise ReplayFailure("invalid final transcript")
                if result["transcript"] is not None:
                    raise ReplayFailure("duplicate final transcript")
                result["transcript"] = event["text"]
                result["detected"] = event.get("detected")
                if not event["text"].strip():
                    raise ReplayFailure("empty final transcript")
            elif event["kind"] == "pcm":
                if event.get("turn") != turn:
                    continue
                try:
                    raw = base64.b64decode(event.get("audio", ""), validate=True)
                except (ValueError, TypeError) as exc:
                    raise ReplayFailure("invalid audio chunk") from exc
                if raw and len(raw) % 2 == 0 and any(raw):
                    if seen_pcm is None:
                        seen_pcm = clock()
            if result["transcript"] is not None and seen_pcm is not None:
                return

    consumer = None
    try:
        ready = await until("ready")
        session = ready.get("session")
        if not isinstance(session, str) or not session.strip():
            raise ReplayFailure("ready lacks session identity")
        if ready.get("sample_rate", RATE) != RATE:
            raise ReplayFailure("unsupported sample rate")
        result["session"] = session
        await send("language", value="auto")
        await send("terms", terms=job["terms"], revision=1)
        phase = "vocabulary_ack"
        ack = await until("ack")
        revision = ack.get("revision")
        result["ack_revision"] = revision
        if type(revision) is not int or revision != 1:
            raise ReplayFailure("unexpected vocabulary revision")
        result["ack_terms"] = ack.get("terms")
        if ack.get("terms") is not None:
            if ack["terms"] != job["terms"]:
                raise ReplayFailure("acknowledged vocabulary differs")
            result["ack_verified"] = True
        await send("speech_start", turn=turn)
        consumer = asyncio.create_task(consume())
        phase = "audio_pacing"
        result["stream_duration_ms"] = await deadline(
            pace_pcm(ws, job["pcm"], clock=clock, sleep=sleep),
            len(job["pcm"]) / (RATE * 2) + timeout, phase)
        ended = clock()
        await send("speech_end", turn=turn)
        phase = "final_and_pcm"
        await deadline(consumer, timeout, phase)
        if seen_pcm < ended:
            raise ReplayFailure("PCM arrived before speech_end")
        result["speech_end_to_pcm_arrival_ms"] = (seen_pcm - ended) * 1000
        result["status"] = "ok" if result["ack_verified"] else "unverified_ack"
    except asyncio.TimeoutError:
        result.update(status="timeout", error="deadline exceeded", timeout_phase=phase)
    except Exception as exc:
        # Do not persist URLs, credentials or potentially sensitive provider error bodies.
        result.update(status="error", error=type(exc).__name__)
    finally:
        if consumer is not None:
            if not consumer.done():
                consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
        result["stale_packets_seen"] = stale_packets
    return result


def score_rows(trials):
    """Keep official output latency pending; only verified raw finals populate recall."""
    rows = {r["id"]: r for r in bench.template()}
    for r in trials:
        row = rows[r["id"]]
        if r.get("ack_verified") and r.get("transcript") is not None:
            row[r["condition"]] = r["transcript"]
        if r["condition"] == "on" and r["status"] in ("error", "timeout"):
            row["status"] = r["status"]
    return list(rows.values())


def write_private(path, obj):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


async def live_run(args, jobs, provenance):
    import websockets
    origin = local_endpoint(args.url)
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    trials = []
    for job in jobs:
        try:
            async with websockets.connect(args.url, origin=origin, open_timeout=args.timeout,
                                          close_timeout=2, max_size=1024 * 1024) as ws:
                r = await run_trial(ws, job, timeout=args.timeout)
        except Exception as exc:
            r = {"id": job["id"], "condition": job["condition"], "status": "error",
                 "error": type(exc).__name__, "transcript": None, "ack_verified": False,
                 "ttfa_ms": None, "cut_ms": None, "stale_frames": None}
        trials.append(r)
        write_private(out / f"{r['id']}-{r['condition']}.json", r)
        print(f"{r['id']} {r['condition']}: {r['status']}", flush=True)
    write_private(out / "run.json", {**provenance, "source": "live_websocket_diagnostic",
                  "limitations": "No browser output or VAD timing; PCM arrival only.", "trials": trials})
    write_private(out / "score-input.json", score_rows(trials))
    return 0 if all(r["status"] == "ok" for r in trials) else 2


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--glossary", required=True, type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--url", default="ws://127.0.0.1:8000/voice")
    p.add_argument("--seed", type=int, default=42, choices=[42])
    p.add_argument("--timeout", type=float, default=12)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--confirm-consent", action="store_true",
                   help="Confirm recording and provider processing permission")
    args = p.parse_args()
    if not 0 < args.timeout <= 60:
        p.error("timeout must be in (0, 60] seconds")
    local_endpoint(args.url)
    jobs, provenance = load_workload(args.input, args.glossary, args.root)
    if args.dry_run:
        print(json.dumps({"planned_trials": len(jobs), **provenance,
                          "source": "validation_only", "provider_calls": 0}, indent=2))
        return 0
    if not args.confirm_consent or args.output is None:
        p.error("Live replay requires --confirm-consent and a new --output directory")
    return asyncio.run(live_run(args, jobs, provenance))


if __name__ == "__main__":
    raise SystemExit(main())
