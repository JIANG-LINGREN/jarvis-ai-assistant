"""KB 服务层单测：ingest_document / delete_document / has_ready_documents（无真实 DB）。

用内存 FakeSession 桩接 SQLAlchemy 会话的 add/flush/commit/refresh/execute/get/delete，
覆盖：2MB 超限（DocTooLargeError）、嵌入失败降级 KeywordFallback、维度不匹配 ValueError、
删除的归属校验与成功路径、ready 计数。
"""

import pytest

from app.core.tenant import TenantContext
from app.modules.kb.chunker import chunk_text
from app.modules.kb.models import Document, DocumentChunk
from app.modules.kb.service import (
    DocTooLargeError,
    delete_document,
    has_ready_documents,
    ingest_document,
)

CTX = TenantContext(tenant_id="t1", user_id="u1", role="admin")


class FakeCountResult:
    def __init__(self, count: int):
        self._count = count

    def scalar(self):
        return self._count


class FakeSession:
    """内存会话：ingest 的对象挂在 .added（flush 时派发 id），delete 标记 .deleted。"""

    def __init__(self, stored_docs: dict[str, Document] | None = None):
        self.stored_docs = dict(stored_docs or {})
        self.added: list = []
        self.commits = 0
        self.deleted: list = []
        self._seq = 0

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        for obj in self.added:
            if not getattr(obj, "id", None):
                self._seq += 1
                obj.id = f"id-{self._seq}"
            self.stored_docs[obj.id] = obj

    async def commit(self):
        await self.flush()
        self.commits += 1

    async def refresh(self, obj):
        return obj

    async def get(self, model, pk):
        if getattr(model, "__tablename__", None) == "documents":
            return self.stored_docs.get(pk)
        return None

    async def delete(self, obj):
        self.deleted.append(obj)
        self.stored_docs.pop(obj.id, None)

    async def execute(self, stmt):
        if "documents" in str(stmt) and "count" in str(stmt):
            ready = sum(1 for d in self.stored_docs.values() if d.status == "ready")
            return FakeCountResult(ready)
        return FakeCountResult(0)


class FakeProvider:
    """成功嵌入：任意文本 → 1024 维向量。"""

    async def embed(self, texts):
        return [[0.1] * 1024 for _ in texts]


def _make_doc(doc_id: str, tenant_id: str = "t1") -> Document:
    return Document(
        id=doc_id, tenant_id=tenant_id, uploader_id="u1",
        filename="a.md", title="a", status="ready",
    )


# ---------- ingest_document ----------


async def test_ingest_success_creates_doc_and_chunks(monkeypatch):
    monkeypatch.setattr("app.modules.kb.service.get_embedding_provider", lambda: FakeProvider())
    session = FakeSession()
    content = "年假制度：满一年 5 天。\n\n报销制度：单笔超 5000 元需总监审批。"
    doc = await ingest_document(session, CTX, "手册.md", content, "text/markdown")

    assert doc.status == "ready"
    assert doc.tenant_id == "t1"
    assert doc.uploader_id == "u1"
    assert doc.title == "手册"  # filename 去扩展名
    assert doc.content_type == "text/markdown"
    assert doc.size_bytes == len(content.encode("utf-8"))
    expected_chunks = chunk_text(content)
    assert doc.chunk_count == len(expected_chunks)
    chunks = [o for o in session.added if isinstance(o, DocumentChunk)]
    assert len(chunks) == len(expected_chunks)
    assert all(c.document_id == doc.id for c in chunks)
    assert all(c.tenant_id == "t1" for c in chunks)
    assert all(c.content == text for c, text in zip(chunks, expected_chunks, strict=False))
    assert all(len(c.embedding) == 1024 for c in chunks)
    assert session.commits == 1


async def test_ingest_oversize_raises_doc_too_large():
    session = FakeSession()
    with pytest.raises(DocTooLargeError, match="2MB"):
        await ingest_document(session, CTX, "big.md", "x" * (2 * 1024 * 1024 + 1), "text/plain")
    assert session.commits == 0


async def test_ingest_falls_back_to_keyword_embeddings(monkeypatch):
    """provider.embed 抛错 → 降级 KeywordFallbackEmbeddingProvider → 仍入库 status='ready'。"""

    class BrokenProvider:
        async def embed(self, texts):
            raise RuntimeError("embedding api down")

    monkeypatch.setattr("app.modules.kb.service.get_embedding_provider", lambda: BrokenProvider())
    session = FakeSession()
    doc = await ingest_document(session, CTX, "降级.md", "降级路径测试内容。", "text/plain")

    assert doc.status == "ready"
    chunks = [o for o in session.added if isinstance(o, DocumentChunk)]
    assert chunks
    # 降级向量是 1024 维伪向量（KeywordFallback 约定维数）
    assert all(len(c.embedding) == 1024 for c in chunks)
    assert session.commits == 1


async def test_ingest_rejects_wrong_embedding_dimension(monkeypatch):
    """嵌入维度 ≠ 库列 1024 → ValueError（配置错误，非 413）。"""

    class WrongDimProvider:
        async def embed(self, texts):
            return [[0.1, 0.2] for _ in texts]

    monkeypatch.setattr("app.modules.kb.service.get_embedding_provider", lambda: WrongDimProvider())
    session = FakeSession()
    with pytest.raises(ValueError, match="嵌入维度 2"):
        await ingest_document(session, CTX, "a.md", "短内容。", "text/plain")
    assert session.commits == 0


# ---------- delete_document ----------


async def test_delete_missing_document_returns_false():
    session = FakeSession()
    assert await delete_document(session, "t1", "ghost") is False
    assert session.commits == 0


async def test_delete_wrong_tenant_returns_false():
    session = FakeSession(stored_docs={"d1": _make_doc("d1")})
    assert await delete_document(session, "t-other", "d1") is False
    assert session.commits == 0


async def test_delete_success_removes_doc():
    doc = _make_doc("d1")
    session = FakeSession(stored_docs={"d1": doc})
    assert await delete_document(session, "t1", "d1") is True
    assert session.deleted == [doc]
    assert "d1" not in session.stored_docs
    assert session.commits == 1


# ---------- has_ready_documents ----------


async def test_has_ready_documents_counts_only_ready():
    empty = FakeSession()
    assert await has_ready_documents(empty, "t1") is False

    processing = FakeSession(stored_docs={"d1": _make_doc("d1")})
    processing.stored_docs["d1"].status = "processing"
    assert await has_ready_documents(processing, "t1") is False

    ready = FakeSession(stored_docs={"d1": _make_doc("d1"), "d2": _make_doc("d2")})
    ready.stored_docs["d2"].status = "failed"
    assert await has_ready_documents(ready, "t1") is True
