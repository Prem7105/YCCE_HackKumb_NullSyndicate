"""Aaroh's local FastAPI voice transport and provider orchestration."""
import asyncio
import json
import os
from collections import deque
from collections.abc import AsyncIterator
from pathlib import Path
from time import monotonic
from typing import Protocol
from urllib.parse import urlparse

import httpx
import websockets
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from contracts import (
    SERVER, LanguageChange, ModeChange, Ping, PlaybackReceipt, SessionControl,
    SpeechBoundary, Terms, parse_client, validate_mic,
)
from session import Session
from tutor import tutor

app = FastAPI()
STT = (
    "wss://api.sarvam.ai/speech-to-text-realtime/ws?model=saaras:v4"
    "&language_code=auto&mode=codemix&stream_type=fast&endpointing=manual"
    "&encoding=linear16&sample_rate=16000"
)
FINAL_TIMEOUT = 3
CONFIG_TIMEOUT = 3
INPUT_QUEUE = 256
MEDIA_QUEUE = 48
MAX_RETRIES = 3


class ProviderFailure(Exception):
    def __init__(self, code: str, *, fatal: bool = False):
        super().__init__(code)
        self.code = code
        self.fatal = fatal


class ReplacedStream(Exception):
    """A new recognition boundary invalidated the previous socket."""


class RecognitionProvider(Protocol):
    async def connect(self) -> None: ...
    async def send_start(self) -> None: ...
    async def send_pcm(self, payload: bytes) -> None: ...
    async def send_end(self) -> None: ...
    async def update_terms(self, terms: list[str]) -> None: ...
    async def ping(self) -> None: ...
    def events(self) -> AsyncIterator[dict]: ...
    async def close(self) -> None: ...


class SarvamRecognition:
    def __init__(self, headers: dict):
        self.headers = headers
        self.socket = None

    async def connect(self):
        self.socket = await websockets.connect(
            STT, additional_headers=self.headers, open_timeout=4, close_timeout=0.5,
            ping_interval=20, ping_timeout=10, max_size=64 * 1024, max_queue=16,
        )

    async def send_start(self):
        await self.socket.send('{"event":"speech_start"}')

    async def send_pcm(self, payload):
        # Saaras fast streaming accepts at most 16,000 bytes per message.
        for index in range(0, len(payload), 16_000):
            await self.socket.send(payload[index:index + 16_000])

    async def send_end(self):
        await self.socket.send('{"event":"speech_end"}')

    async def update_terms(self, terms):
        await self.socket.send(json.dumps({"event": "config.update", "keyterms": terms}))

    async def ping(self):
        await self.socket.send('{"event":"ping"}')

    async def events(self):
        async for message in self.socket:
            event = json.loads(message)
            if isinstance(event, dict):
                yield event

    async def close(self):
        if self.socket is not None:
            await self.socket.close()


def recognition_factory(headers: dict) -> RecognitionProvider:
    return SarvamRecognition(headers)


async def stop_tasks(tasks):
    for task in tasks:
        if not task.done():
            task.cancel()
    if tasks:
        await asyncio.wait(tasks, timeout=2)
        for task in tasks:
            if task.done() and not task.cancelled():
                task.exception()


class LegacyOutput:
    """Keep the starter callable on a turn-scoped, write-only transport."""

    def __init__(self, connection, turn):
        self.connection = connection
        self.turn = turn
        self.clause = None

    async def send_json(self, payload):
        voice = self.connection
        if not voice.state.current(self.turn):
            voice.stale += 1
            raise asyncio.CancelledError
        kind = payload.get("kind")
        if kind == "pcm":
            if self.clause is None:
                self.clause = voice.state.new_clause(self.turn)
            voice.send_audio(self.clause, payload["audio"])
        elif kind == "card" and payload.get("text"):
            if self.clause is None:
                self.clause = voice.state.new_clause(self.turn)
            self.clause.formula = payload["text"]
            voice.emit("card", turn=self.turn, clause=self.clause.clause, text=payload["text"])

    def finish(self, history):
        if self.clause is None or not self.connection.state.current(self.turn):
            return
        if history and history[-1]["role"] == "assistant":
            self.clause.text = history[-1]["content"][:1024]
        self.connection.finish_clause(self.clause)


class VoiceConnection:
    def __init__(self, ui, headers, http, make_recognition=None):
        self.ui = ui
        self.headers = headers
        self.http = http
        self.make_recognition = make_recognition or recognition_factory
        self.state = Session()
        self.control = deque()
        self.media = deque()
        self.metrics = deque(maxlen=32)
        self.writable = asyncio.Event()
        self.inputs = asyncio.Queue(maxsize=INPUT_QUEUE)
        self.term_updates = asyncio.Queue(maxsize=1)
        self.epoch = 0
        self.replace = asyncio.Event()
        self.ready = False
        self.stale = 0
        self.overflows = 0
        self.input_samples = 0
        self.fatal_sent = asyncio.Event()
        self.final_timer = None
        self.active_config = None
        self.last_partial = 0.0
        self.online_since = None

    def emit(self, kind, *, turn=None, **payload):
        if turn is not None and not self.state.current(turn):
            self.stale += 1
            return
        data = {"kind": kind, "session": self.state.id, **payload}
        if turn is not None:
            data["turn"] = turn
        value = SERVER.validate_python(data).model_dump(exclude_none=True)
        # Keep visual, card, PCM and the end marker in their original order.
        if kind in {"pcm", "visual", "card", "playback.end"}:
            if len(self.media) >= MEDIA_QUEUE:
                self.overflows += 1
                raise ProviderFailure("output_backpressure")
            self.media.append(value)
        elif kind == "telemetry":
            self.metrics.append(value)
        elif len(self.control) < 64:
            self.control.append(value)
        else:
            self.overflows += 1
            raise ProviderFailure("control_backpressure", fatal=True)
        self.writable.set()

    def mark(self, name, turn=None, **metrics):
        now = monotonic()
        elapsed = round((now - self.state.started) * 1000, 3)
        if turn is not None and self.state.current(turn):
            self.state.turn_times.setdefault(name, now)
            end = self.state.turn_times.get("speech.end")
            if end is not None:
                metrics["since_speech_end_ms"] = round((now - end) * 1000, 3)
        self.state.latency.append((name, turn, elapsed))
        self.emit(
            "telemetry", event=name, ms=elapsed,
            metrics={
                **metrics, "turn": turn, "input_queue": self.inputs.qsize(),
                "output_queue": len(self.media), "stale_dropped": self.stale,
                "queue_overflows": self.overflows, "language": self.state.language,
                "keyterm_count": len(self.state.terms), "health": self.state.health,
            },
        )

    def error(self, code, text, *, fatal=False, turn=None):
        self.emit("error", code=code, text=text, fatal=fatal, turn=turn)

    async def writer(self):
        while True:
            await self.writable.wait()
            while self.control or self.media or self.metrics:
                queue = self.control or self.media or self.metrics
                message = queue.popleft()
                turn = message.get("turn")
                if turn is not None and not self.state.current(turn):
                    self.stale += 1
                    continue
                kind = message["kind"]
                clause = self.state.clauses.get(message.get("clause"))
                # Mark transmission before yielding so a receipt cannot race local bookkeeping.
                if clause and kind == "pcm":
                    first = not clause.sent_samples
                    clause.sent_samples += pcm_samples(message["audio"])
                    if first and "pcm.transmitted" not in self.state.turn_times:
                        self.mark("pcm.transmitted", turn)
                if clause and kind == "playback.end":
                    clause.end_sent = True
                async with asyncio.timeout(3):
                    await self.ui.send_json(message)
                if kind == "visual":
                    self.mark("visual.dispatched", turn, clause=message["clause"])
                if kind == "error" and message["fatal"]:
                    self.fatal_sent.set()
                    return
                await asyncio.sleep(0)
            self.writable.clear()

    def send_audio(self, clause, audio):
        if not self.state.current(clause.turn):
            self.stale += 1
            raise asyncio.CancelledError
        if "pcm.received" not in self.state.turn_times:
            self.mark("pcm.received", clause.turn)
        clause.samples += pcm_samples(audio)
        self.emit("pcm", turn=clause.turn, clause=clause.clause, audio=audio)

    def finish_clause(self, clause):
        if clause.samples:
            self.emit("playback.end", turn=clause.turn, clause=clause.clause, samples=clause.samples)

    def discard_output(self):
        self.stale += len(self.media)
        self.media.clear()

    def invalidate_stt(self):
        self.epoch += 1
        self.replace.set()
        self.active_config = None
        if self.state.pending_terms is not None:
            self.state.pending_terms = None
            self.error("terms_interrupted", "Vocabulary update was interrupted. Retry after recovery.")
        self.cancel_final_timer()
        self.inputs = asyncio.Queue(maxsize=INPUT_QUEUE)
        self.term_updates = asyncio.Queue(maxsize=1)

    def cancel_final_timer(self):
        if self.final_timer and self.final_timer is not asyncio.current_task():
            self.final_timer.cancel()
        self.final_timer = None

    async def final_deadline(self, turn, epoch):
        await asyncio.sleep(FINAL_TIMEOUT)
        if self.epoch == epoch and self.state.current(turn) and self.state.recognition == "finalizing":
            self.lose_recognition("stt_timeout", "Recognition timed out. Please repeat your question.")

    def lose_recognition(self, code, message):
        if self.state.recognition in {"speaking", "finalizing"}:
            self.state.recognition = "idle"
        self.invalidate_stt()
        self.error(code, message)

    async def track_cancellation(self, jobs, old_turn, start):
        if jobs:
            _, pending = await asyncio.wait(jobs, timeout=2)
            self.mark(
                "cancellation.completed" if not pending else "cancellation.timeout",
                cancelled_turn=old_turn, cancellation_ms=round((monotonic() - start) * 1000, 3),
            )

    def queue_input(self, command, value=None):
        try:
            self.inputs.put_nowait((self.epoch, self.state.turn, command, value))
        except asyncio.QueueFull:
            self.overflows += 1
            self.lose_recognition("input_backpressure", "Microphone backlog exceeded. Please repeat.")

    async def reader(self):
        while not self.state.expired():
            message = await asyncio.wait_for(
                self.ui.receive(), timeout=max(0.01, self.state.idle_seconds - (monotonic() - self.state.last_activity)),
            )
            if message["type"] == "websocket.disconnect":
                return
            self.state.touch()
            try:
                if message.get("bytes") is not None:
                    payload = message["bytes"]
                    validate_mic(payload)
                    if self.state.recognition == "speaking":
                        self.input_samples += len(payload) // 2
                        if self.input_samples > 16_000 * 60:
                            self.lose_recognition("utterance_limit", "Please limit each question to one minute.")
                        else:
                            self.queue_input("pcm", payload)
                    continue
                event = parse_client(message.get("text") or "")
            except (ValueError, UnicodeError):
                self.error("invalid_message", "Invalid voice event or microphone frame.")
                continue
            if not self.state.accepts(event.session):
                self.stale += 1
                self.error("invalid_session", "Event belongs to a different session.")
                continue
            self.control_event(event)

    def control_event(self, event):
        state = self.state
        if isinstance(event, SpeechBoundary):
            if event.event == "speech_start":
                old_turn = state.turn
                jobs = {job for job in (state.generation, state.tts) if job and not job.done()}
                ambiguous = state.recognition in {"speaking", "finalizing"}
                if not state.start_turn(event.turn):
                    self.error("stale_turn", "Speech start must advance the turn.")
                    return
                start = monotonic()
                self.discard_output()
                if ambiguous:
                    self.invalidate_stt()
                if old_turn:
                    self.mark("cancellation.requested", event.turn, cancelled_turn=old_turn)
                    if len(state.tasks) < 32:
                        state.register_background(self.track_cancellation(jobs, old_turn, start))
                    self.emit("playback.cut", turn=event.turn, cancelled_turn=old_turn, reason="barge_in")
                self.input_samples = 0
                self.last_partial = 0
                self.mark("speech.start", event.turn)
                self.queue_input("start")
            elif state.current(event.turn) and state.recognition == "speaking":
                state.recognition = "finalizing"
                self.mark("speech.end", event.turn)
                self.queue_input("end")
                if state.recognition == "finalizing":
                    self.final_timer = state.register_background(self.final_deadline(event.turn, self.epoch))
            else:
                self.error("invalid_boundary", "Speech end has no matching start.")
        elif isinstance(event, Terms):
            revision = state.begin_terms(event.terms, event.revision)
            if revision is None:
                self.error("terms_pending", "Wait for the current vocabulary update or use a newer revision.")
            else:
                self.term_updates.put_nowait((revision, event.terms))
                self.queue_input("terms")
                self.mark("terms.pending", revision=revision, pending_count=len(event.terms))
        elif isinstance(event, LanguageChange):
            state.preference = event.value
            self.mark("language.changed", preference=event.value)
        elif isinstance(event, PlaybackReceipt):
            if state.receipt(event):
                self.mark(event.event, event.turn, clause=event.clause, frame=event.frame, offset=event.offset,
                          clock="browser_samples")
            else:
                self.stale += 1
        elif isinstance(event, ModeChange):
            state.mode = event.value
            self.emit("mode", value=state.mode)
        elif isinstance(event, SessionControl):
            if event.event == "reset":
                self.invalidate_stt()
                self.discard_output()
                self.control.clear()
                self.metrics.clear()
                state.reset()
                self.emit("reset")
            self.emit("snapshot", state=state.snapshot())
        elif isinstance(event, Ping):
            self.emit("pong", nonce=event.nonce)

    async def wait_config(self, provider, revision, terms):
        done = asyncio.get_running_loop().create_future()
        self.active_config = done
        try:
            async with asyncio.timeout(CONFIG_TIMEOUT):
                await provider.update_terms(terms)
                if not await done:
                    return False
                if revision is not None and self.state.confirm_terms(revision):
                    self.emit("ack", revision=revision, terms=self.state.terms)
                    self.mark("terms.confirmed", revision=revision)
                return True
        finally:
            if self.active_config is done:
                self.active_config = None

    async def recognition_input(self, provider, epoch, started, boundary, inputs):
        async with asyncio.timeout(4):
            await started.wait()
        if self.state.terms and not await self.wait_config(provider, None, self.state.terms):
            raise ProviderFailure("restore_terms")
        self.state.health = "online"
        self.online_since = monotonic()
        if not self.ready:
            self.ready = True
            self.emit("ready", provider="sarvam")
        self.mark("stt.connected", epoch=epoch)
        while True:
            try:
                async with asyncio.timeout(15):
                    entry_epoch, turn, command, value = await inputs.get()
            except TimeoutError:
                await provider.ping()
                continue
            if epoch != self.epoch:
                raise ReplacedStream
            if entry_epoch != epoch:
                continue
            if command == "terms":
                if not self.term_updates.empty():
                    revision, terms = self.term_updates.get_nowait()
                    if not await self.wait_config(provider, revision, terms):
                        self.state.pending_terms = None
                        self.error("terms_rejected", "Provider rejected vocabulary. Previous terms remain active.")
                continue
            if not self.state.current(turn):
                self.stale += 1
                continue
            if command == "start":
                boundary["turn"] = turn
                boundary["ended"] = False
                boundary["utterance"] = None
                await provider.send_start()
            elif boundary["turn"] == turn and command == "pcm" and not boundary["ended"]:
                await provider.send_pcm(value)
            elif boundary["turn"] == turn and command == "end":
                boundary["ended"] = True
                await provider.send_end()

    async def recognition_output(self, provider, epoch, started, boundary):
        async for event in provider.events():
            if epoch != self.epoch:
                self.stale += 1
                return
            kind = event.get("event")
            if kind == "session.begin":
                started.set()
            elif kind == "config.updated":
                if self.active_config is not None and not self.active_config.done():
                    self.active_config.set_result(True)
            elif kind == "error":
                code = event.get("code")
                if code == "invalid_config" and self.active_config is not None and not self.active_config.done():
                    self.active_config.set_result(False)
                elif code in {"invalid_subscription_key", "invalid_model", "invalid_request"} or event.get("status_code") in {401, 403, 429}:
                    raise ProviderFailure("stt_credentials_or_quota", fatal=True)
                elif event.get("is_fatal") or code in {"chunk_too_large", "audio_decode_error"}:
                    raise ProviderFailure("recognition_provider")
            elif kind == "session.end":
                return
            elif kind in {"transcript.partial", "transcript.final"}:
                self.transcript(event, boundary)

    def transcript(self, event, boundary):
        state = self.state
        turn = boundary["turn"]
        if not state.current(turn):
            self.stale += 1
            return
        kind = event["event"]
        utterance = event.get("utterance_id")
        if utterance is not None:
            if boundary["utterance"] is not None and boundary["utterance"] != utterance:
                self.lose_recognition("ambiguous_transcript", "Recognition boundaries were unclear. Please repeat.")
                return
            boundary["utterance"] = utterance
        final = kind == "transcript.final"
        if final:
            if state.recognition != "finalizing" or not boundary["ended"]:
                self.lose_recognition("ambiguous_transcript", "Recognition ended early. Please repeat.")
                return
            self.cancel_final_timer()
            boundary["turn"] = 0
            state.recognition = "idle"
            self.mark("stt.final", turn)
        elif monotonic() - self.last_partial < 0.06:
            return
        self.last_partial = monotonic()
        text = event.get("text")
        text = text[:4096] if isinstance(text, str) else ""
        detected = event.get("language")
        state.detected = detected[:32] if isinstance(detected, str) else None
        language = state.detected.split("-")[0] if state.detected else ""
        state.language = state.preference if state.preference != "auto" else {
            "mr": "mr-IN", "en": "en-IN",
        }.get(language, "hi-IN")
        self.emit(kind, turn=turn, text=text, lang=state.language, detected=state.detected)
        if final:
            if text.strip() and len(state.tasks) < 32:
                state.question = text.strip()[:1024]
                state.usage.turns += 1
                state.register(self.respond(turn, state.language))
            else:
                self.error("empty_or_busy", "No usable question received. Please try again.", turn=turn)

    async def recognition_cycle(self, provider, epoch):
        jobs = []
        try:
            await provider.connect()
            if epoch != self.epoch:
                raise ReplacedStream
            started = asyncio.Event()
            boundary = {"turn": 0, "ended": False, "utterance": None}
            jobs = [
                asyncio.create_task(self.recognition_input(provider, epoch, started, boundary, self.inputs)),
                asyncio.create_task(self.recognition_output(provider, epoch, started, boundary)),
                asyncio.create_task(self.replace.wait()),
            ]
            done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            if epoch != self.epoch or jobs[-1] in done:
                raise ReplacedStream
            for job in done:
                job.result()
            raise ProviderFailure("stt_closed")
        finally:
            await stop_tasks(jobs)
            try:
                async with asyncio.timeout(1):
                    await provider.close()
            except (TimeoutError, OSError, WebSocketException):
                pass

    async def recognition(self):
        attempts = 0
        while True:
            self.replace.clear()
            epoch = self.epoch
            try:
                await self.recognition_cycle(self.make_recognition(self.headers), epoch)
            except ReplacedStream:
                continue
            except (ProviderFailure, InvalidStatus, ConnectionClosed, WebSocketException, TimeoutError, ValueError, OSError) as exc:
                if epoch != self.epoch:
                    continue
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if isinstance(exc, ProviderFailure) and exc.fatal or status in {401, 403, 429}:
                    self.error("stt_credentials_or_quota", "Check Sarvam speech credentials and quota.", fatal=True)
                    await self.fatal_sent.wait()
                    return
                if self.online_since is not None and monotonic() - self.online_since > 10:
                    attempts = 0
                self.online_since = None
                attempts += 1
                self.state.health = "recovering"
                self.lose_recognition("stt_disconnected", "Recognition disconnected. Please repeat after recovery.")
                self.mark("stt.recovery", attempt=attempts)
                if attempts > MAX_RETRIES:
                    self.error("stt_unavailable", "Recognition is unavailable. Reopen the voice session.", fatal=True)
                    await self.fatal_sent.wait()
                    return
                await asyncio.sleep(min(0.15 * 2 ** (attempts - 1), 1.2))

    async def respond(self, turn, lang):
        state = self.state
        if not state.current(turn):
            return
        usage = state.usage
        usage.calls += 1
        self.mark("llm.started", turn, provider="sarvam")
        history = state.history() + [{"role": "user", "content": state.question}]
        output = LegacyOutput(self, turn)
        try:
            async with asyncio.timeout(25):
                await tutor(output, self.headers, self.http, turn, lang, history)
            output.finish(history)
        except asyncio.CancelledError:
            usage.cancelled += 1
            raise
        except Exception:
            if state.current(turn):
                self.discard_output()
                self.emit("playback.cut", turn=turn, reason="provider_failure")
                self.error("tutor_failed", "Tutor generation or speech failed. Please try again.", turn=turn)
        finally:
            usage.record("sarvam", {})
            if state.current(turn):
                self.mark("usage.updated", turn, usage=usage.snapshot())

    async def run(self):
        jobs = [asyncio.create_task(operation()) for operation in (self.reader, self.writer, self.recognition)]
        try:
            done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            for job in done:
                job.result()
        except (WebSocketDisconnect, RuntimeError, TimeoutError, ProviderFailure, OSError):
            pass
        finally:
            self.state.closed = True
            await stop_tasks(jobs)
            await self.state.close()


def pcm_samples(audio):
    return (len(audio) // 4 * 3 - (len(audio) - len(audio.rstrip("=")))) // 2


@app.websocket("/voice")
async def session(ui: WebSocket):
    origin = urlparse(ui.headers.get("origin", ""))
    if origin.scheme not in {"http", "https"} or origin.hostname not in {"localhost", "127.0.0.1"} or origin.netloc != ui.headers.get("host"):
        await ui.close(code=1008)
        return
    await ui.accept()
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if not key:
        await ui.send_json({"kind": "error", "code": "missing_credentials",
                            "text": "Set SARVAM_API_KEY and restart.", "fatal": True})
        await ui.close(code=1011)
        return
    async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=4)) as http:
        connection = VoiceConnection(ui, {"Api-Subscription-Key": key}, http)
        connection.mark("session.start")
        await connection.run()
    try:
        await ui.close()
    except (RuntimeError, WebSocketDisconnect):
        pass


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def readiness():
    configured = bool(os.getenv("SARVAM_API_KEY", "").strip())
    return JSONResponse(status_code=200 if configured else 503, content={
        "status": "configured" if configured else "missing_credentials",
        "provider": "sarvam", "live_provider_verified": False,
    })


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
