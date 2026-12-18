"""Opt-in adapters for the factories and session interfaces in feature/core."""

import asyncio
from contextlib import aclosing
from dataclasses import asdict
from types import SimpleNamespace

from contracts import SAMPLE_RATE
from learning import Answer, LearningSnapshot, grade_answer
from stt import STTError, SaarasSTT
from visual_intent import parse_visual_intent

from .chat import ChatProvider
from .tts import BulbulTTS


class RecognitionFailure(OSError):
    """Core treats socket failures as recoverable unless the upgrade status is fatal."""

    def __init__(self, error):
        super().__init__(error.code)
        self.response = SimpleNamespace(status_code=error.status_code)


class CoreRecognition:
    """Core owns the recognition epoch, browser turn, and public vocabulary ack."""

    def __init__(self, headers, **options):
        self.stt = SaarasSTT(headers.get("Api-Subscription-Key"), **options)
        self._turn = 0
        self._events = asyncio.Queue()
        self._config = None

    async def _command(self, operation, *args):
        try:
            return await operation(*args)
        except STTError as error:
            raise RecognitionFailure(error) from None

    async def connect(self):
        await self._command(self.stt.connect)

    async def send_start(self):
        self._turn += 1
        await self._command(self.stt.send_start, self._turn)

    async def send_pcm(self, payload):
        await self._command(self.stt.send_pcm, self._turn, payload)

    async def send_end(self):
        await self._command(self.stt.send_end, self._turn)

    async def ping(self):
        await self._command(self.stt.ping)

    async def update_terms(self, terms, *, session=None, turn=None, revision=None):
        """Send one update, then report verified terms and request context via events()."""
        if self._config is not None and not self._config.done():
            raise ValueError("A vocabulary update is already pending")
        # Core awaits config.updated on the event iterator. Keep its mic loop
        # free while the transport serializes and confirms the update.
        context = {"session": session, "turn": turn, "revision": revision}
        self._config = asyncio.create_task(self._update(terms.copy(), context))

    async def _update(self, terms, context):
        try:
            event = await self.stt.update_terms(terms)
        except ValueError:
            event = {"event": "error", "code": "invalid_config", "is_fatal": False}
        except STTError as error:
            event = self._error_event(error)
        code = event.get("code")
        applied = event["event"] == "config.updated"
        status = "applied" if applied else {
            "invalid_config": "rejected", "keyterms_not_acknowledged": "unsupported",
            "config_timeout": "timeout",
        }.get(code, "failed")
        self._events.put_nowait({**event, "vocabulary": {
            **context, "status": status, "terms": list(self.stt.confirmed_terms) if applied else None,
        }})

    @staticmethod
    def _error_event(error):
        return {"event": "error", "code": error.code, "status_code": error.status_code,
                "is_fatal": error.code not in {"invalid_config", "turn_superseded"}}

    async def _forward(self):
        async for message in self.stt.events():
            if isinstance(message, STTError):
                message = self._error_event(message)
            elif message["event"].startswith("transcript."):
                # Core expects utterance_id. Saaras realtime names it utterance_idx.
                message = {**message, "utterance_id": f"{message['turn']}:{message['utterance_idx']}"}
            self._events.put_nowait(message)
        self._events.put_nowait(None)

    async def events(self):
        reader = asyncio.create_task(self._forward())
        try:
            while (message := await self._events.get()) is not None:
                if message.get("event", "").startswith("transcript."):
                    if message["turn"] != self._turn:
                        continue
                    message = {key: value for key, value in message.items() if key != "turn"}
                yield message
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

    async def close(self):
        if self._config is not None:
            self._config.cancel()
            await asyncio.gather(self._config, return_exceptions=True)
        await self.stt.close()


class CoreChat:
    """Expose Sarvam or Gemini deltas and reported usage through core's protocol."""

    def __init__(self, http, headers, config, *, session_id=None, turn_id=None, retry=False, on_attempt=None):
        self.name, model, api_key, _ = config
        if self.name not in {"gemini", "sarvam", "sarvam-legacy"}:
            raise ValueError("Keep core's factory for other chat providers")
        provider = "gemini" if self.name == "gemini" else "sarvam"
        key = api_key if provider == "gemini" else headers.get("Api-Subscription-Key")
        self._chat = ChatProvider(http, provider, key, model=model)
        self._owner = None
        self._usage = {}
        self._attempt = None
        self._context = {"session_id": session_id, "turn_id": turn_id, "retry": retry}
        self._on_attempt = on_attempt

    async def stream_response(self, messages, max_tokens):
        if self._owner is not None:
            raise RuntimeError("A chat response is already running")
        self._owner = asyncio.current_task()
        self._usage.clear()
        self._attempt = None
        try:
            system = "\n".join(message["content"] for message in messages if message["role"] == "system")
            history = [message for message in messages if message["role"] != "system"]
            async with aclosing(self._chat.stream(system, history, max_tokens=max_tokens,
                                                   on_attempt=self._capture, **self._context)) as stream:
                async for delta in stream:
                    if delta.usage is not None:
                        self._usage.update({key: value for key, value in asdict(delta.usage).items()
                                            if value is not None})
                    if delta.text:
                        yield delta.text
        finally:
            self._owner = None

    async def cancel(self):
        if self._owner is not None and self._owner is not asyncio.current_task():
            self._owner.cancel()

    def get_usage(self):
        return self._usage.copy()

    def _capture(self, attempt):
        self._attempt = attempt
        self._usage.update({key: value for key, value in asdict(attempt.usage).items() if value is not None})
        if self._on_attempt is not None:
            self._on_attempt(attempt.as_record())

    def get_attempt(self):
        """Return the finalized attempt record after the stream closes, or None."""
        return self._attempt.as_record() if self._attempt is not None else None


class CoreSpeech:
    """Expose Bulbul to core without taking over its clause or receipt state."""

    def __init__(self, headers, **options):
        self._tts = BulbulTTS(headers, **options)
        self._context = None
        self._voice = None

    async def connect(self, language, pace):
        if self._context is not None:
            raise RuntimeError("A speech connection is already open")
        context = self._tts.connect(language, SAMPLE_RATE, pace=pace)
        self._voice = await context.__aenter__()
        self._context = context

    def _connected(self):
        if self._voice is None:
            raise RuntimeError("Speech connection is closed")
        return self._voice

    def stream_audio(self, text):
        return self._connected().synthesize(text)

    async def flush(self):
        await self._connected().flush()

    async def cancel(self):
        await self.close()

    async def close(self):
        context, self._context = self._context, None
        self._voice = None
        if context is not None:
            await context.__aexit__(None, None, None)


_TOPICS = {"ohm's law": "ohms_law", "ohms law": "ohms_law", "ohms_law": "ohms_law",
           "binary search": "binary_search", "binary_search": "binary_search",
           "derivative": "derivative", "sampling": "sampling"}


def learning_snapshot(session):
    """Map only the topic of playback-completed records, never the active HUD topic."""
    topics = (_TOPICS.get((entry.get("topic") or "").strip().casefold()) for entry in session.completed)
    language = "mr-IN" if session.language == "mr-IN" else "hi-IN"
    return LearningSnapshot(tuple(dict.fromkeys(topic for topic in topics if topic)), language)


def viva_question_payload(question):
    """Internal Session.open_question data. Public snapshots whitelist their own keys."""
    topic = question.topic.replace("_", " ")
    locale = question.language == "mr-IN"
    return {"topic": topic, "prompt": question.prompt,
            "rubric": question._rubric.correction[locale], "hint": question._rubric.hint[locale],
            "speech_question": question}


def grade_viva_record(active, response, *, clear=True):
    """Return a proposed grade for a playback-activated core question record."""
    return grade_answer(active["speech_question"], Answer(response, clear), hint_used=active["used_hint"])


_CORE_VISUAL = {"start": "binary_search", "change_target": "target", "update_values": "array_edit",
                "explain_midpoint": "midpoint", "explain_formula": "formula", "pause": "stop",
                "previous": "previous", "next": "next", "resume": "resume"}


def visual_command(text, cursor):
    """Return (core action, values) for recognized controls supported by local_reply.

    Clarifications and code-step requests remain local speech intents until
    core provides matching branches. No scene or math result is computed here.
    """
    intent = parse_visual_intent(text, {"topic": "binary_search"} if cursor is not None else None)
    if not intent or "clarification" in intent or intent["action"] not in _CORE_VISUAL:
        return None
    values = {key: value for key, value in intent.items() if key in {"values", "target"}}
    return _CORE_VISUAL[intent["action"]], values
