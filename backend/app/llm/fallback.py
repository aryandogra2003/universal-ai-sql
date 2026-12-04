"""Try providers in order until one succeeds."""

import logging
from typing import Any

from app.llm.base import LLMError, LLMProvider, LLMResponse, Message

logger = logging.getLogger(__name__)


class FallbackProvider(LLMProvider):
    def __init__(self, providers: list[LLMProvider]) -> None:
        if not providers:
            raise ValueError("FallbackProvider needs at least one provider")
        self.providers = providers
        self.name = "+".join(p.name for p in providers)

    async def complete(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        errors: list[str] = []
        for provider in self.providers:
            try:
                return await provider.complete(messages, **kwargs)
            except LLMError as exc:
                # Any failure (including auth/quota) moves on: a broken key shouldn't take us down.
                errors.append(str(exc))
                logger.warning(
                    "LLM provider failed, falling back",
                    extra={"provider": provider.name, "error": str(exc)},
                )
        raise LLMError("All LLM providers failed: " + " | ".join(errors), provider=self.name)

    async def aclose(self) -> None:
        for provider in self.providers:
            await provider.aclose()
