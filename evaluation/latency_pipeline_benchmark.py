"""Bounded synthetic comparison through VoiceConnection.respond and mocked providers."""
import asyncio
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import app
from providers.tts_cache import SelectiveTTSCache


class Chat:
    name = "fixture"

    async def stream_response(self, messages, max_tokens):
        await asyncio.sleep(.04)
        if "convert -5 km to m" in messages[-1]["content"].casefold():
            yield json.dumps({"kind": "math", "request": {"operation": "convert",
                             "value": -5, "from_unit": "km", "to_unit": "m"}})
            return
        yield "A verified STEM tutor explanation using the requested concept. "

    def get_usage(self):
        return {"input_tokens": 35, "output_tokens": 12, "total_tokens": 47}

    async def cancel(self):
        pass


class Speech:
    def __init__(self, counts):
        self.counts = counts

    async def connect(self, language, pace):
        await asyncio.sleep(.008)

    async def stream_audio(self, text):
        self.counts["tts"] += 1
        await asyncio.sleep(.02)
        yield "AQI="

    async def cancel(self):
        pass

    async def close(self):
        pass


def percentile(values, p):
    ordered = sorted(values)
    if not ordered:
        return None
    at = (len(ordered) - 1) * p
    lo = int(at)
    return round(ordered[lo] + (ordered[min(lo + 1, len(ordered)-1)] - ordered[lo]) * (at-lo), 3)


async def trial(question, enabled, cache):
    counts = {"llm": 0, "tts": 0}
    def chat(*args, **kwargs):
        counts["llm"] += 1
        return Chat()
    with patch.object(app, "context_services", return_value=None), \
         patch.object(app, "TOKEN_EVAL_MODE", "optimized"), \
         patch.object(app, "LOCAL_STEM_ROUTING", enabled), \
         patch.object(app, "KNOWLEDGE_CACHE", enabled), \
         patch.object(app, "TTS_AUDIO_CACHE", enabled), \
         patch.object(app, "_TTS_CACHE", cache), \
         patch.object(app, "configured_chat", return_value=("fixture", "fixture", "", None)), \
         patch.object(app, "speech_factory", side_effect=lambda _: Speech(counts)):
        voice = app.VoiceConnection(None, {}, None)
        voice.make_chat = chat
        voice.state.start_turn(1)
        voice.state.question = question
        started = perf_counter()
        try:
            await voice.respond(1, "en-IN")
            first = voice.state.turn_times.get("pcm.received")
            if first is None:
                raise RuntimeError("No PCM in synthetic pipeline: "+str({
                    "question": question, "route": voice.state.ledger[1].route,
                    "events": [(row.get("kind"), row.get("code")) for row in voice.control]}))
            return {"first_pcm_ms": round((first-started)*1000, 3),
                    "llm_calls": counts["llm"], "tts_calls": counts["tts"],
                    "route": voice.state.ledger[1].route,
                    "cache_hits": cache.hits, "cache_misses": cache.misses}
        finally:
            await voice.state.close()


async def main():
    questions = ["Define eigenvalue", "Convert -5 km to m",
                 "Explain why semiconductor conductivity changes with temperature"]
    result = {"method": "Synthetic VoiceConnection.respond, mocked 40 ms chat and 28 ms speech; no STT, browser or acoustic timing", "arms": {}}
    for name, enabled in (("baseline", False), ("optimized", True)):
        arm = {}
        for question in questions:
            cache = SelectiveTTSCache(max_entries=16)
            rows = [await trial(question, enabled, cache) for _ in range(6)]
            values = [row["first_pcm_ms"] for row in rows]
            arm[question] = {"n": len(rows), "p50_ms": percentile(values, .5),
                             "p95_ms": percentile(values, .95), "max_ms": max(values),
                             "llm_calls": sum(row["llm_calls"] for row in rows),
                             "tts_calls": sum(row["tts_calls"] for row in rows),
                             "cache_hits": cache.hits, "cache_misses": cache.misses,
                             "routes": sorted({row["route"] for row in rows})}
        result["arms"][name] = arm
    output = Path("evaluation/private/latency-pipeline-benchmark.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
