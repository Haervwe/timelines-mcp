"""Embedding provider and factory tests (no network, no model download)"""

import json

import httpx
import pytest

from timelines_mcp.core import embeddings as emb_module
from timelines_mcp.core.embeddings import (
    LocalEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
)
from timelines_mcp.core.factories import get_embedding_provider
from timelines_mcp.domain.protocols import EmbeddingProvider
from timelines_mcp.settings.config import DatabaseConfig
from timelines_mcp.settings.config import EmbeddingProvider as EmbeddingProviderEnum

# --- OpenAI-compatible provider ---


def _transport(captured: dict, data: list[dict], status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(status, json={"data": data})

    return httpx.MockTransport(handler)


async def test_openai_provider_posts_and_orders_by_index():
    captured: dict = {}
    data = [{"index": 1, "embedding": [0, 1]}, {"index": 0, "embedding": [1, 0]}]
    provider = OpenAICompatibleEmbeddingProvider(
        "http://llama:8080/v1/", "nomic", api_key="k", transport=_transport(captured, data)
    )

    vectors = await provider.embed(["a", "b"])

    assert vectors == [[1.0, 0.0], [0.0, 1.0]]
    assert captured["url"] == "http://llama:8080/v1/embeddings"
    assert captured["body"] == {"model": "nomic", "input": ["a", "b"]}
    assert captured["headers"]["authorization"] == "Bearer k"
    assert isinstance(provider, EmbeddingProvider)


async def test_openai_provider_without_key_sends_no_auth():
    captured: dict = {}
    provider = OpenAICompatibleEmbeddingProvider(
        "http://x/v1", "m", transport=_transport(captured, [{"embedding": [1]}])
    )
    assert await provider.embed(["a"]) == [[1.0]]
    assert "authorization" not in captured["headers"]


async def test_openai_provider_empty_input_makes_no_request():
    provider = OpenAICompatibleEmbeddingProvider("http://x", "m", transport=_transport({}, []))
    assert await provider.embed([]) == []


async def test_openai_provider_count_mismatch():
    provider = OpenAICompatibleEmbeddingProvider("http://x", "m", transport=_transport({}, []))
    with pytest.raises(ValueError, match="0 vectors for 1 texts"):
        await provider.embed(["a"])


async def test_openai_provider_http_error():
    provider = OpenAICompatibleEmbeddingProvider(
        "http://x", "m", transport=_transport({}, [], status=500)
    )
    with pytest.raises(httpx.HTTPStatusError):
        await provider.embed(["a"])


# --- Local provider (model stubbed) ---


async def test_local_provider_uses_chroma_default_function(monkeypatch):
    created = []

    class StubFunction:
        def __init__(self):
            created.append(self)

        def __call__(self, texts):
            return [[float(len(t)), 0.5] for t in texts]

    import chromadb.utils.embedding_functions as ef

    monkeypatch.setattr(ef, "DefaultEmbeddingFunction", StubFunction)
    provider = LocalEmbeddingProvider()

    assert await provider.embed([]) == []
    assert created == []  # lazy: model not loaded for empty input
    assert await provider.embed(["abc"]) == [[3.0, 0.5]]
    assert await provider.embed(["de"]) == [[2.0, 0.5]]
    assert len(created) == 1  # loaded once
    assert isinstance(provider, EmbeddingProvider)


# --- Factory ---


def test_factory_local():
    cfg = DatabaseConfig(embedding_provider=EmbeddingProviderEnum.LOCAL)
    assert isinstance(get_embedding_provider(cfg), emb_module.LocalEmbeddingProvider)


def test_factory_openai():
    cfg = DatabaseConfig(
        embedding_provider=EmbeddingProviderEnum.OPENAI,
        embedding_base_url="https://openrouter.ai/api/v1",
        embedding_model="some/model",
        embedding_api_key="secret",
    )
    provider = get_embedding_provider(cfg)
    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider.base_url == "https://openrouter.ai/api/v1"
    assert provider.model == "some/model"
    assert provider.api_key == "secret"


def test_factory_openai_requires_model():
    cfg = DatabaseConfig(embedding_provider=EmbeddingProviderEnum.OPENAI)
    with pytest.raises(ValueError, match="EMBEDDING_MODEL"):
        get_embedding_provider(cfg)


def test_factory_none():
    cfg = DatabaseConfig(embedding_provider=EmbeddingProviderEnum.NONE)
    assert get_embedding_provider(cfg) is None


def test_factory_unknown():
    cfg = DatabaseConfig()
    cfg.embedding_provider = "bogus"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="Unknown embedding provider"):
        get_embedding_provider(cfg)


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://localhost:8080/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setenv("EMBEDDING_API_KEY", "")
    cfg = DatabaseConfig.from_env()
    assert cfg.embedding_provider == EmbeddingProviderEnum.OPENAI
    assert cfg.embedding_model == "nomic-embed-text"
