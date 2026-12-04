"""Provider-agnostic LLM interfaces.

Messages use the OpenAI chat format (list of {"role", "content", ...} dicts), which every
supported provider accepts.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

Message = dict[str, Any]


class LLMError(Exception):
    """A provider call failed. `retryable` errors are worth trying again on the same provider."""

    def __init__(
        self, message: str, *, provider: str = "", retryable: bool = False, status: int | None = None
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable
        self.status = status  # HTTP status, when the provider answered with an error


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMProvider(ABC):
    name: str

    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        *,
        json_mode: bool = False,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """One chat completion. Raises LLMError on failure."""

    async def aclose(self) -> None:  # noqa: B027  (optional hook)
        """Release network resources."""


class EmbeddingProvider(ABC):
    name: str
    dim: int

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per input text. Raises LLMError on failure."""

    async def aclose(self) -> None:  # noqa: B027
        """Release network resources."""
