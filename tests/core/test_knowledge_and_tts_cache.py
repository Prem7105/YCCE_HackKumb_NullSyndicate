"""Focused tests for Exp 2 (local STEM routing), Exp 3 (knowledge cache), and Exp 4 (selective TTS cache)."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import app
from providers.knowledge import lookup_knowledge, solve_local_stem
from providers.tts_cache import SelectiveTTSCache


class LocalStemAndKnowledgeTests(unittest.TestCase):
    def test_ohms_law_and_units_and_complexity(self):
        res, card = solve_local_stem("If voltage is 12 V and resistance is 4 ohm, find current", "en-IN")
        self.assertIn("3 A", res)
        self.assertEqual(card, "I = V / R = 3 A")
        answer_hi, _ = solve_local_stem("If voltage is 12 V and resistance is 4 ohm, find current", "hi-IN")
        self.assertIn("ओम के नियम", answer_hi)

        res_hi, _ = solve_local_stem("Convert 5 km to m", "hi-IN")
        self.assertIn("5000 m", res_hi)

        res_mr, card_mr = solve_local_stem("What is the time complexity of binary search?", "mr-IN")
        self.assertIn("O(log n)", res_mr)
        self.assertIn("O(log n)", card_mr)

    def test_ambiguous_or_incomplete_falls_back(self):
        self.assertIsNone(solve_local_stem("Explain why voltage drops in a long wire", "en-IN"))
        self.assertIsNone(solve_local_stem("If resistance is 0 ohm and voltage is 5 V", "en-IN"))

    def test_negative_conversion_and_complexity_qualifiers(self):
        self.assertIn("-5000 m", solve_local_stem("Convert -5 km to m", "en-IN")[0])
        self.assertIn("O(1)", solve_local_stem("What is the space complexity of binary search?", "en-IN")[0])
        self.assertIn("O(1)", solve_local_stem("Best-case time complexity of linear search", "en-IN")[0])
        self.assertIn("O(n)", solve_local_stem("Worst-case time complexity of linear search", "en-IN")[0])
        self.assertIsNone(solve_local_stem("What is the complexity of binary search?", "en-IN"))

    def test_knowledge_cache_strict_matching(self):
        hit = lookup_knowledge("What is Ohm's law?", "hi-IN")
        self.assertIsNotNone(hit)
        entry, spoken = hit
        self.assertEqual(entry.concept, "ohms_law")
        self.assertIn("V = I * R", spoken)

        # Contextual / follow-up / negated / unrelated queries must miss and fall back to LLM
        self.assertIsNone(lookup_knowledge("Explain this again with an example", "en-IN"))
        self.assertIsNone(lookup_knowledge("Compare Ohm's law and Kirchhoff's law", "en-IN"))
        self.assertIsNone(lookup_knowledge("What is not Ohm's law?", "en-IN"))
        self.assertIsNone(lookup_knowledge("Explain Ohm's law in detail", "en-IN"))
        self.assertIsNone(lookup_knowledge("What is the capital of France?", "en-IN"))
        self.assertIsNone(lookup_knowledge("What is conditional probability?", "en-IN"))
        self.assertIsNone(lookup_knowledge("What is Ohm's law and Kirchhoff's law?", "en-IN"))
        self.assertEqual(lookup_knowledge("Define eigenvalue", "en-IN")[0].concept, "eigenvalues")


class KnowledgePipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_compound_and_conditional_questions_reach_tutor(self):
        with patch.dict("os.environ", {"AAROH_CONTEXT_V1": "0"}), \
             patch.object(app, "KNOWLEDGE_CACHE", True), \
             patch.object(app, "TOKEN_EVAL_MODE", "optimized"):
            for question in ("Define Ohm's law and Kirchhoff's law",
                             "Define conditional probability"):
                voice = app.VoiceConnection(None, {}, None)
                voice.state.start_turn(1)
                voice.state.question = question
                voice.speak_local = AsyncMock()
                voice.run_chat_reply = AsyncMock()
                await voice.respond(1, "en-IN")
                voice.run_chat_reply.assert_awaited_once()
                voice.speak_local.assert_not_awaited()
                await voice.state.close()

    async def test_reviewed_retrieval_keeps_its_own_source(self):
        with patch.dict("os.environ", {"AAROH_CONTEXT_V1": "1", "AAROH_RAG_MODE": "lexical"}), \
             patch.object(app, "KNOWLEDGE_CACHE", True), \
             patch.object(app, "TOKEN_EVAL_MODE", "optimized"):
            voice = app.VoiceConnection(None, {}, None)
            voice.state.start_turn(1)
            voice.state.question = "Define Ohm's law"
            voice.speak_local = AsyncMock()
            voice.run_chat_reply = AsyncMock()
            await voice.respond(1, "en-IN")
            context = json.loads(voice.state.turn_context_json)
            self.assertEqual(context["retrieval"]["status"], "resolved")
            voice.run_chat_reply.assert_awaited_once()
            voice.speak_local.assert_not_awaited()
            await voice.state.close()


class SelectiveTTSCacheTests(unittest.IsolatedAsyncioTestCase):
    def test_cache_key_isolation_and_lru_eviction(self):
        cache = SelectiveTTSCache(max_entries=2)
        k1 = cache.make_key("hello", language="en-IN", provider="sarvam", model="bulbul:v4-flash", speaker="s", pace=1.0)
        k2 = cache.make_key("hello", language="hi-IN", provider="sarvam", model="bulbul:v4-flash", speaker="s", pace=1.0)
        k3 = cache.make_key("world", language="en-IN", provider="sarvam", model="bulbul:v4-flash", speaker="s", pace=1.0)
        self.assertNotEqual(k1, k2)
        cache.put(k1, ["AQI="])
        cache.put(k2, ["AQM="])
        self.assertEqual(cache.get(k1), ["AQI="])
        cache.put(k3, ["AQQ="])
        # k2 was least recently used and should be evicted
        self.assertIsNone(cache.get(k2))
        self.assertEqual(cache.hits, 1)
        self.assertEqual(cache.misses, 1)

        # Entry exceeding max_entry_bytes is rejected
        small_cache = SelectiveTTSCache(max_entries=4, max_entry_bytes=4, max_total_bytes=8)
        small_cache.put(k1, ["12345"])
        self.assertIsNone(small_cache.get(k1))

    async def test_speak_local_uses_cache_when_enabled(self):
        voice = app.VoiceConnection(None, {}, None)
        voice.state.start_turn(1)
        key = SelectiveTTSCache.make_key(
            "Test cached response.", language="en-IN", provider="sarvam", model="bulbul:v4-flash",
            speaker="simran_en_customer", pace=1.0, content_version="1.0",
        )
        test_cache = SelectiveTTSCache(max_entries=4)
        test_cache.put(key, ["AQI="])
        with patch.object(app, "TTS_AUDIO_CACHE", True), patch.object(app, "_TTS_CACHE", test_cache):
            await voice.speak_local(1, "en-IN", "Test cached response.", formula="F = ma", cacheable=True)
        self.assertTrue(any(m.get("kind") == "pcm" and m.get("audio") == "AQI=" for m in voice.media))
        self.assertTrue(any(m.get("kind") == "card" and m.get("text") == "F = ma" for m in voice.media))
        await voice.state.close()

    async def test_cold_miss_populates_cache_and_warm_turn_hits_and_respects_barge_in(self):
        class FakeSpeech:
            calls = 0
            def __init__(self, fail_mid=False):
                self.fail_mid = fail_mid
            async def connect(self, lang, pace): pass
            async def stream_audio(self, text):
                FakeSpeech.calls += 1
                yield "AQI="
                if self.fail_mid:
                    raise RuntimeError("interrupted")
                yield "AQM="
            async def cancel(self): pass
            async def close(self): pass

        voice = app.VoiceConnection(None, {}, None)
        cache = SelectiveTTSCache(max_entries=8)
        with patch.object(app, "TTS_AUDIO_CACHE", True), patch.object(app, "_TTS_CACHE", cache):
            # 1. Incomplete/failed synthesis must NOT populate cache
            voice.state.start_turn(1)
            with patch.object(app, "speech_factory", return_value=FakeSpeech(fail_mid=True)):
                with self.assertRaises(app.ProviderFailure):
                    await voice.speak_local(1, "en-IN", "Genuine cold response.", formula="V=IR", cacheable=True)
            self.assertEqual(len(cache._entries), 0)

            # 2. Cold miss completes -> populates cache
            voice.state.start_turn(2)
            with patch.object(app, "speech_factory", return_value=FakeSpeech()):
                await voice.speak_local(2, "en-IN", "Genuine cold response.", formula="V=IR", cacheable=True)
            self.assertEqual(FakeSpeech.calls, 2)
            self.assertEqual(cache.misses, 2)
            self.assertEqual(len(cache._entries), 1)

            # 3. Warm hit in new turn -> 0 additional TTS provider calls, preserves card & playback.end
            voice.media.clear()
            voice.state.start_turn(3)
            with patch.object(app, "speech_factory", side_effect=AssertionError("should not call TTS")):
                await voice.speak_local(3, "en-IN", "Genuine cold response.", formula="V=IR", cacheable=True)
            self.assertEqual(cache.hits, 1)
            self.assertEqual([m.get("audio") for m in voice.media if m.get("kind") == "pcm"], ["AQI=", "AQM="])
            self.assertTrue(any(m.get("kind") == "card" and m.get("text") == "V=IR" for m in voice.media))
            self.assertTrue(any(m.get("kind") == "playback.end" and m.get("turn") == 3 for m in voice.media))

            # 4. Stale turn rejection on warm hit (turn advanced before playback)
            voice.media.clear()
            voice.state.start_turn(4)
            await voice.speak_local(3, "en-IN", "Genuine cold response.", formula="V=IR", cacheable=True)
            self.assertFalse(any(m.get("kind") == "pcm" for m in voice.media))
        await voice.state.close()

