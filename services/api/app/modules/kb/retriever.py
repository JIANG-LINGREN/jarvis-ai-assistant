"""知识库检索器：向量 + 关键词混合检索（RRF 融合），按租户隔离。"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.metrics import RAG_RETRIEVALS
from app.modules.kb.embeddings import KeywordFallbackEmbeddingProvider, get_embedding_provider
from app.modules.kb.models import Document, DocumentChunk
from app.modules.kb.service import has_ready_documents

__all__ = ["hybrid_search", "has_ready_documents"]

_RRF_K = 60


def _escape_like(query: str) -> str:
    """转义 ILIKE 通配符：\\、%、_ 均按字面处理（先转义反斜杠本身）。"""
    return query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def hybrid_search(
    session: AsyncSession, tenant_id: str, query: str, top_k: int = 5
) -> list[dict[str, Any]]:
    """向量 + 关键词混合检索（RRF 融合），按租户隔离。返回 [{
        document_id, document_title, snippet, score
    }]。"""
    provider = get_embedding_provider()
    # 埋点：记录检索模式——无嵌入 API 时降级为关键词模式
    RAG_RETRIEVALS.labels(
        "keyword" if isinstance(provider, KeywordFallbackEmbeddingProvider) else "vector"
    ).inc()
    vectors = await provider.embed([query])
    vec = vectors[0]

    vec_result = await session.execute(
        select(DocumentChunk.document_id, DocumentChunk.content)
        .where(DocumentChunk.tenant_id == tenant_id)
        .order_by(DocumentChunk.embedding.cosine_distance(vec))
        .limit(top_k * 4)
    )
    vec_hits = [(row.document_id, row.content) for row in vec_result]

    kw_result = await session.execute(
        select(DocumentChunk.document_id, DocumentChunk.content)
        .where(
            DocumentChunk.tenant_id == tenant_id,
            DocumentChunk.content.ilike(f"%{_escape_like(query)}%", escape="\\"),
        )
        .order_by(DocumentChunk.chunk_index)
        .limit(top_k * 4)
    )
    kw_hits = [(row.document_id, row.content) for row in kw_result]

    # RRF 融合：(document_id, content) 为键——同一 chunk 两路命中合并分数
    scores: dict[tuple[str, str], float] = {}
    for i, hit in enumerate(vec_hits):
        key = (hit[0], hit[1])
        scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + i + 1)
    for i, hit in enumerate(kw_hits):
        key = (hit[0], hit[1])
        scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + i + 1)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]

    # 文档标题
    doc_ids = list({key[0] for key, _ in ranked})
    titles: dict[str, str] = {}
    if doc_ids:
        doc_result = await session.execute(
            select(Document.id, Document.title).where(Document.id.in_(doc_ids))
        )
        titles = dict(doc_result.all())

    return [
        {
            "document_id": doc_id,
            "document_title": titles.get(doc_id, "未知文档"),
            "snippet": content[:200],
            "score": round(score, 4),
        }
        for (doc_id, content), score in ranked
    ]
