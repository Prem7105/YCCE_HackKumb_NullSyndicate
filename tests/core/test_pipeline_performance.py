import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from contracts import PlaybackReceipt


class TimedChat:
    name = "fixture"

    def __init__(self):
        self.prompt = None

    async def stream_response(self, messages, max_tokens):
        self.prompt = messages
        await asyncio.sleep(.022)
        yield "Circuit resistance limits current for a fixed potential difference; "
        await asyncio.sleep(.045)
        yield "this follows from Ohm's law. "

    def get_usage(self):
        return {}

    async def cancel(self):
        pass


class TimedSpeech:
    async def connect(self, language, pace):
        await asyncio.sleep(.003)

    async def stream_audio(self, text):
        await asyncio.sleep(.018)
        yield "AAA="

    async def cancel(self):
        pass

    async def close(self):
        pass


async def synthetic_turn(backend):
    emitted = []
    last_audio = asyncio.Event()
    chat = TimedChat()

    class Browser:
        async def send_json(self, packet):
            if packet["kind"] == "pcm" and not last_audio.is_set():
                last_audio.set()
            if packet["kind"] in {"telemetry", "playback.end"}:
                emitted.append(packet)

    with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "1", "AAROH_RAG_MODE": "off",
                                 "CHAT_PROVIDER": "sarvam", "CHAT_FALLBACK_PROVIDER": ""}), \
            patch.object(backend, "speech_factory", lambda _: TimedSpeech()), \
            patch.object(backend, "TOKEN_EVAL_MODE", "optimized"):
        voice = backend.VoiceConnection(Browser(), {}, None)
        voice.make_chat = lambda *args, **kwargs: chat
        state = voice.state
        state.create_lesson(domain="circuits", label="Circuit resistance")
        state.completed.append({"turn": 1, "clause": 1, "question": "What is resistance?",
                                "text": "Resistance opposes electric current.",
                                "formula": "V = I x R", "topic": "Circuit resistance",
                                "calculation": None})
        state.user_requests.append("What is resistance?")
        state.user_requests.append("What causes resistance?")
        state.start_turn(2)
        state.recognition = "finalizing"
        state.speech_end_frame = 16000
        writer = asyncio.create_task(voice.writer())
        try:
            started = perf_counter()
            voice.mark("speech.end", 2)
            await asyncio.sleep(.018)
            voice.transcript({"event": "transcript.final", "text": "How does a resistor limit current?",
                              "language": "en-IN", "utterance_id": "fixture"},
                             {"turn": 2, "ended": True, "utterance": None, "completed_ids": []})
            await asyncio.wait_for(last_audio.wait(), 2)
            first_pcm = (perf_counter() - started) * 1000
            voice.control_event(PlaybackReceipt(event="playback.start", session=state.id, turn=2,
                                                clause=1, frame=17120))
            await asyncio.wait_for(state.generation, 2)
            while voice.media or voice.metrics or voice.control:
                await asyncio.sleep(0)
        finally:
            writer.cancel()
            await asyncio.gather(writer, return_exceptions=True)
            await state.close()
    telemetry = {item["event"]: item["metrics"] for item in reversed(emitted)
                 if item["kind"] == "telemetry"}
    return first_pcm, len(json.dumps(chat.prompt, ensure_ascii=False)), telemetry, chat.prompt


class PipelinePerformanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_timing_and_browser_clock_metrics(self):
        first_pcm, chars, marks, prompt = await synthetic_turn(app)
        self.assertGreater(first_pcm, 0)
        self.assertGreater(chars, 0)
        self.assertGreater(marks["stt.final"]["since_speech_end_ms"], 0)
        self.assertIn("classification_ms", marks["intent.classified"])
        self.assertIn("context_resolution_ms", marks["intent.classified"])
        self.assertLessEqual(marks["llm.first_token"]["since_llm_start_ms"],
                             marks["llm.first_clause"]["since_llm_start_ms"])
        self.assertGreater(marks["tts.first_pcm"]["elapsed_ms"], 0)
        self.assertGreater(marks["pcm.transmitted"]["backend_first_pcm_ms"], 0)
        self.assertEqual(marks["playback.start"]["render_ttfa_ms"], 70)
        self.assertIsNone(marks["playback.start"]["audible_ttfa_ms"])
        rendered = json.dumps(prompt, ensure_ascii=False)
        self.assertEqual(rendered.count("Resistance opposes electric current."), 1)
        self.assertEqual(rendered.count("How does a resistor limit current?"), 1)
        self.assertIn("What causes resistance?", rendered)

    def test_dot_and_short_semicolon_remain_buffered(self):
        self.assertEqual(app.extract_clause("The value is 2."), (None, "The value is 2."))
        self.assertEqual(app.extract_clause("First; next"), (None, "First; next"))
        line = "Circuit resistance limits current for a fixed potential difference; "
        self.assertEqual(app.extract_clause(line), (line.strip(), ""))

    def test_app_reuses_one_http_pool_across_sessions(self):
        clients = []

        class CaptureConnection:
            def __init__(self, ui, headers, http):
                clients.append(http)

            def mark(self, *args):
                pass

            async def run(self):
                pass

        headers = {"origin": "http://localhost", "host": "localhost"}
        with patch.dict(os.environ, {"SARVAM_API_KEY": "fixture", "CHAT_PROVIDER": "sarvam",
                                     "CHAT_FALLBACK_PROVIDER": ""}), \
                patch.object(app, "VoiceConnection", CaptureConnection):
            with TestClient(app.app, base_url="http://localhost") as client:
                for _ in range(2):
                    with client.websocket_connect("/voice", headers=headers):
                        pass
                self.assertIs(clients[0], clients[1])
                self.assertFalse(clients[0].is_closed)
            self.assertTrue(clients[0].is_closed)

    def test_classroom_dotenv_flags_and_process_precedence(self):
        settings = ("AAROH_CONTEXT_V1", "AAROH_RAG_MODE", "AAROH_E5_DIR")
        with TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("AAROH_CONTEXT_V1=1\nAAROH_RAG_MODE=hybrid\nAAROH_E5_DIR=/local/model\n",
                           encoding="utf-8")
            original = {key: os.getenv(key) for key in settings}
            with patch.dict(os.environ), patch.object(app, "CLASSROOM_ENV_FILE", env):
                for key in settings:
                    os.environ.pop(key, None)
                self.assertIsNotNone(app.context_services())
                with patch.object(app, "warm_retrieval", self._check_warmup_settings):
                    with TestClient(app.app) as client:
                        self.assertEqual(client.get("/health").status_code, 200)
                self.assertNotIn("AAROH_RAG_MODE", os.environ)
                with patch.dict(os.environ, {"AAROH_CONTEXT_V1": "0", "AAROH_RAG_MODE": "off"}):
                    self.assertIsNone(app.context_services())
                    self.assertEqual(app.classroom_setting("AAROH_RAG_MODE", None), "off")
            self.assertEqual({key: os.getenv(key) for key in settings}, original)

    async def _check_warmup_settings(self):
        self.assertEqual(os.getenv("AAROH_RAG_MODE"), "hybrid")
        self.assertEqual(os.getenv("AAROH_E5_DIR"), "/local/model")
