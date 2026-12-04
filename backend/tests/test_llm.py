import json
import logging

import httpx
import pytest

from app.core.config import Settings
from app.llm import LLMError, build_embedder, build_llm
from app.llm.embeddings import HuggingFaceEmbedder, OllamaEmbeddings
from app.llm.fallback import FallbackProvider
from app.llm.openai_compat import OpenAICompatibleProvider


def _provider(handler, name="groq", max_retries=2) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name=name,
        base_url="https://llm.test/v1",
        model="m",
        api_key="k",
        max_retries=max_retries,
        transport=httpx.MockTransport(handler),
    )


def _ok(text="hello", tool_calls=None) -> httpx.Response:
    message = {"role": "assistant", "content": text}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return httpx.Response(
        200,
        json={
            "model": "m-1",
            "choices": [{"message": message}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        },
    )


async def test_parses_completion_and_sends_openai_payload():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return _ok()

    llm = _provider(handler)
    resp = await llm.complete([{"role": "user", "content": "hi"}], json_mode=True)
    assert (resp.text, resp.prompt_tokens, resp.completion_tokens, resp.model) == ("hello", 7, 3, "m-1")
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["temperature"] == 0.0
    await llm.aclose()


async def test_json_mode_failure_retries_in_plain_text():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if "response_format" in body:
            return httpx.Response(
                400, json={"error": {"message": "Failed to validate JSON", "code": "json_validate_failed"}}
            )
        return _ok('{"intent": "data_question"}')

    llm = _provider(handler)
    resp = await llm.complete([{"role": "user", "content": "hi"}], json_mode=True)
    assert resp.text == '{"intent": "data_question"}'
    assert ["response_format" in b for b in bodies] == [True, False]
    await llm.aclose()


async def test_parses_tool_calls():
    calls = [
        {"id": "c1", "type": "function", "function": {"name": "run_sql", "arguments": '{"sql": "SELECT 1"}'}}
    ]
    llm = _provider(lambda r: _ok("", calls))
    resp = await llm.complete([{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
    assert resp.tool_calls[0].name == "run_sql"
    assert resp.tool_calls[0].arguments == {"sql": "SELECT 1"}


async def test_retries_rate_limits_then_succeeds(monkeypatch):
    monkeypatch.setattr("app.llm.openai_compat.asyncio.sleep", _no_sleep)
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(429, json={"error": {"message": "slow down"}}) if len(attempts) < 3 else _ok()

    assert (await _provider(handler).complete([])).text == "hello"
    assert len(attempts) == 3


async def test_does_not_retry_auth_errors():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(401, json={"error": {"message": "Invalid API Key"}})

    with pytest.raises(LLMError, match="401: Invalid API Key") as err:
        await _provider(handler).complete([])
    assert not err.value.retryable
    assert len(attempts) == 1


async def test_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr("app.llm.openai_compat.asyncio.sleep", _no_sleep)
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(503, text="down")

    with pytest.raises(LLMError, match="503"):
        await _provider(handler, max_retries=2).complete([])
    assert len(attempts) == 3


async def test_dead_groq_key_falls_through_to_openrouter(caplog):
    """Module 5 'done when': a broken Groq key makes requests fall through, and logs show it."""
    groq = _provider(
        lambda r: httpx.Response(401, json={"error": {"message": "Invalid API Key"}}), name="groq"
    )
    openrouter = _provider(lambda r: _ok("from openrouter"), name="openrouter")
    llm = FallbackProvider([groq, openrouter])
    with caplog.at_level(logging.WARNING):
        resp = await llm.complete([{"role": "user", "content": "hi"}])
    assert resp.text == "from openrouter" and resp.provider == "openrouter"
    assert any("falling back" in r.message and r.provider == "groq" for r in caplog.records)


async def test_fallback_raises_when_all_fail():
    bad = lambda r: httpx.Response(400, text="bad")  # noqa: E731
    llm = FallbackProvider([_provider(bad, "groq"), _provider(bad, "openrouter")])
    with pytest.raises(LLMError, match="All LLM providers failed"):
        await llm.complete([])


def test_build_llm_skips_unconfigured_providers():
    base = {"app_database_url": "x", "jwt_secret": "x", "encryption_key": "x"}
    assert build_llm(Settings(**base, groq_api_key="", openrouter_api_key="", ollama_enabled=False)) is None
    single = build_llm(Settings(**base, groq_api_key="g", openrouter_api_key="", ollama_enabled=False))
    assert single.name == "groq"
    chain = build_llm(Settings(**base, groq_api_key="g", openrouter_api_key="o", ollama_enabled=True))
    assert [p.name for p in chain.providers] == ["groq", "openrouter", "ollama"]
    reordered = build_llm(
        Settings(**base, groq_api_key="g", ollama_enabled=True, llm_providers=["ollama", "groq"])
    )
    assert [p.name for p in reordered.providers] == ["ollama", "groq"]


def test_production_rejects_placeholder_secrets():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(app_database_url="x", jwt_secret="change-me", encryption_key="k", environment="production")
    with pytest.raises(ValueError, match="ENCRYPTION_KEY"):
        Settings(
            app_database_url="x", jwt_secret="x" * 40, encryption_key="change-me", environment="production"
        )


async def _no_sleep(_):
    return None


class _FakeHF:
    """Stands in for langchain_huggingface.HuggingFaceEmbeddings (no torch, no download)."""

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t))] + [0.0] * (self.dim - 1) for t in texts]


async def test_huggingface_embedder_loads_once_and_embeds():
    loads = []

    def loader(model: str, device: str):
        loads.append((model, device))
        return _FakeHF(384)

    embedder = HuggingFaceEmbedder(model="m", dim=384, loader=loader)
    assert loads == []  # lazy: nothing loaded at construction
    vectors = await embedder.embed(["ab", "abcd"])
    await embedder.embed(["x"])
    assert [v[0] for v in vectors] == [2.0, 4.0] and len(vectors[0]) == 384
    assert loads == [("m", "cpu")]
    assert await embedder.embed([]) == []


async def test_huggingface_embedder_rejects_wrong_dimension_and_load_failure():
    wrong = HuggingFaceEmbedder(model="m", dim=384, loader=lambda m, d: _FakeHF(768))
    with pytest.raises(LLMError, match="768 dimensions, expected 384"):
        await wrong.embed(["x"])

    def broken(model: str, device: str):
        raise OSError("not found on the Hub")

    with pytest.raises(LLMError, match="cannot load"):
        await HuggingFaceEmbedder(model="nope", dim=384, loader=broken).embed(["x"])


def test_build_embedder_picks_configured_provider():
    base = {"app_database_url": "x", "jwt_secret": "x", "encryption_key": "x"}
    assert build_embedder(Settings(**base, embeddings_enabled=False)) is None
    hf = build_embedder(Settings(**base, embeddings_enabled=True, ollama_enabled=False))
    assert isinstance(hf, HuggingFaceEmbedder) and hf.model == "sentence-transformers/all-MiniLM-L6-v2"
    assert hf.dim == 384
    ollama = build_embedder(
        Settings(
            **base,
            embeddings_enabled=True,
            embedding_provider="ollama",
            embedding_model="all-minilm",
            ollama_enabled=True,
        )
    )
    assert isinstance(ollama, OllamaEmbeddings)
    assert (
        build_embedder(
            Settings(**base, embeddings_enabled=True, embedding_provider="ollama", ollama_enabled=False)
        )
        is None
    )
