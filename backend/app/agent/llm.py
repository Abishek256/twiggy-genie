"""Minimal Gemini client over REST. Model turns are returned verbatim so that
thought signatures (required by Gemini 3 for tool calls) survive the round trip."""

import asyncio
import logging
from typing import Protocol

import httpx

from ..config import settings

log = logging.getLogger("twiggy.llm")
BASE = "https://generativelanguage.googleapis.com/v1beta/models"
RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    pass


class LLM(Protocol):
    async def generate(self, system: str, contents: list[dict], tools: list[dict]) -> tuple[dict, dict]:
        """Return (model content, usage)."""


class GeminiClient:
    def __init__(self, api_key: str, model: str, fallback: str = "",
                 transport: httpx.AsyncBaseTransport | None = None, delays=(2, 5, 10)):
        self.api_key, self.model, self.fallback = api_key, model, fallback
        self.transport, self.delays = transport, delays

    async def generate(self, system, contents, tools):
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                "tools": [{"functionDeclarations": tools}]}
        models = [self.model]
        # Another model cannot continue a half-finished tool turn (signatures differ),
        # so fall back only when the request starts a new user turn.
        if self.fallback and "text" in contents[-1]["parts"][0]:
            models.append(self.fallback)
        error = "no response"
        async with httpx.AsyncClient(timeout=60, transport=self.transport) as http:
            for model in models:
                for delay in (*self.delays, None):
                    try:
                        r = await http.post(f"{BASE}/{model}:generateContent", json=body,
                                            headers={"x-goog-api-key": self.api_key})
                    except httpx.HTTPError as exc:
                        error = type(exc).__name__
                    else:
                        if r.status_code == 200:
                            return self._parse(r.json(), model)
                        error = f"HTTP {r.status_code}: {_message(r)}"
                        if r.status_code not in RETRY_STATUS:
                            break
                    if delay is not None:
                        await asyncio.sleep(delay)
                log.warning("Model %s failed: %s", model, error)
        raise LLMError(error)

    @staticmethod
    def _parse(data: dict, model: str) -> tuple[dict, dict]:
        candidate = (data.get("candidates") or [{}])[0]
        content = candidate.get("content") or {}
        if not content.get("parts"):
            raise LLMError(f"Empty response ({candidate.get('finishReason', 'blocked')})")
        u = data.get("usageMetadata", {})
        usage = {"model": model, "input_tokens": u.get("promptTokenCount", 0),
                 "output_tokens": u.get("candidatesTokenCount", 0)
                 + u.get("thoughtsTokenCount", 0)}
        return {"role": "model", "parts": content["parts"]}, usage


def _message(response: httpx.Response) -> str:
    try:
        return response.json()["error"]["message"][:200]
    except (ValueError, KeyError, TypeError):
        return response.reason_phrase


def get_llm() -> LLM | None:
    if not settings.gemini_api_key:
        return None
    return GeminiClient(settings.gemini_api_key, settings.gemini_model,
                        settings.gemini_fallback_model)
