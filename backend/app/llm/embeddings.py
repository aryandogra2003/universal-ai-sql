"""Text embeddings via Ollama's native /api/embed endpoint."""

import httpx

from app.llm.base import EmbeddingProvider, LLMError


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
