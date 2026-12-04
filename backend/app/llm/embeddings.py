"""Text embeddings: a local sentence-transformers model (default) or Ollama's /api/embed."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import httpx

from app.llm.base import EmbeddingProvider, LLMError

if TYPE_CHECKING:
    from langchain_huggingface import HuggingFaceEmbeddings


def _load_huggingface(model: str, device: str) -> HuggingFaceEmbeddings:
    # Imported here: torch takes seconds to import, and the app (and tests) start without it.
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(
        model_name=model,
        model_kwargs={"device": device},
        # Unit-length vectors: cosine distance in pgvector is then well defined and cheap.
        encode_kwargs={"normalize_embeddings": True},
    )


class HuggingFaceEmbedder(EmbeddingProvider):
    """sentence-transformers model run in-process (CPU by default), via LangChain's wrapper.

    The model is loaded on first use, not at startup: the first sync pays the load (and, once,
    the download), and the API stays fast to boot. Encoding is CPU-bound, so it runs in a
    worker thread to keep the event loop responsive.
    """

    def __init__(
        self,
        *,
        model: str,
        dim: int,
        device: str = "cpu",
        loader: Callable[[str, str], Any] = _load_huggingface,
    ) -> None:
        self.name = "huggingface"
        self.model = model
        self.dim = dim
        self._device = device
        self._loader = loader
        self._embeddings: Any = None
        self._lock = asyncio.Lock()

    async def _get(self) -> Any:
        async with self._lock:
            if self._embeddings is None:
                try:
                    self._embeddings = await asyncio.to_thread(self._loader, self.model, self._device)
                except Exception as exc:
                    raise LLMError(
                        f"huggingface embeddings: cannot load '{self.model}': {exc}", provider=self.name
                    ) from exc
            return self._embeddings

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        embeddings = await self._get()
        try:
            vectors = await asyncio.to_thread(embeddings.embed_documents, texts)
        except Exception as exc:
            raise LLMError(f"huggingface embeddings: {exc}", provider=self.name) from exc
        if len(vectors) != len(texts):
            raise LLMError("huggingface embeddings: wrong number of vectors", provider=self.name)
        if vectors and len(vectors[0]) != self.dim:
            raise LLMError(
                f"huggingface embeddings: model '{self.model}' returns {len(vectors[0])} dimensions, "
                f"expected {self.dim}",
                provider=self.name,
            )
        return [list(map(float, v)) for v in vectors]


class OllamaEmbeddings(EmbeddingProvider):
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        dim: int,
        timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = "ollama"
        self.model = model
        self.dim = dim
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout_s, transport=transport
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            resp = await self._client.post("/api/embed", json={"model": self.model, "input": texts})
        except httpx.HTTPError as exc:
            raise LLMError(f"ollama embeddings: {exc.__class__.__name__}", provider=self.name) from exc
        if resp.status_code >= 400:
            raise LLMError(
                f"ollama embeddings: HTTP {resp.status_code}: {resp.text[:200]}", provider=self.name
            )
        vectors = resp.json().get("embeddings") or []
        if len(vectors) != len(texts):
            raise LLMError("ollama embeddings: wrong number of vectors", provider=self.name)
        if vectors and len(vectors[0]) != self.dim:
            raise LLMError(
                f"ollama embeddings: model '{self.model}' returns {len(vectors[0])} dimensions, "
                f"expected {self.dim}",
                provider=self.name,
            )
        return vectors

    async def aclose(self) -> None:
        await self._client.aclose()
