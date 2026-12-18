"""Streaming text and reported token usage over the existing async HTTP client."""

import asyncio
import json
import logging
import os
import re
from contextlib import aclosing
from dataclasses import asdict, dataclass, replace
from uuid import uuid4

from .errors import ProviderError, status_error

_SARVAM_URL = "https://api.sarvam.ai/v2/chat/completions"
_GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_MODELS = {"sarvam": "sarvam-105b-conversations", "gemini": "gemini-3.1-flash-lite"}
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None

    def merge(self, update):
        return replace(self, **{key: value for key, value in asdict(update).items() if value is not None})


@dataclass(frozen=True)
class ChatAttempt:
    attempt_id: str
    provider: str
    model: str
    session_id: str | None
    turn_id: int | None
    status: str
    retry: bool
    usage: TokenUsage

    def as_record(self) -> dict:
        """Return the evidence attempt shape with optional session and turn IDs."""
        record = asdict(self)
        record["usage"]["repeated_context_tokens"] = None
        return record


@dataclass(frozen=True)
class ChatDelta:
    text: str = ""
    usage: TokenUsage | None = None


def _counts(*values):
    counts = tuple(value if type(value) is int and value >= 0 else None for value in values)
    return TokenUsage(*counts) if any(value is not None for value in counts) else None


def _sarvam_usage(usage):
    prompt = usage.get("prompt_tokens_details") or {}
    completion = usage.get("completion_tokens_details") or {}
    return _counts(usage.get("prompt_tokens"), usage.get("completion_tokens"),
                   usage.get("total_tokens"), prompt.get("cached_tokens", usage.get("cached_tokens")),
                   completion.get("reasoning_tokens", usage.get("reasoning_tokens")))


def _gemini_usage(usage):
    return _counts(usage.get("promptTokenCount"), usage.get("candidatesTokenCount"),
                   usage.get("totalTokenCount"), usage.get("cachedContentTokenCount"),
                   usage.get("thoughtsTokenCount"))


async def _sse(response):
    data = []
    async for line in response.aiter_lines():
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            yield "\n".join(data)
            data.clear()
    if data:
        yield "\n".join(data)


class ChatProvider:
    def __init__(self, http, provider, api_key, *, model=None, timeout=20):
        if provider not in _MODELS:
            raise ProviderError("chat", "unknown_provider")
        if not api_key:
            raise ProviderError(provider, "missing_api_key")
        self.http = http
        self.provider = provider
        self.model = model or _MODELS[provider]
        if provider == "gemini" and not re.fullmatch(r"[A-Za-z0-9._-]+", self.model):
            raise ProviderError(provider, "invalid_model")
        self._api_key = api_key
        self.timeout = timeout

    @classmethod
    def from_env(cls, http, sarvam_headers=None):
        provider = os.getenv("CHAT_PROVIDER", "sarvam").strip().lower()
        if provider == "sarvam-legacy":
            provider = "sarvam"
        if provider == "sarvam":
            key = (sarvam_headers or {}).get("Api-Subscription-Key") or os.getenv("SARVAM_API_KEY")
        else:
            key = os.getenv("GEMINI_API_KEY")
        return cls(http, provider, key, model=os.getenv("CHAT_MODEL"))

    def _request(self, system, history, max_tokens):
        if self.provider == "sarvam":
            return _SARVAM_URL, {"Api-Subscription-Key": self._api_key}, {
                "model": self.model, "stream": True, "stream_options": {"include_usage": True},
                "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, *history],
            }
        contents = []
        for message in history:
            role = "model" if message["role"] == "assistant" else "user"
            part = {"text": message["content"]}
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": role, "parts": [part]})
        # A bounded history slice may start with an assistant reply.
        if contents and contents[0]["role"] == "model":
            contents.pop(0)
        return f"{_GEMINI_URL}/{self.model}:streamGenerateContent?alt=sse", {
            "x-goog-api-key": self._api_key,
        }, {
            "systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
            "generationConfig": {"maxOutputTokens": max_tokens},
        }

    async def stream(self, system, history, *, max_tokens=768, session_id=None,
                     turn_id=None, retry=False, on_attempt=None):
        """Yield ChatDelta values and finalize one attempt through a synchronous sink.

        on_attempt receives a ChatAttempt after a completed request, failure, or
        cancellation. Close the iterator if consumption stops early. The caller
        supplies correlation and retry information because it owns the route.
        """
        url, headers, body = self._request(system, history, max_tokens)
        attempt_id = uuid4().hex
        usage = TokenUsage()
        status = "error"
        finished = False
        deadline = asyncio.timeout(self.timeout)

        def capture(incoming):
            nonlocal usage
            if incoming is not None:
                usage = usage.merge(incoming)
                return usage

        try:
            async with deadline:
                async with self.http.stream("POST", url, headers=headers, json=body,
                                            timeout=self.timeout) as response:
                    if not 200 <= response.status_code < 300:
                        raise status_error(self.provider, response.status_code)
                    async with aclosing(_sse(response)) as frames:
                        async for frame in frames:
                            if self.provider == "sarvam" and frame == "[DONE]":
                                finished = True
                                break
                            delta, finished_now = self._parse(frame, capture)
                            finished = finished or finished_now
                            if delta.text or delta.usage is not None:
                                yield delta
                    if not finished:
                        raise ProviderError(self.provider, "incomplete_stream")
            status = "ok"
        except (asyncio.CancelledError, GeneratorExit):
            status = "timeout" if deadline.expired() else "cancelled"
            raise
        except ProviderError as exc:
            if exc.code == "timeout":
                status = "timeout"
            raise
        except TimeoutError:
            status = "timeout"
            raise ProviderError(self.provider, "timeout") from None
        except Exception as exc:
            # HTTP client transport errors can contain URLs or request details.
            code = "timeout" if type(exc).__name__.endswith("Timeout") else "connection_failed"
            if code == "timeout":
                status = "timeout"
            raise ProviderError(self.provider, code) from None
        finally:
            if on_attempt is not None:
                attempt = ChatAttempt(attempt_id, self.provider, self.model, session_id, turn_id,
                                      status, retry, usage)
                try:
                    on_attempt(attempt)
                except Exception as exc:
                    _LOG.warning("Chat attempt sink failed (%s)", type(exc).__name__)

    def _parse(self, frame, capture):
        try:
            packet = json.loads(frame)
            if self.provider == "sarvam":
                reported = capture(_sarvam_usage(packet.get("usage") or {}))
            else:
                reported = capture(_gemini_usage(packet.get("usageMetadata") or {}))
            error = packet.get("error")
            if error is not None:
                status = error.get("code")
                if error.get("status") == "RESOURCE_EXHAUSTED":
                    raise ProviderError(self.provider, "quota", status)
                raise status_error(self.provider, status)
            if self.provider == "sarvam":
                choices = packet["choices"]
                text = choices[0]["delta"].get("content") if choices else ""
                if text is not None and not isinstance(text, str):
                    raise TypeError
                return ChatDelta(text or "", reported), False
            return self._parse_gemini(packet, reported)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError):
            raise ProviderError(self.provider, "malformed_response") from None

    def _parse_gemini(self, packet, usage):
        if (packet.get("promptFeedback") or {}).get("blockReason"):
            raise ProviderError(self.provider, "blocked_response")
        candidates = packet.get("candidates", [])
        if not isinstance(candidates, list) or not (candidates or "usageMetadata" in packet):
            raise TypeError
        candidate = candidates[0] if candidates else {}
        finish = candidate.get("finishReason")
        if finish and finish not in ("STOP", "MAX_TOKENS", "FINISH_REASON_UNSPECIFIED"):
            raise ProviderError(self.provider, "blocked_response")
        parts = (candidate.get("content") or {}).get("parts", [])
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        return ChatDelta(text, usage), finish in ("STOP", "MAX_TOKENS")
