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
