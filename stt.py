"""Saaras realtime transport for one browser session.

Call connect once, consume events in one task, and send each turn's start,
PCM, and end in order from the microphone task. Use a separate task for
update_terms so waiting for a config acknowledgement never blocks the mic.
All methods run on the same event loop. Close the adapter at session teardown.
"""

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from contracts import SAMPLE_RATE

_ENDPOINT = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
_MAX_PCM_BYTES = SAMPLE_RATE  # 500 ms of mono PCM16, two bytes per sample


class STTError(RuntimeError):
    """Transport or recognition failure for the session owner to handle."""

    def __init__(self, code, *, turn=None, status_code=None, close_code=None):
        super().__init__(code)
        self.code = code
        self.turn = turn
        self.status_code = status_code
        self.close_code = close_code


def normalize_terms(terms: Iterable[str]) -> tuple[str, ...]:
    if isinstance(terms, (str, bytes)):
        raise ValueError("Keyterms must be a collection of strings")
    distinct = {}
    for term in terms:
        if not isinstance(term, str):
            raise ValueError("Each keyterm must be a string")
        term = term.strip()
        if len(term) > 64 or any(not char.isprintable() for char in term):
            raise ValueError("Each keyterm must have at most 64 printable characters")
        if term:
            distinct.setdefault(term.casefold(), term)
        if len(distinct) > 50:
            raise ValueError("At most 50 distinct keyterms are allowed")
    return tuple(distinct.values())


def load_glossary() -> dict[str, tuple[str, ...]]:
    """Return validated topic packs for use with update_terms."""
    data = json.loads(Path(__file__).with_name("glossary.json").read_text(encoding="utf-8"))
    topics = {topic: normalize_terms(terms) for topic, terms in data.items()}
    topics["graphs"] = topics["graph"]
    return topics


@dataclass
class _PendingTerms:
    terms: tuple[str, ...]
    result: asyncio.Future


@dataclass
class _Stream:
    socket: Any
    turn: int | None = None
    utterance_idx: int = 0
    final_timer: asyncio.TimerHandle | None = None
    pending: _PendingTerms | None = None
    reader: asyncio.Task | None = None


class SaarasSTT:
    def __init__(self, api_key: str, *, connect_timeout=5.0, send_timeout=2.0,
                 final_timeout=3.0, config_timeout=5.0, connector=None):
        self._headers = {"Api-Subscription-Key": api_key}
        self._connector = connector
        self._connect_timeout = connect_timeout
        self._send_timeout = send_timeout
        self._final_timeout = final_timeout
        self._config_timeout = config_timeout
        self._commands = asyncio.Lock()
        self._updates = asyncio.Lock()
        self._events = asyncio.Queue()
        self._stream = None
        self._latest_turn = None
        self._confirmed_terms = None
        self._closing = set()
        self._closed = False

    @property
    def confirmed_terms(self) -> tuple[str, ...]:
        return self._confirmed_terms or ()

    async def connect(self) -> None:
        """Open a stream and wait for Sarvam's session.begin.

        Reconnect on demand after failure. Previously confirmed terms are
        applied as connection parameters and interrupted audio is discarded.
        """
        async with self._commands:
            await self._connect()

    async def send_start(self, turn: int) -> None:
        """Start a newer turn, replacing any stream with unresolved audio."""
        async with self._commands:
            if self._latest_turn is not None and turn <= self._latest_turn:
                raise STTError("stale_turn", turn=turn)
            self._latest_turn = turn
            stream = self._stream
            if stream is not None and stream.turn is not None:
                self._retire(stream, STTError("turn_superseded", turn=stream.turn))
            stream = await self._connect()
            stream.turn = turn
            await self._send(stream, '{"event":"speech_start"}')

    async def send_pcm(self, turn: int, pcm: bytes) -> None:
        """Forward raw little-endian PCM16. Large buffers are sent as small frames."""
        if not isinstance(pcm, bytes) or len(pcm) % 2:
            raise ValueError("Expected bytes containing whole PCM16 samples")
        async with self._commands:
            stream = self._recording(turn)
            for offset in range(0, len(pcm), _MAX_PCM_BYTES):
                await self._send(stream, pcm[offset:offset + _MAX_PCM_BYTES])

    async def send_end(self, turn: int) -> None:
        """End the turn and arm its final-transcript deadline."""
        async with self._commands:
            stream = self._recording(turn)
            stream.final_timer = asyncio.get_running_loop().call_later(
                self._final_timeout, self._final_expired, stream, turn
            )
            await self._send(stream, '{"event":"speech_end"}')

    async def ping(self) -> None:
        """Keep an idle recognition connection alive without reopening it."""
        async with self._commands:
            if self._stream is None:
                raise STTError("stream_closed")
            await self._send(self._stream, '{"event":"ping"}')

    async def update_terms(self, terms: Iterable[str]) -> dict:
        """Replace keyterms and return the actual config.updated response."""
        normalized = normalize_terms(terms)
        async with self._updates:
            async with self._commands:
                stream = await self._connect()
                pending = _PendingTerms(normalized, asyncio.get_running_loop().create_future())
                stream.pending = pending
                await self._send(stream, json.dumps({"event": "config.update", "keyterms": normalized}))
            try:
                async with asyncio.timeout(self._config_timeout):
                    result = await asyncio.shield(pending.result)
            except TimeoutError:
                error = STTError("config_timeout", turn=stream.turn)
                self._retire(stream, error)
                raise error from None
            except asyncio.CancelledError:
                if stream.pending is pending:
                    self._retire(stream, STTError("config_cancelled", turn=stream.turn))
                raise
            if isinstance(result, STTError):
                raise result
            return result

    async def events(self):
        """Yield provider dicts and asynchronous STTError values to one consumer.

        Transcript dicts include the local turn ID. Config acknowledgements
        return through update_terms. The iterator survives provider reconnects.
        """
        while not self._closed:
            item = await self._events.get()
            if item is None or self._closed:
                return
            stream, event = item
            if stream is not None and (stream is not self._stream or (
                "turn" in event and event["turn"] != self._latest_turn
            )):
                continue
            yield event

    async def close(self) -> None:
        async with self._commands:
            if not self._closed:
                self._closed = True
                if self._stream is not None:
                    self._retire(self._stream, STTError("adapter_closed"))
                self._events.put_nowait(None)
        if self._closing:
            await asyncio.gather(*(asyncio.shield(task) for task in self._closing))

    async def _connect(self) -> _Stream:
        if self._closed:
            raise STTError("adapter_closed")
        if self._stream is not None:
            return self._stream
        params = dict(model="saaras:v4", language_code="auto", mode="codemix",
                      stream_type="fast", endpointing="manual", encoding="linear16",
                      sample_rate=SAMPLE_RATE)
        if self._confirmed_terms is not None:
            params["keyterms"] = json.dumps(self._confirmed_terms, ensure_ascii=False)
        connector = self._connector
        if connector is None:
            from websockets.asyncio.client import connect

            connector = connect
        stream = None
        try:
            async with asyncio.timeout(self._connect_timeout):
                socket = await connector(f"{_ENDPOINT}?{urlencode(params)}",
                                         additional_headers=self._headers, close_timeout=1)
                stream = _Stream(socket)
                ready = self._decode(await socket.recv())
                if ready["event"] == "error":
                    raise self._provider_error(ready, stream)
                if ready["event"] != "session.begin":
                    raise STTError("expected_session_begin")
        except (asyncio.CancelledError, Exception) as exc:
            if stream is not None:
                self._schedule_cleanup(stream)
            if isinstance(exc, (STTError, asyncio.CancelledError)):
                raise
            raise self._transport_error(exc, "connect") from None
        self._stream = stream
        self._events.put_nowait((stream, ready))
        stream.reader = asyncio.create_task(self._read(stream))
        return stream

    def _recording(self, turn: int) -> _Stream:
        stream = self._stream
        if stream is None or stream.turn != turn or stream.final_timer is not None:
            raise STTError("turn_not_recording", turn=turn)
        return stream

    async def _send(self, stream: _Stream, message: str | bytes) -> None:
        try:
            async with asyncio.timeout(self._send_timeout):
                await stream.socket.send(message)
        except asyncio.CancelledError:
            self._retire(stream, STTError("send_cancelled", turn=stream.turn))
            raise
        except Exception as exc:
            error = self._transport_error(exc, "send", stream.turn)
            self._retire(stream, error)
            raise error from None
        if self._stream is not stream:
            raise STTError("stream_invalidated", turn=stream.turn)

    @staticmethod
    def _decode(message) -> dict:
        try:
            event = json.loads(message)
        except (ValueError, TypeError):
            raise STTError("invalid_provider_message") from None
        if not isinstance(event, dict) or not isinstance(event.get("event"), str):
            raise STTError("invalid_provider_message")
        return event

    @staticmethod
    def _transport_error(exc, operation, turn=None) -> STTError:
        response = getattr(exc, "response", None)
        received_close = getattr(exc, "rcvd", None)
        failure = "timeout" if isinstance(exc, TimeoutError) else "failed"
        return STTError(f"{operation}_{failure}", turn=turn,
                        status_code=getattr(response, "status_code", None),
                        close_code=getattr(received_close, "code", None))

    @staticmethod
    def _provider_error(event, stream) -> STTError:
        return STTError(event.get("code", "provider_error"), turn=stream.turn,
                        status_code=event.get("status_code"))

    async def _read(self, stream: _Stream) -> None:
        try:
            while self._stream is stream:
                event = self._decode(await stream.socket.recv())
                if self._stream is not stream:
                    return
                self._receive(stream, event)
        except Exception as exc:
            error = exc if isinstance(exc, STTError) else self._transport_error(exc, "receive", stream.turn)
            if self._retire(stream, error):
                self._events.put_nowait((None, error))

    def _receive(self, stream: _Stream, event: dict) -> None:
        kind = event["event"]
        if kind in ("transcript.partial", "transcript.final"):
            self._transcript(stream, event)
        elif kind == "config.updated" and stream.pending is not None:
            applied = event.get("applied")
            # Sarvam documents entries as key=value; keep the bare key for older acks.
            if isinstance(applied, list) and any(
                item == "keyterms" or isinstance(item, str) and item.startswith("keyterms=")
                for item in applied
            ):
                pending = stream.pending
                stream.pending = None
                self._confirmed_terms = pending.terms
                pending.result.set_result(event)
            else:
                # The provider did not confirm these terms. Reset this stream
                # before another uncorrelated acknowledgement can arrive.
                self._retire(stream, STTError("keyterms_not_acknowledged", turn=stream.turn))
        elif kind == "error":
            error = self._provider_error(event, stream)
            if event.get("is_fatal"):
                raise error
            if error.code == "invalid_config" and stream.pending is not None:
                stream.pending.result.set_result(error)
                stream.pending = None
            else:
                self._events.put_nowait((None, error))
        elif kind == "session.end":
            raise STTError("provider_session_ended", turn=stream.turn)

    def _transcript(self, stream: _Stream, event: dict) -> None:
        # Sarvam numbers manual utterances from zero per connection. Only a
        # matching final advances the counter. An abandoned turn retires its
        # entire connection before any new turn can use it.
        index = event.get("utterance_idx")
        if stream.turn is None or type(index) is not int or index != stream.utterance_idx:
            return
        if not isinstance(event.get("text"), str):
            raise STTError("invalid_transcript", turn=stream.turn)
        transcript = {**event, "turn": stream.turn}
        if event["event"] == "transcript.final":
            if stream.final_timer is None:
                raise STTError("unexpected_final", turn=stream.turn)
            stream.final_timer.cancel()
            stream.final_timer = None
            stream.turn = None
            stream.utterance_idx += 1
        self._events.put_nowait((stream, transcript))

    def _final_expired(self, stream: _Stream, turn: int) -> None:
        error = STTError("final_timeout", turn=turn)
        if self._retire(stream, error):
            self._events.put_nowait((None, error))

    def _retire(self, stream: _Stream, error: STTError) -> bool:
        if self._stream is not stream:
            return False
        self._stream = None
        if stream.final_timer is not None:
            stream.final_timer.cancel()
        if stream.pending is not None:
            stream.pending.result.set_result(error)
            stream.pending = None
        self._schedule_cleanup(stream)
        return True

    def _schedule_cleanup(self, stream: _Stream) -> None:
        if stream.reader is not None and stream.reader is not asyncio.current_task():
            stream.reader.cancel()
        task = asyncio.create_task(self._dispose(stream))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    @staticmethod
    async def _dispose(stream: _Stream) -> None:
        try:
            async with asyncio.timeout(2):
                await stream.socket.close()
        except Exception:
            # The socket is already detached and cannot deliver events.
            pass
        if stream.reader is not None:
            await asyncio.gather(stream.reader, return_exceptions=True)
