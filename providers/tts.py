"""One turn's Bulbul v4 Flash connection and clause synthesis."""

import asyncio
import base64
import binascii
import json
import os
from contextlib import asynccontextmanager

from .errors import ProviderError, status_error

_URL = "wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash&send_completion_event=true"
_PROVIDER = "bulbul"
_SPEAKERS = {"hi-IN": "simran_enhi_customer", "mr-IN": "neha_mr_narration",
             "en-IN": "simran_en_customer"}


def check_cancelled():
    """Honor a pending cancellation even if a transport returns after catching it."""
    if asyncio.current_task().cancelling():
        raise asyncio.CancelledError


class BulbulTTS:
    def __init__(self, headers=None, *, speaker=None, connector=None, timeout=8):
        key = (headers or {}).get("Api-Subscription-Key") or os.getenv("SARVAM_API_KEY")
        if not key:
            raise ProviderError(_PROVIDER, "missing_api_key")
        self._headers = {"Api-Subscription-Key": key}
        self.speaker = speaker or os.getenv("TTS_SPEAKER")
        self.connector = connector
        self.timeout = timeout

    @asynccontextmanager
    async def connect(self, language, sample_rate, *, pace=1.0):
        connector = self.connector
        if connector is None:
            from websockets.asyncio.client import connect

            connector = connect
        socket = None
        try:
            async with asyncio.timeout(self.timeout):
                socket = await connector(_URL, additional_headers=self._headers,
                                         open_timeout=self.timeout, close_timeout=1)
                check_cancelled()
                await socket.send(json.dumps({"type": "config", "data": {
                    "language_code": language, "speaker": self.speaker or _SPEAKERS[language],
                    "output_audio_codec": "linear16", "speech_sample_rate": sample_rate,
                    "min_buffer_size": 50, "enable_preprocessing": True, "pace": pace,
                }}))
                check_cancelled()
        except BaseException as exc:
            if socket is not None:
                await self._close(socket)
            if isinstance(exc, TimeoutError):
                raise ProviderError(_PROVIDER, "timeout") from None
            if isinstance(exc, Exception):
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status is not None:
                    raise status_error(_PROVIDER, status) from None
                raise ProviderError(_PROVIDER, "connection_failed") from None
            raise
        try:
            yield _BulbulStream(socket, self.timeout)
        finally:
            await self._close(socket)

    @staticmethod
    async def _close(socket):
        try:
            async with asyncio.timeout(2):
                await socket.close()
        except Exception:
            # The caller never reuses a closing or failed connection.
            pass


class _BulbulStream:
    def __init__(self, socket, timeout):
        self.socket = socket
        self.timeout = timeout
        self._usable = True

    async def flush(self):
        await self.socket.send('{"type":"flush"}')

    async def synthesize(self, clause):
        if not clause.strip() or len(clause) > 2500:
            raise ProviderError(_PROVIDER, "invalid_clause")
        if not self._usable:
            raise ProviderError(_PROVIDER, "stream_not_ready")
        self._usable = False
        received_audio = False
        try:
            async with asyncio.timeout(self.timeout):
                await self.socket.send(json.dumps({"type": "text", "data": {"text": clause}}))
                check_cancelled()
                await self.flush()
                while True:
                    message = await self.socket.recv()
                    check_cancelled()
                    kind, data = _decode(message)
                    if kind == "error":
                        raise status_error(_PROVIDER, data.get("code"))
                    if kind == "event" and data.get("event_type") == "final":
                        if not received_audio:
                            raise ProviderError(_PROVIDER, "missing_audio")
                        self._usable = True
                        return
                    if kind == "audio":
                        audio = _audio(data)
                        if audio:
                            received_audio = True
                            yield audio
        except TimeoutError:
            raise ProviderError(_PROVIDER, "timeout") from None
        except ProviderError:
            raise
        except Exception:
            raise ProviderError(_PROVIDER, "connection_failed") from None


def _decode(message):
    try:
        event = json.loads(message)
        kind, data = event["type"], event["data"]
        if not isinstance(kind, str) or not isinstance(data, dict):
            raise TypeError
        return kind, data
    except (ValueError, KeyError, TypeError):
        raise ProviderError(_PROVIDER, "malformed_response") from None


def _audio(data):
    audio = data.get("audio")
    try:
        pcm = base64.b64decode(audio, validate=True)
        if len(pcm) % 2 or data.get("content_type") not in {None, "audio/pcm", "audio/linear16", "audio/raw"}:
            raise ValueError
    except (TypeError, ValueError, binascii.Error):
        raise ProviderError(_PROVIDER, "invalid_audio") from None
    return audio
