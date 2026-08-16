import respx
from httpx import Response

from app.modules.kb.embeddings import (
    KeywordFallbackEmbeddingProvider,
    OpenAICompatEmbeddingProvider,
)


@respx.mock
async def test_openai_compat_embed():
    respx.post("https://emb.test/v1/embeddings").mock(
        return_value=Response(
            200,
            json={
                "data": [{"embedding": [0.1] * 1024}, {"embedding": [0.2] * 1024}],
            },
        )
    )
    provider = OpenAICompatEmbeddingProvider(
        base_url="https://emb.test/v1", api_key="k", model="m"
    )
    vecs = await provider.embed(["a", "b"])
    assert len(vecs) == 2
    assert all(len(v) == 1024 for v in vecs)


async def test_fallback_deterministic():
    provider = KeywordFallbackEmbeddingProvider()
    a = await provider.embed(["你好世界"])
    b = await provider.embed(["你好世界"])
    assert a == b
    assert len(a[0]) == 1024


def test_get_embedding_provider_unconfigured_returns_fallback(monkeypatch):
    """未配置嵌入 API（URL/KEY 为空）→ 必须返回确定性降级 Provider（可用性优先）。"""
    from app.core.config import Settings
    from app.modules.kb import embeddings

    monkeypatch.setattr(embeddings, "get_settings", lambda: Settings())
    provider = embeddings.get_embedding_provider()
    assert isinstance(provider, KeywordFallbackEmbeddingProvider)


def test_get_embedding_provider_configured_returns_openai_compat(monkeypatch):
    """配置了嵌入 API → 返回 OpenAICompat，且构造时读取配置（不回落降级）。"""
    from app.core.config import Settings
    from app.modules.kb import embeddings

    monkeypatch.setattr(
        embeddings, "get_settings",
        lambda: Settings(
            embedding_base_url="https://emb.test/v1",
            embedding_api_key="k", embedding_model="text-embedding-3-small",
        ),
    )
    provider = embeddings.get_embedding_provider()
    assert isinstance(provider, OpenAICompatEmbeddingProvider)
    assert provider.base_url == "https://emb.test/v1"
    assert provider.api_key == "k"
    assert provider.model == "text-embedding-3-small"
