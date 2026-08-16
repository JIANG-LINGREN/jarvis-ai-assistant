"""知识库服务：上传 → 切片 → 嵌入 → 入库，以及删除/就绪检测。"""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.tenant import TenantContext
from app.modules.kb.chunker import chunk_text
from app.modules.kb.embeddings import KeywordFallbackEmbeddingProvider, get_embedding_provider
from app.modules.kb.models import Document, DocumentChunk

log = get_logger(__name__)

MAX_DOC_SIZE = 2 * 1024 * 1024  # 2MB


class DocTooLargeError(ValueError):
    """文档超过 2MB 限制（router 映射为 413）。

    其余 ValueError（嵌入维度不符、zip(strict=True) 长度不符）属配置/数据错误，
    应返回 500 而非 413——避免「配置错误被报成实体过大」的语义错位。
    """


async def has_ready_documents(session: AsyncSession, tenant_id: str) -> bool:
    result = await session.execute(
        select(func.count()).select_from(Document).where(
            Document.tenant_id == tenant_id, Document.status == "ready"
        )
    )
    return (result.scalar() or 0) > 0


async def ingest_document(
    session: AsyncSession, ctx: TenantContext, filename: str, content: str, content_type: str
) -> Document:
    """切片 → 嵌入 → 入库。嵌入失败时降级为关键词模式（仍入库，检索退化为 FTS）。"""
    if len(content.encode("utf-8")) > MAX_DOC_SIZE:
        raise DocTooLargeError("文档超过 2MB 限制")
    doc = Document(
        tenant_id=ctx.tenant_id, uploader_id=ctx.user_id, filename=filename,
        title=filename.rsplit(".", 1)[0], content_type=content_type,
        size_bytes=len(content.encode("utf-8")), status="processing",
    )
    session.add(doc)
    await session.flush()

    chunks = chunk_text(content)
    provider = get_embedding_provider()
    try:
        vectors = await provider.embed(chunks)
    except Exception:  # noqa: BLE001
        log.warning("embedding.failed.fallback", filename=filename, exc_info=True)
        vectors = await KeywordFallbackEmbeddingProvider().embed(chunks)

    for i, (chunk, vec) in enumerate(zip(chunks, vectors, strict=True)):
        if len(vec) != 1024:
            raise ValueError(
                f"嵌入维度 {len(vec)} 与库列 1024 不匹配，请检查 embedding model 配置"
            )
        session.add(DocumentChunk(
            document_id=doc.id, tenant_id=ctx.tenant_id, chunk_index=i,
            content=chunk, embedding=vec,
        ))
    doc.status = "ready"
    doc.chunk_count = len(chunks)
    await session.commit()
    await session.refresh(doc)
    return doc


async def delete_document(session: AsyncSession, tenant_id: str, document_id: str) -> bool:
    doc = await session.get(Document, document_id)
    if doc is None or doc.tenant_id != tenant_id:
        return False
    await session.execute(
        delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
    )
    await session.delete(doc)
    await session.commit()
    return True
