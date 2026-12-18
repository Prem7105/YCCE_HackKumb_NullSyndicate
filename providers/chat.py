"""Streaming text and reported token usage over the existing async HTTP client."""

import asyncio
import json
import os
import re
from contextlib import aclosing
from dataclasses import dataclass

from .errors import ProviderError, status_error

_SARVAM_URL = "https://api.sarvam.ai/v2/chat/completions"
_GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_MODELS = {"sarvam": "sarvam-105b-conversations", "gemini": "gemini-3.1-flash-lite"}


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None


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

    async def stream(self, system, history, *, max_tokens=768):
        """Yield ChatDelta values. Close the iterator if consumption stops early."""
        url, headers, body = self._request(system, history, max_tokens)
        finished = False
        try:
            async with asyncio.timeout(self.timeout):
                async with self.http.stream("POST", url, headers=headers, json=body,
                                            timeout=self.timeout) as response:
                    if not 200 <= response.status_code < 300:
                        raise status_error(self.provider, response.status_code)
                    async with aclosing(_sse(response)) as frames:
                        async for frame in frames:
                            if self.provider == "sarvam" and frame == "[DONE]":
                                finished = True
                                break
                            delta, finished_now = self._parse(frame)
                            finished = finished or finished_now
                            if delta.text or delta.usage is not None:
                                yield delta
                    if not finished:
                        raise ProviderError(self.provider, "incomplete_stream")
        except ProviderError:
            raise
        except TimeoutError:
            raise ProviderError(self.provider, "timeout") from None
        except Exception as exc:
            # HTTP client transport errors can contain URLs or request details.
            code = "timeout" if type(exc).__name__.endswith("Timeout") else "connection_failed"
            raise ProviderError(self.provider, code) from None

    def _parse(self, frame):
        try:
            packet = json.loads(frame)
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
                return ChatDelta(text or "", _sarvam_usage(packet.get("usage") or {})), False
            return self._parse_gemini(packet)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError):
            raise ProviderError(self.provider, "malformed_response") from None

    def _parse_gemini(self, packet):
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
        usage = _gemini_usage(packet.get("usageMetadata") or {})
        return ChatDelta(text, usage), finish in ("STOP", "MAX_TOKENS")
