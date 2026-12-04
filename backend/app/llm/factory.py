"""Build the configured LLM and embedding providers from settings."""

from app.core.config import Settings
from app.llm.base import EmbeddingProvider, LLMProvider
from app.llm.embeddings import HuggingFaceEmbedder, OllamaEmbeddings
from app.llm.fallback import FallbackProvider
from app.llm.openai_compat import OpenAICompatibleProvider
from app.models.schema_embedding import EMBEDDING_DIM


def build_llm(settings: Settings) -> LLMProvider | None:
    """The providers in LLM_PROVIDERS order, skipping unconfigured ones. None if none are usable."""
    common = {
        "timeout_s": settings.llm_timeout_s,
        "max_retries": settings.llm_max_retries,
        "default_temperature": settings.llm_temperature,
    }
    providers: list[LLMProvider] = []
    for name in settings.llm_providers:
        name = name.strip().lower()
        if name == "groq" and settings.groq_api_key:
            providers.append(
                OpenAICompatibleProvider(
                    name="groq",
                    base_url=settings.groq_base_url,
                    api_key=settings.groq_api_key,
                    model=settings.groq_model,
                    **common,
                )
            )
        elif name == "openrouter" and settings.openrouter_api_key:
            providers.append(
                OpenAICompatibleProvider(
                    name="openrouter",
                    base_url=settings.openrouter_base_url,
                    api_key=settings.openrouter_api_key,
                    model=settings.openrouter_model,
                    extra_headers={"X-Title": settings.app_name},
                    **common,
                )
            )
        elif name == "ollama" and settings.ollama_enabled:
            providers.append(
                OpenAICompatibleProvider(
                    name="ollama",
                    base_url=settings.ollama_base_url.rstrip("/") + "/v1",
                    model=settings.ollama_model,
                    **common,
                )
            )
    if not providers:
        return None
    return providers[0] if len(providers) == 1 else FallbackProvider(providers)


def build_embedder(settings: Settings) -> EmbeddingProvider | None:
    if not settings.embeddings_enabled:
        return None
    if settings.embedding_provider == "huggingface":
        return HuggingFaceEmbedder(
            model=settings.embedding_model, dim=EMBEDDING_DIM, device=settings.embedding_device
        )
    if not settings.ollama_enabled:
        return None
    return OllamaEmbeddings(
        base_url=settings.ollama_base_url,
        model=settings.embedding_model,
        dim=EMBEDDING_DIM,
        timeout_s=settings.llm_timeout_s,
    )
