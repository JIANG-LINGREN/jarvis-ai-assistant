from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.db import get_db_session
from app.core.deps import TenantDep
from app.modules.kb.models import Document
from app.modules.kb.retriever import hybrid_search
from app.modules.kb.service import (
    MAX_DOC_SIZE,
    DocTooLargeError,
    delete_document,
    ingest_document,
)

router = APIRouter(prefix="/kb", tags=["kb"])

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]

SUPPORTED_TYPES = {
    "text/markdown", "text/plain", "text/md",
    "application/pdf", "application/octet-stream",
}


_READ_CHUNK = 1024 * 1024  # 大小未知时按 1MB 块读，累计超限即早退 413


@router.post("/documents")
async def upload_document(
    file: UploadFile, ctx: TenantDep, session: SessionDep,
) -> dict:
    content_type = (file.content_type or "text/plain").split(";")[0].strip().lower()
    if content_type not in SUPPORTED_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"unsupported content type: {content_type}",
        )
    # 预检：Content-Length 已知时直接拒绝，避免大文件全量物化到内存
    if file.size is not None and file.size > MAX_DOC_SIZE:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "文档超过 2MB 限制")
    # 大小未知：分块读，累计超过上限立即 413（最多多读 1MB）
    size_so_far = 0
    parts: list[bytes] = []
    while True:
        chunk = await file.read(min(_READ_CHUNK, MAX_DOC_SIZE - size_so_far + 1))
        if not chunk:
            break
        size_so_far += len(chunk)
        if size_so_far > MAX_DOC_SIZE:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "文档超过 2MB 限制")
        parts.append(chunk)
    content = b"".join(parts).decode("utf-8", errors="replace")
    if not content.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "空文件")
    try:
        doc = await ingest_document(
            session, ctx, file.filename or "untitled.txt", content, content_type
        )
    except DocTooLargeError as exc:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(exc)) from exc
    await write_audit(session, ctx, "kb.upload", "document", doc.id, {"filename": doc.filename})
    await session.commit()
    return {"id": doc.id, "title": doc.title, "status": doc.status, "chunk_count": doc.chunk_count}


@router.get("/documents")
async def list_documents(ctx: TenantDep, session: SessionDep) -> list[dict]:
    result = await session.execute(
        select(Document)
        .where(Document.tenant_id == ctx.tenant_id)
        .order_by(Document.created_at.desc())
    )
    return [
        {"id": d.id, "filename": d.filename, "title": d.title, "status": d.status,
         "chunk_count": d.chunk_count, "size_bytes": d.size_bytes,
         "created_at": d.created_at.isoformat()}
        for d in result.scalars().all()
    ]


@router.delete("/documents/{document_id}")
async def remove_document(
    document_id: str, ctx: TenantDep, session: SessionDep,
) -> dict:
    ok = await delete_document(session, ctx.tenant_id, document_id)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    await write_audit(session, ctx, "kb.delete", "document", document_id)
    await session.commit()
    return {"ok": True}


@router.get("/search")
async def search(q: str, ctx: TenantDep, session: SessionDep) -> list[dict]:
    if not q.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "query required")
    return await hybrid_search(session, ctx.tenant_id, q.strip(), top_k=5)
