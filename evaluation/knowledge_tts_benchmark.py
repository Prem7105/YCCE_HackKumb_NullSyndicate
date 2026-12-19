"""Reproducible benchmark for Arms A-F (Local STEM routing, Knowledge cache, Cold/Warm TTS cache, and LLM fallback)."""
import asyncio
import json
import math
import statistics
import time
from pathlib import Path
from unittest.mock import patch

import app
from providers.knowledge import lookup_knowledge, solve_local_stem
from providers.tts_cache import SelectiveTTSCache


def pct(vals, p):
    s = sorted(vals)
    if not s:
        return None
    idx = min(len(s) - 1, max(0, math.ceil(p / 100 * len(s)) - 1))
    return round(s[idx], 3)


class MockChat:
    name = "sarvam"
    def __init__(self, ttft=0.055):
        self.ttft = ttft
    async def stream_response(self, messages, max_tokens):
        await asyncio.sleep(self.ttft)
        yield "Mocked tutor explanation. "
    async def cancel(self): pass
    def get_usage(self): return {"input_tokens": 350, "output_tokens": 20, "total_tokens": 370}


class MockSpeech:
    def __init__(self, conn=0.015, first_pcm=0.022):
        self.conn = conn
        self.first_pcm = first_pcm
    async def connect(self, lang, pace):
        await asyncio.sleep(self.conn)
    async def stream_audio(self, text):
        await asyncio.sleep(self.first_pcm)
        yield "AQI="
    async def cancel(self): pass
    async def close(self): pass


async def run_trial(arm: str, question: str, lang: str, cache: SelectiveTTSCache):
    voice = app.VoiceConnection(None, {}, None)
    voice.state.start_turn(1)
    voice.state.question = question
    voice.state.language = lang
    t0 = time.perf_counter()
    llm_calls = 0
    tts_calls = 0
    bypass = False

    def make_chat(*a, **kw):
        nonlocal llm_calls
        llm_calls += 1
        return MockChat()

    def make_speech(*a, **kw):
        nonlocal tts_calls
        tts_calls += 1
        return MockSpeech()

    local_on = arm in ("B", "F")
    know_on = arm in ("C", "F")
    tts_cache_on = arm in ("D", "E", "F")
    if arm == "E":
        # Pre-populate warm cache for eligible text
        solved = solve_local_stem(question, lang)
        hit = lookup_knowledge(question, lang) if solved is None else None
        text = solved[0] if solved else (hit[1] if hit else None)
        if text:
            k = SelectiveTTSCache.make_key(text, language=lang, provider="sarvam", model="bulbul:v4-flash", speaker="simran_en_customer", pace=1.0, content_version="1.0")
            cache.put(k, ["AQI="])

    with patch.object(app, "LOCAL_STEM_ROUTING", local_on), \
         patch.object(app, "KNOWLEDGE_CACHE", know_on), \
         patch.object(app, "TTS_AUDIO_CACHE", tts_cache_on), \
         patch.object(app, "_TTS_CACHE", cache), \
         patch.object(app, "chat_factory", make_chat), \
         patch.object(app, "speech_factory", make_speech), \
         patch.object(app, "configured_chat", return_value=("sarvam", "sarvam-105b-conversations", "", None)):
        # Simulate respond() routing
        if local_on and (solved := solve_local_stem(question, lang)) is not None:
            bypass = True
            await voice.speak_local(1, lang, solved[0], formula=solved[1], cacheable=True)
        elif know_on and (hit := lookup_knowledge(question, lang)) is not None:
            bypass = True
            await voice.speak_local(1, lang, hit[1], formula=hit[0].formula, cacheable=True)
        else:
            # Normal LLM + TTS path
            chat = make_chat()
            async for _ in chat.stream_response([], 384):
                pass
            await voice.speak_local(1, lang, "Mocked tutor explanation.")

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
    await voice.state.close()
    return {"arm": arm, "elapsed_ms": elapsed_ms, "llm_calls": llm_calls, "tts_calls": tts_calls, "bypass": bypass}


async def main():
    workloads = {
        "G1_calc": ("If voltage is 12 V and resistance is 4 ohm, find current", "en-IN"),
        "G2_know": ("What is Ohm's law?", "hi-IN"),
        "G3_unseen": ("Explain why semiconductors conduct better when heated", "en-IN"),
        "G4_ambig": ("Explain this again", "hi-IN"),
    }
    results = {}
    for arm in ("A", "B", "C", "D", "E", "F"):
        arm_res = {}
        pooled_times = []
        for gname, (q, lang) in workloads.items():
            cache = SelectiveTTSCache(max_entries=16)
            rows = [await run_trial(arm, q, lang, cache) for _ in range(10)]
            times = [r["elapsed_ms"] for r in rows]
            pooled_times.extend(times)
            arm_res[gname] = {
                "n": len(rows),
                "trials_ms": times,
                "p50_ms": pct(times, 50),
                "p95_ms": pct(times, 95),
                "worst_ms": max(times),
                "llm_calls": sum(r["llm_calls"] for r in rows),
                "tts_calls": sum(r["tts_calls"] for r in rows),
                "bypass_rate": sum(r["bypass"] for r in rows) / len(rows),
                "cache_hits": cache.hits,
                "cache_misses": cache.misses,
            }
        arm_res["POOLED"] = {
            "n": len(pooled_times),
            "p50_ms": pct(pooled_times, 50),
            "p95_ms": pct(pooled_times, 95),
            "worst_ms": max(pooled_times),
        }
        results[arm] = arm_res
    out = Path("evaluation/private/knowledge-tts-benchmark.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    summary = {arm: {g: {k: v for k, v in gv.items() if k != "trials_ms"} for g, gv in av.items()} for arm, av in results.items()}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

