import hashlib
import math
import re
from typing import Protocol

import httpx

from app.core.config import get_settings


class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAICompatEmbeddingProvider:
    def __init__(
        self, base_url: str | None = None, api_key: str | None = None, model: str | None = None
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.embedding_base_url).rstrip("/")
        self.api_key = api_key or settings.embedding_api_key
        self.model = model or settings.embedding_model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": texts},
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            return [item["embedding"] for item in data]


class KeywordFallbackEmbeddingProvider:
    """无嵌入 API 时的确定性降级：字符哈希投影到 1024 维伪向量。
    检索退化为关键词（retriever 会同时做 FTS），demo 任何环境可用。"""

    DIM = 1024

    def _tokenize(self, text: str) -> list[str]:
        return [t for t in re.split(r"[\s，。！？、；：,.!?;:()（）\-\n\t]+", text.lower()) if t]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.DIM
        tokens = self._tokenize(text)
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.DIM
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[idx] += sign * (1.0 / max(1.0, math.sqrt(len(token))))
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


def get_embedding_provider() -> EmbeddingProvider:
    """按配置选择 Provider，不做运行时降级。

    M4-2 ingest 注意：OpenAICompatEmbeddingProvider 发起请求失败时不会自动
    切换——调用方需自行 try/except 并降级到 KeywordFallbackEmbeddingProvider。
    """
    settings = get_settings()
    if settings.embedding_base_url and settings.embedding_api_key:
        return OpenAICompatEmbeddingProvider()
    return KeywordFallbackEmbeddingProvider()
