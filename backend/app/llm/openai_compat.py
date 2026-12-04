"""Client for OpenAI-compatible chat APIs (Groq, OpenRouter, Ollama's /v1 endpoint)."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from typing import Any

import httpx

from app.core.metrics import LLM_REQUESTS, LLM_TOKENS
from app.llm.base import LLMError, LLMProvider, LLMResponse, Message, ToolCall

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        model: str,
        api_key: str = "",
        timeout_s: float = 60.0,
        max_retries: int = 2,
        default_temperature: float = 0.0,
        extra_headers: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self.max_retries = max_retries
        self.default_temperature = default_temperature
        headers = {"Content-Type": "application/json", **(extra_headers or {})}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=httpx.Timeout(timeout_s, connect=10.0),
            transport=transport,
        )

    async def complete(
        self,
        messages: list[Message],
        *,
        json_mode: bool = False,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.default_temperature if temperature is None else temperature,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        start = time.perf_counter()
        try:
            data = await self._post_with_retries("/chat/completions", payload)
        except LLMError as exc:
            # Some models fail the provider's JSON-mode check (Groq: 400 json_validate_failed),
            # and some providers reject response_format outright. Ask again in plain text: the
            # callers' parsers already extract JSON from prose.
            if not (json_mode and exc.status == 400):
                raise
            logger.warning("JSON mode failed, retrying without it", extra={"provider": self.name})
            payload.pop("response_format")
            data = await self._post_with_retries("/chat/completions", payload)
        latency_ms = round((time.perf_counter() - start) * 1000, 1)

        try:
            choice = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.name}: malformed response", provider=self.name) from exc

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        LLM_TOKENS.labels(self.name, "prompt").inc(prompt_tokens)
        LLM_TOKENS.labels(self.name, "completion").inc(completion_tokens)

        return LLMResponse(
            text=choice.get("content") or "",
            provider=self.name,
            model=data.get("model") or self.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            tool_calls=[_parse_tool_call(tc) for tc in choice.get("tool_calls") or []],
        )

    async def _post_with_retries(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        attempt = 0
        while True:
            try:
                return await self._post(path, payload)
            except LLMError as exc:
                if not exc.retryable or attempt >= self.max_retries:
                    LLM_REQUESTS.labels(self.name, "error").inc()
                    raise
                delay = min(8.0, 0.5 * 2**attempt) * (0.5 + random.random())  # backoff + jitter
                logger.warning(
                    "LLM call failed, retrying",
                    extra={"provider": self.name, "attempt": attempt + 1, "error": str(exc)},
                )
                await asyncio.sleep(delay)
                attempt += 1

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = await self._client.post(path, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMError(f"{self.name}: request timed out", provider=self.name, retryable=True) from exc
        except httpx.TransportError as exc:
            raise LLMError(
                f"{self.name}: {exc.__class__.__name__}", provider=self.name, retryable=True
            ) from exc

        if resp.status_code >= 400:
            raise LLMError(
                f"{self.name}: HTTP {resp.status_code}: {_error_text(resp)}",
                provider=self.name,
                retryable=resp.status_code in _RETRYABLE_STATUS,
                status=resp.status_code,
            )
        LLM_REQUESTS.labels(self.name, "ok").inc()
        try:
            return resp.json()
        except ValueError as exc:
            raise LLMError(f"{self.name}: response was not JSON", provider=self.name) from exc

    async def aclose(self) -> None:
        await self._client.aclose()


def _parse_tool_call(raw: dict[str, Any]) -> ToolCall:
    fn = raw.get("function") or {}
    args = fn.get("arguments") or "{}"
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {"_raw": args}
    return ToolCall(id=raw.get("id") or "", name=fn.get("name") or "", arguments=args)


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error", body)
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg)[:300]
    except ValueError:
        return resp.text[:300]
