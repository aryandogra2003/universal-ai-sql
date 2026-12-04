"""Scripted stand-ins for LLM and embedding providers."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from app.llm import EmbeddingProvider, LLMError, LLMProvider, LLMResponse, Message, ToolCall
from app.models import EMBEDDING_DIM

Handler = Callable[[list[Message], dict[str, Any]], "str | LLMResponse | Exception"]


class FakeLLM(LLMProvider):
    def __init__(self, handler: Handler, name: str = "fake") -> None:
        self.handler = handler
        self.name = name
        self.calls: list[tuple[list[Message], dict[str, Any]]] = []

    async def complete(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        self.calls.append(([dict(m) for m in messages], kwargs))
        out = self.handler(messages, kwargs)
        if isinstance(out, Exception):
            raise out
        if isinstance(out, LLMResponse):
            return out
        return LLMResponse(
            text=out, provider=self.name, model="fake", prompt_tokens=100, completion_tokens=20
        )


def step_of(messages: list[Message]) -> str:
    system = str(messages[0].get("content", ""))
    if system.startswith("You route questions"):
        return "intent"
    if system.startswith("You explain SQL"):
        return "interpret"
    if "tools for exploring a database" in system:
        return "agent"
    return "sql"


def scripted(
    sqls: list[str | None],
    *,
    intent: dict[str, Any] | None = None,
    summary: str = "Here is the answer.",
    chart: dict[str, str] | None = None,
) -> FakeLLM:
    """Answers each pipeline step: intent JSON, then the next SQL from `sqls`, then a summary."""
    queue = list(sqls)

    def handler(messages: list[Message], _: dict[str, Any]) -> str:
        step = step_of(messages)
        if step == "intent":
            return json.dumps(intent or {"intent": "data_question"})
        if step == "interpret":
            return json.dumps({"summary": summary, "chart": chart or {"type": "none", "x": "", "y": ""}})
        sql = queue.pop(0) if queue else None
        return json.dumps({"sql": sql, "explanation": "test"})

    return FakeLLM(handler)


def tool_reply(*calls: tuple[str, dict[str, Any]], text: str = "") -> LLMResponse:
    return LLMResponse(
        text=text,
        provider="fake",
        model="fake",
        prompt_tokens=50,
        completion_tokens=10,
        tool_calls=[ToolCall(id=f"call_{i}", name=n, arguments=a) for i, (n, a) in enumerate(calls)],
    )


def failing(message: str = "boom") -> FakeLLM:
    return FakeLLM(lambda *_: LLMError(message, provider="fake"))


class FakeEmbedder(EmbeddingProvider):
    """Deterministic bag-of-words vectors: texts sharing words get similar vectors."""

    def __init__(self, fail: bool = False) -> None:
        self.name = "fake-embed"
        self.model = "fake-embed"
        self.dim = EMBEDDING_DIM
        self.fail = fail
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise LLMError("embeddings down", provider=self.name)
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in text.lower().replace(".", " ").replace(",", " ").split():
            word = word.rstrip("s")
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0
        return vec if any(vec) else [1.0] + [0.0] * (self.dim - 1)
